"""HTTP adapter for the local PacerBot simulator."""
import json
import math
import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from controller_client import ControllerRejected, RobotControllerClientError, make_controller
from perception import register
from models import APIResponse, PaceRequest, TelemetryResponse

load_dotenv()
controller = make_controller()
app = FastAPI(title="PacerBot simulation", version="0.2.0")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])


@app.middleware("http")
async def local_browser(request: Request, call_next):
    origin = request.headers.get("origin")
    if request.method == "POST" and origin and origin != f"http://{request.headers['host']}":
        return JSONResponse({"detail": "Cross-origin command refused"}, status_code=403)
    response = await call_next(request)
    if request.url.path.startswith(("/api/", "/health")):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(RobotControllerClientError)
async def controller_error(request: Request, exc: RobotControllerClientError):
    if isinstance(exc, ControllerRejected):
        return JSONResponse({"detail": str(exc)}, status_code=409)
    return JSONResponse({"detail": "Simulator unavailable"}, status_code=503)


async def check_pace_json(request: Request):
    # FastAPI's decoded dict loses duplicate keys. Check the original body
    # before model validation, which can echo non-finite values in a 422 reply.
    def unique_keys(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("Duplicate key")
        return obj

    def finite_number(text):
        value = float(text)
        if not math.isfinite(value):
            raise ValueError("Non-finite number")
        return value

    try:
        json.loads(await request.body(), object_pairs_hook=unique_keys,
                   parse_constant=finite_number, parse_float=finite_number)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid pace JSON") from exc


@app.post("/api/pace/set", dependencies=[Depends(check_pace_json)])
async def set_pace(request: PaceRequest) -> APIResponse:
    await controller.set_pace(request.pace_kmh)
    return APIResponse(success=True, message="Pace updated", data={"pace_kmh": request.pace_kmh})


@app.post("/api/control/start")
async def start() -> APIResponse:
    await controller.start()
    return APIResponse(success=True, message="Started")


@app.post("/api/control/stop")
async def stop() -> APIResponse:
    await controller.stop()
    return APIResponse(success=True, message="Stopped")


@app.post("/api/control/estop")
async def estop() -> APIResponse:
    await controller.estop()
    return APIResponse(success=True, message="Emergency stop latched")


@app.get("/api/telemetry")
async def telemetry() -> TelemetryResponse:
    try:
        return TelemetryResponse(**await controller.get_telemetry())
    except ValidationError as exc:
        raise HTTPException(status_code=502, detail="Invalid telemetry payload") from exc


@app.get("/health")
async def health_check() -> APIResponse:
    return APIResponse(success=True, message="healthy", data=await controller.get_health())


register(app)

dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"
if (dist / "index.html").is_file():
    app.mount("/", StaticFiles(directory=dist, html=True))
else:
    @app.get("/")
    async def root() -> APIResponse:
        return APIResponse(success=True, message="PacerBot simulation API")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=int(os.getenv("API_PORT", "8000")))
