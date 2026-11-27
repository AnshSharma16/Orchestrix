import asyncio
from types import SimpleNamespace
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    AuthorizationError,
    ResourceNotFoundError,
    WorkflowExecutionError,
)
from app.core.logging import get_logger
from app.database.session import AsyncSessionLocal
from app.models.node_execution import (
    NodeExecution,
    NodeExecutionStatus,
)
from app.models.user import User
from app.models.workflow_execution import (
    ExecutionStatus,
    WorkflowExecution,
)
from app.repositories.node_execution_repository import (
    NodeExecutionRepository,
)
from app.repositories.workflow_execution_repository import (
    WorkflowExecutionRepository,
)
from app.repositories.workflow_repository import (
    WorkflowRepository,
)
from app.repositories.workflow_version_repository import (
    WorkflowVersionRepository,
)
from app.repositories.workspace_repository import (
    WorkspaceRepository,
)
from app.services.node_executor import NodeExecutor
from app.services.retry_manager import RetryManager

logger = get_logger(__name__)

async def run_workflow_in_background(
    execution_id: UUID,
) -> None:
    async with AsyncSessionLocal() as db:
        service = WorkflowExecutionService(db)
        await service._execute_workflow(execution_id)

class WorkflowExecutionService:
    def __init__(self, session: AsyncSession) -> None:

        self.version_repository = WorkflowVersionRepository(session)
        self.workspace_repository = WorkspaceRepository(session)
        self.workflow_repository = WorkflowRepository(session)
        self.execution_repository = WorkflowExecutionRepository(session)
        self.node_execution_repository = NodeExecutionRepository(session)
        self.node_executor = NodeExecutor()
        self.retry_manager=RetryManager()

    async def start_execution(
        self,
        workflow_id: UUID,
        current_user: User,
        input_data: dict | None = None,
    ) -> WorkflowExecution:

        workflow = await self.workflow_repository.get_by_id(
            workflow_id
        )

        if workflow is None:
            raise ResourceNotFoundError("Workflow not found")

        workspace = await self.workspace_repository.get_by_id(
            workflow.workspace_id
        )

        if workspace is None:
            raise ResourceNotFoundError("Workspace not found")

        if workspace.user_id != current_user.id:
            raise AuthorizationError(
                "You are not allowed to execute this workflow"
            )

        if workflow.published_version is None:
            raise WorkflowExecutionError(
                "Workflow must be published before execution"
            )

        version = await self.version_repository.get_latest(workflow_id)

        if (
            version is None
            or version.version_number != workflow.published_version
        ):
            raise WorkflowExecutionError(
                "Published workflow version not found"
            )

        execution = WorkflowExecution(
            workflow_id=workflow_id,
            workflow_version_id=version.id,
            status=ExecutionStatus.PENDING,
            input_data=input_data,
        )

        execution = await self.execution_repository.create(execution)

        return execution

    async def _execute_workflow(
        self,
        execution_id: UUID,
        worker_id: str | None = None,
    ) -> None:

        execution = await self.execution_repository.get_by_id(
        execution_id
    )

        if execution is None:
            return

        if worker_id is None:
            if execution.status != ExecutionStatus.PENDING:
                return

            execution.status = ExecutionStatus.RUNNING
        else:
            if (
                execution.status != ExecutionStatus.RUNNING
                or execution.claimed_by != worker_id
            ):
                return

        logger.info(
            "Workflow execution started",
            extra={
                "execution_id": str(execution_id),
                "workflow_id": str(execution.workflow_id),
            },
        )

        try:
            version = await self.version_repository.get_by_id(
                execution.workflow_version_id
            )

            if version is None:
                raise WorkflowExecutionError(
                    "Published workflow version not found"
                )

            snapshot = version.graph_snapshot

            nodes = [
                SimpleNamespace(
                    id=UUID(node["id"]),
                    workflow_id=execution.workflow_id,
                    node_type=node["node_type"],
                    name=node["name"],
                    config=node["config"],
                )
                for node in snapshot["nodes"]
            ]

            edges = [
                SimpleNamespace(
                    id=UUID(edge["id"]),
                    workflow_id=execution.workflow_id,
                    source_node_id=UUID(edge["source_node_id"]),
                    target_node_id=UUID(edge["target_node_id"]),
                    branch=edge.get("branch"),
                )
                for edge in snapshot["edges"]
            ]


            target_node_ids = {
                edge.target_node_id
                for edge in edges
            }

            start_nodes = [
                node
                for node in nodes
                if node.id not in target_node_ids
            ]

            if len(start_nodes) != 1:
                raise WorkflowExecutionError(
                    "Workflow must have exactly one starting node"
                )

            current_node = start_nodes[0]
            current_data = execution.input_data or {}

            while current_node:

                node_input = current_data

                node_execution = NodeExecution(
                    execution_id=execution.id,
                    node_id=None,
                    node_snapshot_id=current_node.id,
                    node_name=current_node.name,
                    node_type=current_node.node_type,
                    node_config=current_node.config,
                    status=NodeExecutionStatus.PENDING,
                    input_data=node_input,

                )

                node_execution = (
                    await self.node_execution_repository.create(
                        node_execution
                    )
                )

                await self.node_execution_repository.update_status(
                    node_execution,
                    NodeExecutionStatus.RUNNING,
                )

                attempt =1

                while True:

                    try:

                        logger.info(
                            "Node execution started",
                            extra={
                                "execution_id": str(execution.id),
                                "node_id": str(current_node.id),
                                "node_type": current_node.node_type,
                                "attempt": attempt,
                            },
                        )

                        output_data = await self.node_executor.execute(
                            current_node,
                            node_input,
                        )

                        await self.node_execution_repository.update_status(
                            node_execution,
                            NodeExecutionStatus.SUCCESS,
                            output_data=output_data,
                        )

                        logger.info(
                            "Node execution succeeded",
                            extra={
                                "execution_id": str(execution.id),
                                "node_id": str(current_node.id),
                                "node_type": current_node.node_type,
                                "attempt": attempt,
                            },
                        )

                        break

                    except Exception as exc:
                        if self.retry_manager.should_retry(attempt):
                            delay=self.retry_manager.get_delay(attempt)
                            logger.warning(
                                "Node execution failed, retrying",
                                extra={
                                    "execution_id": str(execution.id),
                                    "node_id": str(current_node.id),
                                    "node_type": current_node.node_type,
                                    "attempt": attempt,
                                    "delay": delay,
                                    "error": str(exc),
                                },
                            )
                            await asyncio.sleep(delay)
                            attempt+=1
                            node_execution.attempt=attempt
                            continue

                        await self.node_execution_repository.update_status(
                            node_execution,
                            NodeExecutionStatus.FAILED,
                            error_message=str(exc),
                        )

                        logger.exception(
                            "Node execution failed permanently",
                            extra={
                                "execution_id": str(execution.id),
                                "node_id": str(current_node.id),
                                "node_type": current_node.node_type,
                                "attempt": attempt,
                            },
                        )

                        raise

                outgoing_edges = [
                    edge
                    for edge in edges
                    if edge.source_node_id == current_node.id
                ]

                if not outgoing_edges:
                    current_data = output_data
                    break

                if current_node.node_type == "condition":

                    branch = (
                        "true"
                        if output_data.get("result") is True
                        else "false"
                    )

                    next_edge = next(
                        (
                            edge
                            for edge in outgoing_edges
                            if edge.branch == branch
                        ),
                        None,
                    )

                    if next_edge is None:
                        raise WorkflowExecutionError(
                            f"No '{branch}' branch found "
                            "for condition node"
                        )

                    # Condition decides the route,
                    # but does not replace workflow data.
                    current_data = node_input

                else:
                    next_edge = outgoing_edges[0]

                    # Normal nodes pass their output forward.
                    current_data = output_data

                current_node = next(
                    (
                        node
                        for node in nodes
                        if node.id == next_edge.target_node_id
                    ),
                    None,
                )

            execution.output_data = current_data
            execution.status = ExecutionStatus.SUCCESS

            logger.info(
            "Workflow execution completed",
            extra={
                "execution_id": str(execution.id),
                "workflow_id": str(execution.workflow_id),
            },
        )

        except Exception as exc:
            execution.status = ExecutionStatus.FAILED
            execution.error_message = str(exc)

            logger.exception(
            "Workflow execution failed",
            extra={
                "execution_id": str(execution.id),
                "workflow_id": str(execution.workflow_id),
            },
        )

        execution.claimed_by = None
        execution.lease_expires_at = None
        execution.heartbeat_at = None

        await self.execution_repository.update_status(
            execution,
            execution.status,
            execution.error_message,
        )

        return


    async def list_for_workflow(
        self,
        workflow_id:UUID,
        current_user:User,
    )->list[WorkflowExecution]:

        workflow=await self.workflow_repository.get_by_id(workflow_id)

        if workflow is None:
           raise ResourceNotFoundError("Workflow not found")

        workspace=await self.workspace_repository.get_by_id(workflow.workspace_id)

        if workspace is None:
            raise ResourceNotFoundError("Workspace not found")

        if workspace.user_id!=current_user.id:
            raise AuthorizationError("You're not authorised")

        return await self.execution_repository.get_by_workflow_id(
            workflow_id
        )

    async def get_execution(
    self,
    execution_id: UUID,
    current_user: User,
) -> WorkflowExecution:

        execution=await self.execution_repository.get_by_id(execution_id)

        if execution is None:
            raise ResourceNotFoundError("Execution not found")

        workflow=await self.workflow_repository.get_by_id(execution.workflow_id)

        if workflow is None:
            raise ResourceNotFoundError("Workflow not found")

        workspace=await self.workspace_repository.get_by_id(workflow.workspace_id)

        if workspace is None:
            raise ResourceNotFoundError("Workspace not found")

        if workspace.user_id!=current_user.id:
            raise AuthorizationError("You're not authorised")

        return execution


    async def list_node_executions(
    self,
    execution_id: UUID,
    current_user: User,
) -> list[NodeExecution]:

        execution=await self.execution_repository.get_by_id(execution_id)

        if execution is None:
            raise ResourceNotFoundError("Execution not found")

        workflow=await self.workflow_repository.get_by_id(execution.workflow_id)

        if workflow is None:
            raise ResourceNotFoundError("Workflow not found")

        workspace=await self.workspace_repository.get_by_id(workflow.workspace_id)

        if workspace is None:
            raise ResourceNotFoundError("Workspace not found")

        if workspace.user_id!=current_user.id:
            raise AuthorizationError("You're not authorised")

        return await self.node_execution_repository.get_by_execution_id(
            execution_id
        )
