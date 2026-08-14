"""Configuration loading with safe defaults."""

from __future__ import annotations

import json
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any, Dict


@dataclass(frozen=True)
class Config:
    patient_name: str = "Patient"
    location: str = "Home"
    camera_index: int = 0
    model: str = "yolo11n-pose.pt"
    confidence: float = 0.45
    downward_speed_threshold: float = 0.65
    horizontal_ratio_threshold: float = 0.9
    torso_angle_threshold: float = 55.0
    confirmation_seconds: float = 1.5
    cancel_seconds: float = 10.0
    save_snapshot: bool = True


def load_config(path: Path) -> Config:
    if not path.exists():
        return Config()
    with path.open("r", encoding="utf-8") as stream:
        raw: Dict[str, Any] = json.load(stream)
    allowed = {field.name for field in fields(Config)}
    unknown = set(raw) - allowed
    if unknown:
        raise ValueError(f"Unknown config option(s): {', '.join(sorted(unknown))}")
    return Config(**raw)
