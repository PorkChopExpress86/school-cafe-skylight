"""Compose the FastAPI application from feature routers and shared runtime concerns."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from lunch_planner.application_lifespan import create_lifespan
from lunch_planner.menu_catalog.refresh import MenuCatalogRefresh
from lunch_planner.menu_catalog.router import create_router as create_menu_catalog_router
from lunch_planner.planner.router import create_router as create_planner_router
from lunch_planner.publication.router import create_router as create_publication_router
from lunch_planner.publication.skylight_adapter import SkylightConnection
from lunch_planner.school_clock import SchoolClock
from lunch_planner.school_menu.breakfast import BreakfastSpecials
from lunch_planner.school_menu.week_menu import WeekMenu

# The Vite dev server's page; its proxy rewrites Host, so these are trusted senders too.
_DEV_ORIGINS = ("http://localhost:5173", "http://127.0.0.1:5173")
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


async def _refuse_cross_site_writes(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    """Refuse a change sent by another site's page.

    The planner has no sign-in, so a page on any other site could otherwise drive
    every mutation, including the bodyless ``/api/admin`` ones that need no CORS
    preflight. A browser names the sending page in ``Origin`` (or, failing that,
    ``Referer``); it must be this app's own host or a dev origin. Requests with
    neither header come from scripts, not a browser page, and are served.
    """
    if request.method not in _SAFE_METHODS:
        sender = request.headers.get("origin") or request.headers.get("referer")
        if sender is not None:
            parts = urlsplit(sender)
            if parts.netloc != request.headers.get("host") and f"{parts.scheme}://{parts.netloc}" not in _DEV_ORIGINS:
                return JSONResponse({"detail": "Cross-site request refused."}, status_code=403)
    return await call_next(request)


def create_app(
    database_path: Callable[[], Path],
    *,
    skylight: SkylightConnection,
    week_menu: WeekMenu,
    breakfast_specials: BreakfastSpecials,
    school_clock: SchoolClock,
    refresh_factory: Callable[[Path], MenuCatalogRefresh],
    report_failure: Callable[[str], None],
    static_dir: Path,
    allowed_hosts: Sequence[str],
) -> FastAPI:
    """Create the application with feature routers, lifecycle, middleware, and SPA serving.

    Every external collaborator is required: production ones come from ``lunch_planner.composition``,
    tests pass in-memory ones, so a test cannot reach Skylight by forgetting to replace an adapter.

    ``allowed_hosts`` are the Host names the app answers to; any other gets 400.
    """
    app = FastAPI(
        title="School Lunch Planner",
        lifespan=create_lifespan(
            database_path,
            refresh_factory=refresh_factory,
            report_failure=report_failure,
        ),
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(_DEV_ORIGINS),
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.middleware("http")(_refuse_cross_site_writes)
    # Added last so it runs first: a DNS-rebound page shares the app's origin, so
    # only the Host name it was reached by tells it apart.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(allowed_hosts))
    app.include_router(
        create_planner_router(
            database_path,
            skylight=skylight,
            week_menu=week_menu,
            breakfast_specials=breakfast_specials,
            school_clock=school_clock,
        )
    )
    app.include_router(
        create_publication_router(
            database_path, skylight=skylight, breakfast_specials=breakfast_specials, school_clock=school_clock
        )
    )
    app.include_router(
        create_menu_catalog_router(database_path, refresh_factory=refresh_factory, school_clock=school_clock)
    )

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok"}

    if static_dir.is_dir():
        from fastapi.responses import FileResponse
        from fastapi.staticfiles import StaticFiles

        app.mount("/assets", StaticFiles(directory=str(static_dir / "assets")), name="assets")

        @app.get("/{full_path:path}")
        def spa_fallback(full_path: str):
            candidate = static_dir / full_path
            if candidate.is_file():
                return FileResponse(candidate)
            # The SPA shell names the hashed bundle; revalidate it so a redeploy reaches phones immediately.
            return FileResponse(static_dir / "index.html", headers={"Cache-Control": "no-cache"})

    return app
