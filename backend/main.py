from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from backend.core.exceptions import register_exception_handlers
from backend.core.security import hash_password
from backend.routers import analytics, auth, inventory, pos, storefront, stores
from database.seed import seed_demo_data
from database.sqlalchemy_engine import SessionLocal, init_db

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"


@asynccontextmanager
async def lifespan(_fastapi_app: FastAPI):
    """Initialize SQLAlchemy schema and seed initial store catalog on startup."""
    init_db()
    db = SessionLocal()
    try:
        seed_demo_data(db, hash_password)
    finally:
        db.close()
    yield


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application, routers, exception mappers, and UI routes."""
    fastapi_app = FastAPI(
        title="VyaparTrack — Multi-Store Inventory, Logistics & Storefront System",
        version="1.0.0",
        lifespan=lifespan,
    )
    register_exception_handlers(fastapi_app)

    for router_module in (auth, stores, inventory, pos, storefront, analytics):
        fastapi_app.include_router(router_module.router, prefix="/api/v1")

    fastapi_app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")
    _register_ui_routes(fastapi_app)
    return fastapi_app


def _register_ui_routes(fastapi_app: FastAPI) -> None:
    """Mount operational health, favicon, and static HTML portal routes."""

    @fastapi_app.get("/health")
    def health():
        return {"status": "ok", "service": "VyaparTrack"}

    @fastapi_app.get("/favicon.ico", include_in_schema=False)
    def favicon():
        favicon_svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
            '<rect width="64" height="64" rx="14" fill="#13425E"/>'
            '<text x="50%" y="54%" dominant-baseline="middle" text-anchor="middle" '
            'font-family="Arial,sans-serif" font-size="30" font-weight="bold" fill="#FFFFFF">VT</text>'
            '</svg>'
        )
        return Response(content=favicon_svg, media_type="image/svg+xml")

    page_routes = {
        "/": "admin.html",
        "/login": "index.html",
        "/storefront": "storefront.html",
        "/pos": "pos.html",
        "/admin": "admin.html",
    }
    for route_path, html_filename in page_routes.items():
        _bind_static_page(fastapi_app, route_path, html_filename)


def _bind_static_page(fastapi_app: FastAPI, route_path: str, html_filename: str) -> None:
    """Serve a single HTML portal file for the given UI route path."""

    def _serve_page():
        return FileResponse(FRONTEND_DIR / html_filename)

    fastapi_app.add_api_route(
        route_path,
        _serve_page,
        methods=["GET"],
        include_in_schema=False,
        name=f"page_{html_filename.removesuffix('.html')}",
    )


app = create_app()
