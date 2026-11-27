"""Hybrid event memory backed by SQLite FTS5 (keyword/time/zone) and ChromaDB (semantic)."""

from __future__ import annotations

import hashlib
import json
import math
import os
import random
import re
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import chromadb
from dotenv import load_dotenv

from src.video import Frame
from src.vlm import FrameAnalysis

load_dotenv()


def _local_hash_embedding(text: str, dim: int = 256) -> list[float]:
    """Deterministic zero-API bag-of-words/character-ngram embedding for sim mode and tests."""
    vec = [0.0] * dim
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    features: list[str] = list(tokens)
    for i in range(len(tokens) - 1):
        features.append(f"{tokens[i]}_{tokens[i + 1]}")
    for tok in tokens:
        if len(tok) >= 4:
            for j in range(len(tok) - 2):
                features.append(f"c:{tok[j:j + 3]}")

    for feat in features:
        digest = hashlib.sha256(feat.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign

    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def _is_retryable_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(tok in msg for tok in ("429", "rate", "quota", "resource_exhausted", "503", "500", "timeout"))


class EventIndex:
    """Hybrid frame index combining SQLite + FTS5 with a ChromaDB vector collection."""

    def __init__(
        self,
        sqlite_path: str | Path = "data/index/events.db",
        chroma_dir: str | Path | None = "data/index/chroma",
        mode: str = "sim",
        embedding_model: str = "gemini-embedding-001",
        embed_cache_dir: str | Path = "data/cache/embeddings",
        collection_name: str = "drone_frames",
        api_key: str | None = None,
    ) -> None:
        self.mode = mode
        self.embedding_model = embedding_model
        self.embed_cache_dir = Path(embed_cache_dir)
        self._api_key = api_key or os.getenv("GEMINI_API_KEY")
        self._genai_client = None

        self.sqlite_path = Path(sqlite_path)
        self.sqlite_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.sqlite_path))
        self.conn.row_factory = sqlite3.Row
        self._init_sqlite()

        if chroma_dir is None:
            self._chroma_client = chromadb.EphemeralClient()
        else:
            Path(chroma_dir).mkdir(parents=True, exist_ok=True)
            self._chroma_client = chromadb.PersistentClient(path=str(chroma_dir))

        self._collection = self._chroma_client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    def _init_sqlite(self) -> None:
        cur = self.conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS frames (
                frame_id INTEGER PRIMARY KEY,
                ts TEXT NOT NULL,
                zone TEXT NOT NULL,
                lat REAL NOT NULL,
                lon REAL NOT NULL,
                altitude REAL NOT NULL,
                description TEXT NOT NULL,
                objects_json TEXT NOT NULL,
                activities_json TEXT NOT NULL,
                persons INTEGER NOT NULL DEFAULT 0,
                vehicles INTEGER NOT NULL DEFAULT 0,
                is_unusual INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        cur.execute(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS frames_fts USING fts5(
                frame_id UNINDEXED,
                description,
                objects_text
            )
            """
        )
        cur.execute("CREATE INDEX IF NOT EXISTS idx_frames_ts ON frames(ts)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_frames_zone ON frames(zone)")
        self.conn.commit()

    def _embed(self, text: str) -> list[float]:
        """Embed text using Gemini embeddings in live mode (cached on disk) or local hash in sim mode."""
        if self.mode != "live":
            return _local_hash_embedding(text)

        text_hash = hashlib.sha256(f"{self.embedding_model}:{text}".encode("utf-8")).hexdigest()
        cache_path = self.embed_cache_dir / f"{text_hash}.json"
        if cache_path.exists():
            return json.loads(cache_path.read_text(encoding="utf-8"))

        if self._genai_client is None:
            if not self._api_key:
                raise RuntimeError("GEMINI_API_KEY is not set. Add it to .env for live embeddings.")
            from google import genai

            self._genai_client = genai.Client(api_key=self._api_key)

        for attempt in range(5):
            try:
                resp = self._genai_client.models.embed_content(
                    model=self.embedding_model,
                    contents=text,
                )
                vector = list(resp.embeddings[0].values)
                self.embed_cache_dir.mkdir(parents=True, exist_ok=True)
                cache_path.write_text(json.dumps(vector), encoding="utf-8")
                return vector
            except Exception as exc:  # noqa: BLE001
                if attempt == 4 or not _is_retryable_error(exc):
                    raise
                time.sleep((2**attempt) + random.uniform(0.0, 0.5))

        raise RuntimeError("Failed to compute Gemini embedding.")

    @staticmethod
    def _objects_to_text(analysis: FrameAnalysis) -> str:
        parts: list[str] = []
        for obj in analysis.objects:
            parts.append(" ".join(p for p in (obj.color, obj.make_model, obj.type) if p))
        return ", ".join(parts)

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "frame_id": row["frame_id"],
            "ts": row["ts"],
            "zone": row["zone"],
            "lat": row["lat"],
            "lon": row["lon"],
            "altitude": row["altitude"],
            "description": row["description"],
            "objects": json.loads(row["objects_json"]),
            "activities": json.loads(row["activities_json"]),
            "persons": row["persons"],
            "vehicles": row["vehicles"],
            "is_unusual": bool(row["is_unusual"]),
        }

    def add_frame(self, frame: Frame, analysis: FrameAnalysis) -> None:
        """Upsert a frame and its structured VLM analysis into SQLite, FTS5, and ChromaDB."""
        objects_json = json.dumps([o.model_dump() for o in analysis.objects])
        activities_json = json.dumps(analysis.activities)
        objects_text = self._objects_to_text(analysis)

        cur = self.conn.cursor()
        cur.execute(
            """
            INSERT OR REPLACE INTO frames
                (frame_id, ts, zone, lat, lon, altitude, description, objects_json, activities_json,
                 persons, vehicles, is_unusual)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                frame.frame_id,
                frame.timestamp,
                frame.telemetry.zone,
                frame.telemetry.lat,
                frame.telemetry.lon,
                frame.telemetry.altitude_m,
                analysis.description,
                objects_json,
                activities_json,
                analysis.persons,
                analysis.vehicles,
                int(analysis.is_unusual),
            ),
        )
        cur.execute("DELETE FROM frames_fts WHERE frame_id = ?", (frame.frame_id,))
        cur.execute(
            "INSERT INTO frames_fts (frame_id, description, objects_text) VALUES (?, ?, ?)",
            (frame.frame_id, analysis.description, objects_text),
        )
        self.conn.commit()

        categories: list[str] = []
        if analysis.vehicles > 0:
            categories.append("vehicle")
        if analysis.persons > 0:
            categories.append("person")
        doc_text = f"{frame.telemetry.zone} | {analysis.description}"
        if objects_text:
            doc_text = f"{doc_text} | objects: {objects_text}"
        if categories:
            doc_text = f"{doc_text} | categories: {' '.join(categories)}"

        self._collection.upsert(
            ids=[str(frame.frame_id)],
            embeddings=[self._embed(doc_text)],
            documents=[doc_text],
            metadatas=[{"frame_id": frame.frame_id, "ts": frame.timestamp, "zone": frame.telemetry.zone}],
        )

    def query_by_time(self, start: str, end: str) -> list[dict[str, Any]]:
        """Return frames whose ISO timestamp falls within [start, end] inclusive."""
        cur = self.conn.execute(
            "SELECT * FROM frames WHERE ts >= ? AND ts <= ? ORDER BY ts ASC, frame_id ASC",
            (start, end),
        )
        return [self._row_to_dict(row) for row in cur.fetchall()]

    def query_by_object(self, name: str) -> list[dict[str, Any]]:
        """Search frames by object name/attributes using SQLite FTS5 over objects and description."""
        tokens = re.findall(r"[A-Za-z0-9]+", name)
        if not tokens:
            return []
        fts_query = " AND ".join(f'"{tok}"' for tok in tokens)
        cur = self.conn.execute(
            """
            SELECT f.*
            FROM frames f
            JOIN frames_fts fts ON f.frame_id = fts.frame_id
            WHERE frames_fts MATCH ?
            ORDER BY f.ts ASC, f.frame_id ASC
            """,
            (fts_query,),
        )
        return [self._row_to_dict(row) for row in cur.fetchall()]

    def query_by_zone(self, zone: str) -> list[dict[str, Any]]:
        """Return all frames recorded in a given property zone (case-insensitive)."""
        cur = self.conn.execute(
            "SELECT * FROM frames WHERE LOWER(zone) = LOWER(?) ORDER BY ts ASC, frame_id ASC",
            (zone,),
        )
        return [self._row_to_dict(row) for row in cur.fetchall()]

    def semantic_search(self, text: str, k: int = 5) -> list[dict[str, Any]]:
        """Run vector similarity search in ChromaDB and hydrate full frame records from SQLite."""
        total = self._collection.count()
        if total == 0:
            return []
        n_results = min(k, total)
        res = self._collection.query(
            query_embeddings=[self._embed(text)],
            n_results=n_results,
        )
        ids = res.get("ids", [[]])[0]
        distances = res.get("distances", [[]])[0]
        if not ids:
            return []

        results: list[dict[str, Any]] = []
        for str_id, dist in zip(ids, distances):
            cur = self.conn.execute("SELECT * FROM frames WHERE frame_id = ?", (int(str_id),))
            row = cur.fetchone()
            if row is not None:
                item = self._row_to_dict(row)
                item["score"] = round(1.0 - float(dist), 4)
                results.append(item)
        return results

    def count_entity(self, name: str, gap_seconds: float = 300.0) -> dict[str, Any]:
        """Count matching frames and distinct visits (separated by gap_seconds) for an entity name."""
        matches = self.query_by_object(name)
        if not matches:
            return {
                "entity": name,
                "frame_count": 0,
                "visit_count": 0,
                "first_seen": None,
                "last_seen": None,
                "zones": [],
            }

        visits = 1
        prev_ts = datetime.fromisoformat(matches[0]["ts"])
        for row in matches[1:]:
            curr_ts = datetime.fromisoformat(row["ts"])
            if (curr_ts - prev_ts).total_seconds() > gap_seconds:
                visits += 1
            prev_ts = curr_ts

        zones: list[str] = []
        for row in matches:
            if row["zone"] not in zones:
                zones.append(row["zone"])

        return {
            "entity": name,
            "frame_count": len(matches),
            "visit_count": visits,
            "first_seen": matches[0]["ts"],
            "last_seen": matches[-1]["ts"],
            "zones": zones,
        }

    def list_all_frames(self) -> list[dict[str, Any]]:
        """Return all indexed frames ordered chronologically."""
        cur = self.conn.execute("SELECT * FROM frames ORDER BY ts ASC, frame_id ASC")
        return [self._row_to_dict(row) for row in cur.fetchall()]

    def close(self) -> None:
        """Close the SQLite database connection."""
        self.conn.close()
