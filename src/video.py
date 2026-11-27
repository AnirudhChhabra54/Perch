"""Frame sampling for live video files and simulated scenario inputs."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from src.telemetry import Telemetry, generate_patrol_telemetry


class Frame(BaseModel):
    """Unified frame representation for both live video and sim scenario modes."""

    frame_id: int = Field(..., ge=0)
    timestamp: str = Field(..., description="ISO-8601 timestamp.")
    telemetry: Telemetry
    image: bytes | None = Field(default=None, description="JPEG-encoded frame bytes in live mode.")
    description: str | None = Field(default=None, description="Text scene description in sim mode.")
    frame_hash: str = Field(default="", description="Deterministic SHA-256 content hash.")


def compute_frame_hash(
    image: bytes | None = None,
    description: str | None = None,
    frame_id: int = 0,
) -> str:
    """Compute a deterministic SHA-256 hash for caching VLM calls by frame content."""
    hasher = hashlib.sha256()
    if image is not None:
        hasher.update(image)
    elif description is not None:
        hasher.update(f"sim:{frame_id}:{description}".encode("utf-8"))
    else:
        hasher.update(f"empty:{frame_id}".encode("utf-8"))
    return hasher.hexdigest()


def load_sim_frames(scenario_path: str | Path) -> list[Frame]:
    """Load simulated text-described frames from a scenario JSON file."""
    path = Path(scenario_path)
    raw: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    frames_data = raw.get("frames", raw) if isinstance(raw, dict) else raw

    frames: list[Frame] = []
    for item in frames_data:
        telemetry = Telemetry.model_validate(item["telemetry"])
        description = item.get("description", "")
        frame_id = int(item.get("frame_id", telemetry.frame_id))
        frame_hash = item.get("frame_hash") or compute_frame_hash(
            description=description, frame_id=frame_id
        )
        frames.append(
            Frame(
                frame_id=frame_id,
                timestamp=item.get("timestamp", telemetry.timestamp),
                telemetry=telemetry,
                image=None,
                description=description,
                frame_hash=frame_hash,
            )
        )
    return frames


def sample_video_frames(
    video_path: str | Path,
    sample_fps: float = 0.5,
    start_time: datetime | None = None,
    max_frames: int | None = None,
) -> list[Frame]:
    """Sample frames from a video file with OpenCV and attach synthetic patrol telemetry."""
    import cv2  # Lazy import so sim mode and unit tests do not require OpenCV at import time.

    if sample_fps <= 0:
        raise ValueError("sample_fps must be positive.")

    path = Path(video_path)
    if not path.exists():
        raise FileNotFoundError(f"Video file not found: {path}")

    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise RuntimeError(f"Failed to open video file: {path}")

    try:
        native_fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        frame_stride = max(1, int(round(native_fps / sample_fps)))
        step_seconds = frame_stride / native_fps

        sampled_images: list[bytes] = []
        raw_idx = 0
        while True:
            ok, img = cap.read()
            if not ok:
                break
            if raw_idx % frame_stride == 0:
                encoded_ok, buf = cv2.imencode(".jpg", img)
                if encoded_ok:
                    sampled_images.append(buf.tobytes())
                    if max_frames is not None and len(sampled_images) >= max_frames:
                        break
            raw_idx += 1
    finally:
        cap.release()

    base_time = start_time or datetime.now(timezone.utc).replace(microsecond=0)
    telemetry_list = generate_patrol_telemetry(
        num_frames=len(sampled_images),
        start_time=base_time,
        step_seconds=step_seconds,
    )

    frames: list[Frame] = []
    for idx, (img_bytes, telem) in enumerate(zip(sampled_images, telemetry_list)):
        frames.append(
            Frame(
                frame_id=idx,
                timestamp=telem.timestamp,
                telemetry=telem,
                image=img_bytes,
                description=None,
                frame_hash=compute_frame_hash(image=img_bytes, frame_id=idx),
            )
        )
    return frames


def load_frames(
    mode: str = "sim",
    video_path: str | Path | None = None,
    scenario_path: str | Path = "data/scenario.json",
    sample_fps: float = 0.5,
    start_time: datetime | None = None,
    max_frames: int | None = None,
) -> list[Frame]:
    """Load frames in either 'sim' (scenario JSON) or 'live' (OpenCV video) mode."""
    if mode == "sim":
        frames = load_sim_frames(scenario_path)
        return frames[:max_frames] if max_frames is not None else frames
    if mode == "live":
        if video_path is None:
            raise ValueError("video_path is required when mode='live'.")
        return sample_video_frames(
            video_path=video_path,
            sample_fps=sample_fps,
            start_time=start_time,
            max_frames=max_frames,
        )
    raise ValueError(f"Unsupported mode: {mode!r}. Expected 'sim' or 'live'.")
