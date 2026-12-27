"""HTTP interface over a session. It only listens to pages served from this computer."""

from importlib.resources import files
from typing import Annotated

from fastapi import Body, FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from esa_audit.tool.session import Answer, BrokenChain, NotArrived, Session

STATIC = files("esa_audit.tool") / "static"
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-store",
}


def create_app(session: Session) -> FastAPI:
    """Build the API and the page that uses it."""
    # The automatic documentation page loads scripts from the internet, so it is off.
    app = FastAPI(title="ESA-ADB Audit operator tool", docs_url=None, redoc_url=None)

    @app.middleware("http")
    async def protect(request: Request, call_next):
        # Another service on localhost can share our site but not our origin (port).
        origin = f"{request.url.scheme}://{request.headers['host']}"
        same_page = (
            request.headers.getlist("origin") == [origin]
            and request.headers.get("sec-fetch-site", "same-origin") == "same-origin"
        )
        kind = request.headers.get("content-type", "").partition(";")[0]
        if request.method == "POST" and kind != "application/json":
            response = JSONResponse({"detail": "Send JSON."}, status_code=415)
        elif request.method == "POST" and not same_page:
            response = JSONResponse({"detail": "Expected same-origin request."}, status_code=403)
        else:
            response = await call_next(request)
        response.headers.update(HEADERS)
        return response

    # Refuse other host names, so a website cannot point its own domain at this server.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.exception_handler(BrokenChain)
    async def broken_chain(request: Request, error: BrokenChain) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status_code=409)

    @app.exception_handler(NotArrived)
    async def not_arrived(request: Request, error: NotArrived) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status_code=404)

    @app.get("/")
    def page() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    @app.get("/api/state")
    def state() -> dict:
        return session.state()

    @app.get("/api/alerts/{notification_id}")
    def alert(notification_id: int) -> dict:
        return session.detail(notification_id)

    @app.post("/api/alerts/{notification_id}/answer")
    def answer(notification_id: int, label: Annotated[Answer, Body(embed=True)]) -> dict:
        session.answer(notification_id, label)
        return session.state()

    @app.post("/api/advance")
    def advance() -> dict:
        session.advance()
        return session.state()

    @app.post("/api/restart")
    def restart() -> dict:
        session.restart()
        return session.state()

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
