import hashlib
import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Callable, Iterable, Mapping, Optional

from PIL import Image


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


@dataclass(frozen=True)
class Observation:
    id: str
    report_id: str
    sha256: str
    perceptual_hash: str
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    observed_at: str = field(default_factory=_utc_now)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "report_id": self.report_id,
            "sha256": self.sha256,
            "perceptual_hash": self.perceptual_hash,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "observed_at": self.observed_at,
        }


@dataclass(frozen=True)
class DuplicateResult:
    is_duplicate: bool
    match_type: Optional[str]
    observation_id: str
    canonical_observation_id: str
    perceptual_distance: Optional[int]
    independent_count_increment: int
    geo_time_cluster_id: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "is_duplicate": self.is_duplicate,
            "match_type": self.match_type,
            "observation_id": self.observation_id,
            "canonical_observation_id": self.canonical_observation_id,
            "perceptual_distance": self.perceptual_distance,
            "independent_count_increment": self.independent_count_increment,
            "geo_time_cluster_id": self.geo_time_cluster_id,
        }


GeoTimeClusterHook = Callable[[Mapping, Iterable[Observation]], Optional[str]]


class DuplicateDetectionService:
    def __init__(
        self,
        database: str | Path,
        perceptual_max_distance: int = 8,
        hash_size: int = 8,
        geo_time_cluster_hook: Optional[GeoTimeClusterHook] = None,
    ):
        if perceptual_max_distance < 0:
            raise ValueError("perceptual_max_distance cannot be negative")
        if hash_size < 2:
            raise ValueError("hash_size must be at least 2")

        self.database = str(database)
        if self.database != ":memory:":
            Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        self.perceptual_max_distance = perceptual_max_distance
        self.hash_size = hash_size
        self.geo_time_cluster_hook = geo_time_cluster_hook
        self._connection = sqlite3.connect(
            self.database,
            check_same_thread=False,
        )
        self._connection.row_factory = sqlite3.Row
        self._create_schema()

    def close(self) -> None:
        self._connection.close()

    def set_geo_time_cluster_hook(self, hook: Optional[GeoTimeClusterHook]) -> None:
        self.geo_time_cluster_hook = hook

    def _create_schema(self) -> None:
        with self._connection as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS observations (
                    id TEXT PRIMARY KEY,
                    report_id TEXT NOT NULL UNIQUE,
                    owner_id TEXT,
                    sha256 TEXT NOT NULL,
                    perceptual_hash TEXT NOT NULL,
                    latitude REAL,
                    longitude REAL,
                    observed_at TEXT NOT NULL
                )
                """
            )
            columns = {row["name"] for row in connection.execute("PRAGMA table_info(observations)").fetchall()}
            if "owner_id" not in columns:
                connection.execute("ALTER TABLE observations ADD COLUMN owner_id TEXT")
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_observations_sha256 ON observations(sha256)"
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS duplicate_links (
                    observation_id TEXT PRIMARY KEY,
                    canonical_observation_id TEXT NOT NULL,
                    report_id TEXT NOT NULL,
                    match_type TEXT NOT NULL,
                    perceptual_distance INTEGER,
                    linked_at TEXT NOT NULL,
                    FOREIGN KEY (canonical_observation_id)
                        REFERENCES observations(id)
                )
                """
            )

    @staticmethod
    def sha256(image_bytes: bytes) -> str:
        return hashlib.sha256(image_bytes).hexdigest()

    def perceptual_hash(self, image_bytes: bytes) -> tuple[str, int]:
        try:
            from imagehash import phash
        except ImportError as exc:
            raise RuntimeError(
                "ImageHash support is unavailable; install imagehash"
            ) from exc

        with Image.open(BytesIO(image_bytes)) as image:
            image.load()
            value = phash(image.convert("RGB"), hash_size=self.hash_size)
        return str(value), int(value.hash.reshape(-1).sum())

    def detect(
        self,
        observation_id: str,
        report_id: str,
        image_bytes: bytes,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        observed_at: Optional[str] = None,
        owner_id: Optional[str] = None,
    ) -> DuplicateResult:
        sha256 = self.sha256(image_bytes)
        perceptual_hash, _ = self.perceptual_hash(image_bytes)
        observed_at = observed_at or _utc_now()

        exact = self._get_exact(sha256, owner_id)
        if exact is not None:
            return self._duplicate_result(
                observation_id=observation_id,
                report_id=report_id,
                sha256=sha256,
                perceptual_hash=perceptual_hash,
                latitude=latitude,
                longitude=longitude,
                observed_at=observed_at,
                match=exact,
                match_type="exact_sha256",
                perceptual_distance=0,
            )

        best = self._get_perceptual_match(perceptual_hash, owner_id)
        if best is not None:
            return self._duplicate_result(
                observation_id=observation_id,
                report_id=report_id,
                sha256=sha256,
                perceptual_hash=perceptual_hash,
                latitude=latitude,
                longitude=longitude,
                observed_at=observed_at,
                match=best[0],
                match_type="perceptual_hash",
                perceptual_distance=best[1],
            )

        observation = Observation(
            id=observation_id,
            report_id=report_id,
            sha256=sha256,
            perceptual_hash=perceptual_hash,
            latitude=latitude,
            longitude=longitude,
            observed_at=observed_at,
        )
        self._insert(observation, owner_id)
        cluster_id = self._run_geo_time_hook(
            {
                "observation_id": observation_id,
                "report_id": report_id,
                "latitude": latitude,
                "longitude": longitude,
                "observed_at": observed_at,
            },
        )
        return DuplicateResult(
            is_duplicate=False,
            match_type=None,
            observation_id=observation_id,
            canonical_observation_id=observation_id,
            perceptual_distance=None,
            independent_count_increment=1,
            geo_time_cluster_id=cluster_id,
        )

    def list_observations(self) -> list[Observation]:
        rows = self._connection.execute(
            "SELECT * FROM observations ORDER BY observed_at ASC"
        ).fetchall()
        return [self._observation_from_row(row) for row in rows]

    def get_observation(self, observation_id: str) -> Optional[Observation]:
        row = self._connection.execute(
            "SELECT * FROM observations WHERE id = ?", (observation_id,)
        ).fetchone()
        return self._observation_from_row(row) if row else None

    def _duplicate_result(
        self,
        observation_id: str,
        report_id: str,
        sha256: str,
        perceptual_hash: str,
        latitude: Optional[float],
        longitude: Optional[float],
        observed_at: str,
        match: Observation,
        match_type: str,
        perceptual_distance: Optional[int],
    ) -> DuplicateResult:
        with self._connection as connection:
            connection.execute(
                """
                INSERT OR REPLACE INTO duplicate_links (
                    observation_id, canonical_observation_id, report_id,
                    match_type, perceptual_distance, linked_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    observation_id,
                    match.id,
                    report_id,
                    match_type,
                    perceptual_distance,
                    observed_at,
                ),
            )
        cluster_id = self._run_geo_time_hook(
            {
                "observation_id": observation_id,
                "report_id": report_id,
                "latitude": latitude,
                "longitude": longitude,
                "observed_at": observed_at,
            },
        )
        return DuplicateResult(
            is_duplicate=True,
            match_type=match_type,
            observation_id=observation_id,
            canonical_observation_id=match.id,
            perceptual_distance=perceptual_distance,
            independent_count_increment=0,
            geo_time_cluster_id=cluster_id,
        )

    def _get_exact(self, sha256: str, owner_id: Optional[str]) -> Optional[Observation]:
        row = self._connection.execute(
            "SELECT * FROM observations WHERE sha256 = ? AND (? IS NULL OR owner_id = ?) ORDER BY observed_at ASC LIMIT 1",
            (sha256, owner_id, owner_id),
        ).fetchone()
        return self._observation_from_row(row) if row else None

    def _get_perceptual_match(
        self,
        perceptual_hash: str,
        owner_id: Optional[str],
    ) -> Optional[tuple[Observation, int]]:
        try:
            from imagehash import hex_to_hash
        except ImportError as exc:
            raise RuntimeError(
                "ImageHash support is unavailable; install imagehash"
            ) from exc

        candidate = hex_to_hash(perceptual_hash)
        best: Optional[tuple[Observation, int]] = None
        rows = self._connection.execute(
            "SELECT * FROM observations WHERE (? IS NULL OR owner_id = ?) ORDER BY observed_at ASC",
            (owner_id, owner_id),
        ).fetchall()
        for row in rows:
            observation = self._observation_from_row(row)
            distance = candidate - hex_to_hash(observation.perceptual_hash)
            if distance <= self.perceptual_max_distance:
                if best is None or distance < best[1]:
                    best = (observation, distance)
        return best

    def _insert(self, observation: Observation, owner_id: Optional[str]) -> None:
        with self._connection as connection:
            connection.execute(
                """
                INSERT INTO observations (
                    id, report_id, owner_id, sha256, perceptual_hash,
                    latitude, longitude, observed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    observation.id,
                    observation.report_id,
                    owner_id,
                    observation.sha256,
                    observation.perceptual_hash,
                    observation.latitude,
                    observation.longitude,
                    observation.observed_at,
                ),
            )

    def _run_geo_time_hook(self, candidate: Mapping) -> Optional[str]:
        if self.geo_time_cluster_hook is None:
            return None
        try:
            return self.geo_time_cluster_hook(candidate, self.list_observations())
        except Exception:
            return None

    @staticmethod
    def _observation_from_row(row: sqlite3.Row) -> Observation:
        return Observation(
            id=row["id"],
            report_id=row["report_id"],
            sha256=row["sha256"],
            perceptual_hash=row["perceptual_hash"],
            latitude=row["latitude"],
            longitude=row["longitude"],
            observed_at=row["observed_at"],
        )
