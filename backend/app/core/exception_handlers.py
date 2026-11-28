from fastapi import Request
from fastapi.responses import JSONResponse

from app.core.exceptions import (
    AppException,
    AuthorizationError,
    DuplicateEmailError,
    ResourceNotFoundError,
    ValidationError,
    WorkflowExecutionError,
)


async def app_exception_handler(
    request: Request,
    exc: AppException,
) -> JSONResponse:
    if isinstance(exc, ResourceNotFoundError):
        status_code = 404

    elif isinstance(exc, AuthorizationError):
        status_code = 403

    elif isinstance(exc, DuplicateEmailError):
        status_code = 409

    elif isinstance(exc, (ValidationError, WorkflowExecutionError)):
        status_code = 400

    else:
        status_code = 500

    return JSONResponse(
        status_code=status_code,
        content={"detail": str(exc)},
    )
