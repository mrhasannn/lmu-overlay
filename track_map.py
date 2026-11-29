"""Learns and persists an LMU circuit outline from shared-memory car positions."""
from __future__ import annotations

import json
import math
import os
import re
from pathlib import Path


def _slug(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]+", "_", str(value).strip()).strip("._-")[:64] or "track"


class TrackMapRecorder:
    def __init__(self, data_dir: str | os.PathLike | None = None, bins: int = 720):
        self.data_dir = Path(data_dir or (Path.home() / ".lmu_hybrid" / "maps"))
        self.bin_count = max(240, int(bins))
        self.track = ""
        self.track_len = 0.0
        self.path: Path | None = None
        self.map: dict | None = None
        self._sums = [[0.0, 0.0, 0] for _ in range(self.bin_count)]
        self._previous: dict[int, tuple[int, float, float]] = {}
        self._last_sample_time = None

    def _reset(self, track: str, length: float) -> None:
        self.track, self.track_len = track, length
        self.path = self.data_dir / f"{_slug(track)}__{int(round(length))}.json"
        self.map = None
        self._sums = [[0.0, 0.0, 0] for _ in range(self.bin_count)]
        self._previous = {}
        self._last_sample_time = None
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            pts = saved.get("points", [])
            if saved.get("track") == track and abs(float(saved.get("track_len", 0)) - length) <= max(5.0, length * 0.001) and len(pts) == self.bin_count:
                self.map = saved
        except (OSError, ValueError, TypeError):
            pass

    def progress(self) -> float:
        if self.map:
            return 1.0
        return sum(1 for _, _, n in self._sums if n) / self.bin_count

    @staticmethod
    def _add(bucket: list, x: float, z: float) -> None:
        bucket[0] += x
        bucket[1] += z
        bucket[2] += 1

    def update(self, snapshot: dict | None) -> dict | None:
        if not snapshot:
            return self.map
        track = str(snapshot.get("track", ""))
        length = float(snapshot.get("track_len", 0) or 0)
        if not track or length < 100:
            return self.map
        if track != self.track or abs(length - self.track_len) > max(5.0, self.track_len * 0.001):
            self._reset(track, length)
        if self.map:
            return self.map
        stamp = snapshot.get("sample_time")
        if stamp is not None and stamp == self._last_sample_time:
            return self.map
        self._last_sample_time = stamp

        for car in snapshot.get("track_points", []):
            try:
                car_id = int(car["id"])
                dist = float(car["dist"])
                x, z = float(car["x"]), float(car["z"])
                speed = float(car["speed"])
                pit = bool(car.get("pit", False))
                garage = bool(car.get("garage", False))
                control = int(car.get("control", 0))
                lateral, edge = float(car.get("lateral", 0)), float(car.get("edge", 0))
            except (KeyError, TypeError, ValueError):
                continue
            if pit or garage or control < 0 or speed < 5.0 or not (0 <= dist < length):
                self._previous.pop(car_id, None)
                continue
            if edge > 0 and abs(lateral) > abs(edge) + 1.0:
                self._previous.pop(car_id, None)
                continue
            index = min(self.bin_count - 1, int((dist / length) * self.bin_count))
            self._add(self._sums[index], x, z)
            previous = self._previous.get(car_id)
            if previous:
                old_index, old_x, old_z = previous
                gap = (index - old_index) % self.bin_count
                if 2 <= gap <= 8:
                    for k in range(1, gap):
                        f = k / gap
                        self._add(self._sums[(old_index + k) % self.bin_count], old_x + (x - old_x) * f, old_z + (z - old_z) * f)
            self._previous[car_id] = (index, x, z)

        if self.progress() >= 0.94:
            self._finish()
        return self.map

    def _finish(self) -> None:
        known = [i for i, (_, _, n) in enumerate(self._sums) if n]
        if len(known) < self.bin_count * 0.7:
            return
        points: list[list[float] | None] = []
        for x, z, n in self._sums:
            points.append([x / n, z / n] if n else None)
        # Fill short missing stretches circularly using the nearest known bins.
        for i, point in enumerate(points):
            if point is not None:
                continue
            left = next((k for k in range(1, self.bin_count) if points[(i - k) % self.bin_count] is not None), None)
            right = next((k for k in range(1, self.bin_count) if points[(i + k) % self.bin_count] is not None), None)
            if left is None or right is None:
                continue
            a, b = points[(i - left) % self.bin_count], points[(i + right) % self.bin_count]
            if a is None or b is None:
                continue
            f = left / (left + right)
            points[i] = [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f]
        if any(p is None for p in points):
            return
        clean = [[round(float(p[0]), 2), round(float(p[1]), 2)] for p in points]
        xs, zs = [p[0] for p in clean], [p[1] for p in clean]
        self.map = {
            "schema": 1,
            "track": self.track,
            "track_len": self.track_len,
            "points": clean,
            "bounds": [min(xs), min(zs), max(xs), max(zs)],
            "source": "learned-from-lmu-telemetry",
        }
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.map, separators=(",", ":")), encoding="utf-8")
        except OSError:
            pass

    def clear(self) -> None:
        try:
            if self.path:
                self.path.unlink(missing_ok=True)
        except OSError:
            pass
        self.map = None
        self._sums = [[0.0, 0.0, 0] for _ in range(self.bin_count)]
        self._previous = {}
