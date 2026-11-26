from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AuthorizationError, ResourceNotFoundError
from app.models.user import User
from app.models.workflow import Workflow
from app.models.workflow_version import WorkflowVersion
from app.repositories.workflow_edge_repository import WorkflowEdgeRepository
from app.repositories.workflow_node_repository import WorkflowNodeRepository
from app.repositories.workflow_repository import WorkflowRepository
from app.repositories.workflow_version_repository import WorkflowVersionRepository
from app.repositories.workspace_repository import WorkspaceRepository
from app.schemas.workflow import WorkflowCreate
from app.services.graph_validator import GraphValidator


class WorkflowService:
    def __init__(self, session: AsyncSession) -> None:
        self.workflow_repository = WorkflowRepository(session)
        self.workspace_repository = WorkspaceRepository(session)
        self.node_repository = WorkflowNodeRepository(session)
        self.edge_repository = WorkflowEdgeRepository(session)
        self.version_repository = WorkflowVersionRepository(session)
        self.graph_validator = GraphValidator()

    async def create(
        self,
        data: WorkflowCreate,
        workspace_id: UUID,
        current_user: User,
    ) -> Workflow | None:
        workspace = await self.workspace_repository.get_by_id(
            workspace_id
        )

        if workspace is None:
            raise ResourceNotFoundError("Workspace not found")

        if workspace.user_id != current_user.id:
            raise AuthorizationError("You're not authorised")

        workflow = Workflow(
            name=data.name,
            description=data.description,
            workspace_id=workspace.id,
        )

        return await self.workflow_repository.create(workflow)

    async def list_for_workspace(
        self,
        workspace_id: UUID,
        current_user: User,
    ) -> list[Workflow] | None:
        workspace = await self.workspace_repository.get_by_id(
            workspace_id
        )

        if workspace is None:
            raise ResourceNotFoundError("Workspace not found")

        if workspace.user_id != current_user.id:
            raise AuthorizationError("You're not authorised")

        return await self.workflow_repository.get_by_workspace_id(
            workspace_id
        )

    async def publish(
        self,
        workflow_id: UUID,
        workspace_id: UUID,
        current_user: User,
    ) -> WorkflowVersion:
        workflow = await self.workflow_repository.get_by_id_for_update(
            workflow_id
        )

        if workflow is None or workflow.workspace_id != workspace_id:
            raise ResourceNotFoundError("Workflow not found")

        workspace = await self.workspace_repository.get_by_id(workspace_id)

        if workspace is None:
            raise ResourceNotFoundError("Workspace not found")

        if workspace.user_id != current_user.id:
            raise AuthorizationError("You're not authorised")

        nodes = await self.node_repository.get_by_workflow_id(workflow_id)
        edges = await self.edge_repository.get_by_workflow_id(workflow_id)

        self.graph_validator.validate(workflow_id, nodes, edges)

        graph_snapshot = {
            "nodes": [
                {
                    "id": str(node.id),
                    "node_type": node.node_type,
                    "name": node.name,
                    "config": node.config,
                }
                for node in nodes
            ],
            "edges": [
                {
                    "id": str(edge.id),
                    "source_node_id": str(edge.source_node_id),
                    "target_node_id": str(edge.target_node_id),
                    "branch": edge.branch,
                }
                for edge in edges
            ],
        }

        version_number = (workflow.published_version or 0) + 1

        version = WorkflowVersion(
            workflow_id=workflow_id,
            version_number=version_number,
            graph_snapshot=graph_snapshot,
        )

        created_version = await self.version_repository.create(version)
        workflow.published_version = version_number

        return created_version