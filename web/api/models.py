from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class PaceRequest(BaseModel):
    # Simulator input range, independent of any physical motor limits.
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    pace_kmh: float = Field(strict=True, ge=1, le=30)


class APIResponse(BaseModel):
    success: bool
    message: str
    data: Optional[dict] = None


class TelemetryResponse(BaseModel):
    """Speed values use km/h. The Python mock lacks run counters."""
    model_config = ConfigDict(allow_inf_nan=False)
    mode: Literal["simulation", "mock"]
    state: Literal["idle", "ready", "running", "stopped", "emergency_stop"]
    timestamp_ms: int
    current_speed: float
    target_speed: float
    speed_error: float
    elapsed_s: Optional[float] = Field(default=None, ge=0)
    distance_m: Optional[float] = Field(default=None, ge=0)
