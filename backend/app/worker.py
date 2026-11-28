import asyncio

from app.core.config import settings
from app.core.logging import get_logger
from app.database.session import AsyncSessionLocal
from app.repositories.workflow_execution_repository import (
    WorkflowExecutionRepository,
)
from app.services.workflow_execution_service import WorkflowExecutionService

logger = get_logger(__name__)


async def process_one() -> bool:
    """Claim and execute one pending workflow."""

    async with AsyncSessionLocal() as session:
        repository = WorkflowExecutionRepository(session)

        recovered = await repository.recover_expired_jobs(
            max_attempts=settings.JOB_MAX_ATTEMPTS,
        )

        if recovered:
            await session.commit()
            logger.warning(
                "Expired workflow jobs recovered",
                extra={"recovered_count": recovered},
            )

        execution = await repository.claim_next(
            worker_id=settings.WORKER_ID,
            lease_seconds=settings.JOB_LEASE_SECONDS,
        )

        if execution is None:
            await session.rollback()
            return False

        execution_id = execution.id

        # Release the row lock before executing the workflow.
        await session.commit()

        logger.info(
            "Workflow claimed by worker",
            extra={
                "execution_id": str(execution_id),
                "worker_id": settings.WORKER_ID,
            },
        )

        try:
            service = WorkflowExecutionService(session)

            await service._execute_workflow(
                execution_id=execution_id,
                worker_id=settings.WORKER_ID,
            )

            await session.commit()

            logger.info(
                "Workflow execution persisted",
                extra={"execution_id": str(execution_id)},
            )

        except Exception:
            await session.rollback()
            logger.exception(
                "Worker failed to process execution",
                extra={"execution_id": str(execution_id)},
            )

        return True


async def run_worker() -> None:
    logger.info(
        "Orchestrix worker started",
        extra={"worker_id": settings.WORKER_ID},
    )

    try:
        while True:
            processed = await process_one()

            if not processed:
                await asyncio.sleep(settings.JOB_POLL_INTERVAL_SECONDS)

    except asyncio.CancelledError:
        logger.info("Worker shutdown requested")
        raise

    finally:
        logger.info("Orchestrix worker stopped")


if __name__ == "__main__":
    try:
        asyncio.run(run_worker())
    except KeyboardInterrupt:
        pass
