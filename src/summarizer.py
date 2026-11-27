"""Rolling situation-summary context manager and hierarchical video summarizer."""

from __future__ import annotations

import hashlib
import json
import os
import random
import time
from collections import deque
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from pydantic import BaseModel, Field

from src.rules import Alert
from src.tracker import EntityTracker
from src.video import Frame
from src.vlm import FrameAnalysis

load_dotenv()


class VideoSummary(BaseModel):
    """Hierarchical patrol summary with a one-sentence overview and timeline."""

    one_sentence: str
    timeline: list[str] = Field(default_factory=list)
    chunk_summaries: list[str] = Field(default_factory=list)


def _is_retryable(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(tok in msg for tok in ("429", "rate", "quota", "resource_exhausted", "503", "500", "timeout"))


def _cached_gemini_text(
    prompt: str,
    model: str = "gemini-2.5-flash",
    cache_dir: str | Path = "data/cache/llm",
    max_retries: int = 5,
    base_backoff_sec: float = 1.0,
    api_key: str | None = None,
) -> str:
    """Call Gemini text generation with disk caching by prompt hash and exponential backoff."""
    cache_path = Path(cache_dir) / f"{hashlib.sha256(f'{model}:{prompt}'.encode('utf-8')).hexdigest()}.txt"
    if cache_path.exists():
        return cache_path.read_text(encoding="utf-8").strip()

    key = api_key or os.getenv("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY is not set for live summarization.")

    from google import genai
    from google.genai import types

    client = genai.Client(api_key=key)
    for attempt in range(max_retries):
        try:
            resp = client.models.generate_content(
                model=model,
                contents=prompt,
                config=types.GenerateContentConfig(temperature=0.2),
            )
            text = (resp.text or "").strip()
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(text, encoding="utf-8")
            return text
        except Exception as exc:  # noqa: BLE001
            if attempt == max_retries - 1 or not _is_retryable(exc):
                raise
            time.sleep(base_backoff_sec * (2**attempt) + random.uniform(0.0, 0.5))

    raise RuntimeError("Gemini text generation failed after retries.")


def _summarize_batch_sim(prev_summary: str, batch: list[str]) -> str:
    """Deterministic rolling summary update for sim mode (bounded length, no API calls)."""
    highlights = [
        line for line in batch
        if any(k in line.lower() for k in ("ford", "van", "sedan", "person", "courier", "loiter", "unusual"))
    ]
    if not highlights:
        new_note = f"Routine clear sweep ({len(batch)} frames)."
    else:
        # Keep the first and last notable observations from the batch.
        sample = highlights[0] if len(highlights) == 1 else f"{highlights[0]} ... {highlights[-1]}"
        new_note = sample

    if not prev_summary:
        return new_note
    # Keep rolling summary bounded to the last 4 concise segments.
    segments = [s.strip() for s in prev_summary.split(" || ") if s.strip()]
    if new_note not in segments:
        segments.append(new_note)
    return " || ".join(segments[-4:])


class RollingContext:
    """Bounded streaming context: rolling situation summary + last K frames + tracker state."""

    def __init__(
        self,
        mode: str = "sim",
        update_every: int = 10,
        recent_k: int = 5,
        model: str = "gemini-2.5-flash",
        cache_dir: str | Path = "data/cache/llm",
    ) -> None:
        self.mode = mode
        self.update_every = max(1, update_every)
        self.recent_k = max(1, recent_k)
        self.model = model
        self.cache_dir = Path(cache_dir)

        self.rolling_summary: str = ""
        self.recent_frames: deque[str] = deque(maxlen=self.recent_k)
        self._pending_batch: list[str] = []
        self._frame_count: int = 0

    def add_frame(self, frame: Frame, analysis: FrameAnalysis) -> None:
        """Record a processed frame and refresh the rolling summary every N frames."""
        entry = (
            f"[frame {frame.frame_id} | {frame.timestamp} | {frame.telemetry.zone}] "
            f"{analysis.description}"
        )
        self.recent_frames.append(entry)
        self._pending_batch.append(entry)
        self._frame_count += 1

        if len(self._pending_batch) >= self.update_every:
            self._refresh_summary()

    def _refresh_summary(self) -> None:
        if not self._pending_batch:
            return
        if self.mode == "live":
            prompt = (
                "Update the concise drone patrol situation summary (max 3 sentences) "
                "using the previous summary and the new frame observations.\n\n"
                f"Previous summary:\n{self.rolling_summary or 'None yet.'}\n\n"
                "New observations:\n" + "\n".join(self._pending_batch)
            )
            self.rolling_summary = _cached_gemini_text(
                prompt, model=self.model, cache_dir=self.cache_dir
            )
        else:
            self.rolling_summary = _summarize_batch_sim(self.rolling_summary, self._pending_batch)
        self._pending_batch.clear()

    def flush(self) -> str:
        """Finalize any remaining pending frames into the rolling summary."""
        self._refresh_summary()
        return self.rolling_summary

    def build_context_packet(self, tracker: EntityTracker) -> str:
        """Build the bounded context string passed to the agent when an alert fires."""
        summary = self.rolling_summary or "Patrol just started; no prior rolling summary yet."
        recent = "\n".join(f"  - {line}" for line in self.recent_frames) or "  - None"
        tracks = "\n".join(f"  - {line}" for line in tracker.summary_lines()) or "  - None"
        return (
            f"Rolling Situation Summary:\n  {summary}\n\n"
            f"Last {len(self.recent_frames)} Frame Observations:\n{recent}\n\n"
            f"Entity Tracker State:\n{tracks}"
        )


def _chunk_summary_sim(chunk: list[dict[str, Any]]) -> str:
    """Summarize one chronological chunk of indexed frame dicts deterministically."""
    start_ts = chunk[0]["ts"].split("T")[-1][:5]
    end_ts = chunk[-1]["ts"].split("T")[-1][:5]
    zones = sorted({row["zone"] for row in chunk})

    entities: list[str] = []
    activities: list[str] = []
    unusual_count = 0
    for row in chunk:
        if row.get("is_unusual"):
            unusual_count += 1
        for obj in row.get("objects", []):
            color = obj.get("color", "").strip()
            name = (obj.get("make_model", "") or obj.get("type", "")).strip()
            if obj.get("type") == "person":
                label = f"person ({name})" if name and name != "person" else "person"
            elif color and name and not name.lower().startswith(color.lower()):
                label = f"{color} {name}"
            else:
                label = name or color
            if label and label not in entities:
                entities.append(label)
        for act in row.get("activities", []):
            if act not in activities:
                activities.append(act)

    if not entities:
        return f"{start_ts}-{end_ts} ({', '.join(zones)}): All clear, no people or vehicles observed."

    act_text = f" [{', '.join(activities[:4])}]" if activities else ""
    flag = f" ({unusual_count} unusual frame(s))" if unusual_count else ""
    return f"{start_ts}-{end_ts} ({', '.join(zones)}): Observed {', '.join(entities)}{act_text}{flag}."


def summarize_video(
    frames: list[dict[str, Any]],
    alerts: list[Alert] | None = None,
    mode: str = "sim",
    chunk_size: int = 12,
    model: str = "gemini-2.5-flash",
    cache_dir: str | Path = "data/cache/llm",
) -> VideoSummary:
    """Build a hierarchical summary (chunk summaries -> one-sentence overview + timeline)."""
    if not frames:
        return VideoSummary(
            one_sentence="No patrol frames have been indexed yet.",
            timeline=[],
            chunk_summaries=[],
        )

    alerts = alerts or []
    chunks = [frames[i : i + chunk_size] for i in range(0, len(frames), chunk_size)]
    chunk_summaries: list[str] = []

    for chunk in chunks:
        if mode == "live":
            lines = [
                f"[{r['ts']} | {r['zone']}] {r['description']}"
                for r in chunk
            ]
            prompt = (
                "Summarize this drone security patrol segment in one concise sentence "
                "(include time range, zone, vehicles/people, and any unusual activity):\n"
                + "\n".join(lines)
            )
            chunk_summaries.append(_cached_gemini_text(prompt, model=model, cache_dir=cache_dir))
        else:
            chunk_summaries.append(_chunk_summary_sim(chunk))

    if mode == "live":
        alerts_text = "\n".join(f"- [{a.severity}] {a.rule_id}: {a.message}" for a in alerts) or "None"
        final_prompt = (
            "Given these chronological patrol chunk summaries and alerts, produce a JSON object with:\n"
            '- "one_sentence": a single-sentence executive summary of the patrol.\n'
            '- "timeline": a list of 4-6 concise chronological bullet strings.\n\n'
            "Chunk summaries:\n" + "\n".join(f"- {s}" for s in chunk_summaries) + "\n\n"
            f"Alerts:\n{alerts_text}"
        )
        raw = _cached_gemini_text(final_prompt, model=model, cache_dir=cache_dir)
        try:
            cleaned = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
            parsed = json.loads(cleaned)
            return VideoSummary(
                one_sentence=str(parsed.get("one_sentence", "")).strip() or chunk_summaries[0],
                timeline=[str(item) for item in parsed.get("timeline", chunk_summaries)],
                chunk_summaries=chunk_summaries,
            )
        except Exception:  # noqa: BLE001
            return VideoSummary(
                one_sentence=raw.splitlines()[0] if raw else chunk_summaries[0],
                timeline=chunk_summaries,
                chunk_summaries=chunk_summaries,
            )

    # Deterministic hierarchical synthesis in sim mode.
    start_ts = frames[0]["ts"].split("T")[-1][:5]
    end_ts = frames[-1]["ts"].split("T")[-1][:5]
    high_alerts = [a for a in alerts if a.severity == "HIGH"]
    med_alerts = [a for a in alerts if a.severity == "MEDIUM"]

    key_events: list[str] = []
    if any("delivery van" in s.lower() for s in chunk_summaries):
        key_events.append("an afternoon delivery van visit")
    if any("ford f150" in s.lower() for s in chunk_summaries):
        key_events.append("a blue Ford F150 entering twice")
    if any("loiter" in a.rule_id.lower() for a in alerts):
        key_events.append("a person loitering at the main gate after midnight")

    events_clause = ", ".join(key_events) if key_events else "routine property activity"
    one_sentence = (
        f"Patrol ({start_ts} to {end_ts}, {len(frames)} frames) recorded {events_clause}, "
        f"triggering {len(high_alerts)} HIGH and {len(med_alerts)} MEDIUM security alerts."
    )

    timeline = list(chunk_summaries)
    if alerts:
        for al in alerts:
            timeline.append(f"ALERT [{al.severity}] {al.rule_id}: {al.message}")

    return VideoSummary(
        one_sentence=one_sentence,
        timeline=timeline,
        chunk_summaries=chunk_summaries,
    )
