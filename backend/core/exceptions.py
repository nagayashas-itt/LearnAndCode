from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class VyaparTrackError(Exception):
    """Base domain exception translated at the API boundary into an HTTP error response."""

    status_code: int = 400

    def __init__(self, detail: str, status_code: int | None = None):
        super().__init__(detail)
        self.detail = detail
        if status_code is not None:
            self.status_code = status_code


class ResourceNotFoundError(VyaparTrackError):
    """Raised when a requested store, product, vendor, user, or order does not exist."""

    status_code = 404


class ConflictError(VyaparTrackError):
    """Raised on uniqueness violations or duplicate submission guard triggers."""

    status_code = 409


class ValidationError(VyaparTrackError):
    """Raised when domain business rules or input constraints fail."""

    status_code = 400


class AuthenticationError(VyaparTrackError):
    """Raised when credentials or bearer tokens are missing, invalid, or expired."""

    status_code = 401


class ForbiddenOperationError(VyaparTrackError):
    """Raised when an authenticated actor lacks role or store-level authorization."""

    status_code = 403


def register_exception_handlers(fastapi_app: FastAPI) -> None:
    """Register domain-to-HTTP exception translation on the FastAPI application."""

    @fastapi_app.exception_handler(VyaparTrackError)
    def handle_domain_error(_request: Request, domain_error: VyaparTrackError) -> JSONResponse:
        return JSONResponse(status_code=domain_error.status_code, content={"detail": domain_error.detail})
