from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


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
    model_config = ConfigDict(strict=True, allow_inf_nan=False)
    mode: Literal["simulation", "mock"]
    state: Literal["idle", "ready", "running", "stopped", "emergency_stop"]
    timestamp_ms: int = Field(ge=0)
    current_speed: float = Field(ge=0)
    target_speed: float = Field(ge=0, le=30)
    speed_error: float
    elapsed_s: Optional[float] = Field(default=None, ge=0)
    distance_m: Optional[float] = Field(default=None, ge=0)

    @model_validator(mode="after")
    def check_simulation(self):
        if 0 < self.target_speed < 1:
            raise ValueError("Target must be unset or at least 1 km/h")
        if self.mode == "simulation":
            if self.elapsed_s is None or self.distance_m is None:
                raise ValueError("Missing simulator counters")
            if self.current_speed > 30:
                raise ValueError("Simulator speed exceeds 30 km/h")
        return self
