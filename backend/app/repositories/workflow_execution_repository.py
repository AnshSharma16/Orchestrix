from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.workflow_execution import (
    ExecutionStatus,
    WorkflowExecution,
)


class WorkflowExecutionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self,
        execution: WorkflowExecution,
    ) -> WorkflowExecution:
        self.session.add(execution)

        await self.session.flush()
        await self.session.refresh(execution)

        return execution

    async def get_by_id(
        self,
        execution_id: UUID,
    ) -> WorkflowExecution | None:
        result = await self.session.execute(
            select(WorkflowExecution).where(WorkflowExecution.id == execution_id)
        )

        return result.scalar_one_or_none()

    async def claim_next(
        self,
        worker_id: str,
        lease_seconds: int,
    ) -> WorkflowExecution | None:
        result = await self.session.execute(
            select(WorkflowExecution)
            .where(WorkflowExecution.status == ExecutionStatus.PENDING)
            .order_by(WorkflowExecution.created_at.asc())
            .limit(1)
            .with_for_update(skip_locked=True)
        )

        execution = result.scalar_one_or_none()

        if execution is None:
            return None

        now = datetime.now(timezone.utc)

        execution.status = ExecutionStatus.RUNNING
        execution.claimed_by = worker_id
        execution.heartbeat_at = now
        execution.lease_expires_at = now + timedelta(seconds=lease_seconds)
        execution.job_attempts += 1

        await self.session.flush()

        return execution

    async def recover_expired_jobs(self, max_attempts: int) -> int:
        now = datetime.now(timezone.utc)

        retry_result = await self.session.execute(
            update(WorkflowExecution)
            .where(
                WorkflowExecution.status == ExecutionStatus.RUNNING,
                WorkflowExecution.lease_expires_at < now,
                WorkflowExecution.job_attempts < max_attempts,
            )
            .values(
                status=ExecutionStatus.PENDING,
                error_message=None,
                claimed_by=None,
                lease_expires_at=None,
                heartbeat_at=None,
            )
        )

        failed_result = await self.session.execute(
            update(WorkflowExecution)
            .where(
                WorkflowExecution.status == ExecutionStatus.RUNNING,
                WorkflowExecution.lease_expires_at < now,
                WorkflowExecution.job_attempts >= max_attempts,
            )
            .values(
                status=ExecutionStatus.FAILED,
                error_message="Worker lease expired; maximum attempts reached.",
                claimed_by=None,
                lease_expires_at=None,
                heartbeat_at=None,
            )
        )

        return (retry_result.rowcount or 0) + (failed_result.rowcount or 0)

    async def update_status(
        self,
        execution: WorkflowExecution,
        status: ExecutionStatus,
        error_message: str | None = None,
    ) -> WorkflowExecution:
        execution.status = status
        execution.error_message = error_message

        await self.session.flush()

        return execution

    async def get_by_workflow_id(
        self,
        workflow_id: UUID,
    ) -> list[WorkflowExecution]:
        result = await self.session.execute(
            select(WorkflowExecution)
            .where(WorkflowExecution.workflow_id == workflow_id)
            .order_by(WorkflowExecution.created_at.desc())
        )

        return list(result.scalars().all())
