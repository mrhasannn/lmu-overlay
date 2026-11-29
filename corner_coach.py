"""Local, telemetry-learned corner reference and speed guidance for LMU.

The coach learns only from valid, on-track laps in the same car/track combination.
It does not ship guessed braking points or generic target speeds.
"""
from __future__ import annotations

import bisect
import json
import math
import os
import re
from pathlib import Path

CRAWL_MPS = 5.0
DEFAULT_BRAKE_ON = 0.12
DEFAULT_THROTTLE_ON = 0.18
DEFAULT_TURN_IN_ON = 0.22
DEFAULT_TURN_IN_OFF = 0.12


def _slug(value: str) -> str:
    value = re.sub(r"[^a-zA-Z0-9._-]+", "_", str(value).strip()).strip("._-")
    return value[:64] or "unknown"


def _wrap_distance(a: float, b: float, length: float) -> float:
    return (a - b) % length


class CornerCoach:
    """Records clean laps and provides a distance-synchronised speed reference."""

    def __init__(self, data_dir: str | os.PathLike | None = None,
                 brake_on: float = DEFAULT_BRAKE_ON,
                 throttle_on: float = DEFAULT_THROTTLE_ON,
                 approach_limit_m: float = 900.0):
        self.data_dir = Path(data_dir or (Path.home() / ".lmu_hybrid" / "corners"))
        self.brake_on = float(brake_on)
        self.throttle_on = float(throttle_on)
        self.turn_in_on = DEFAULT_TURN_IN_ON
        self.turn_in_off = DEFAULT_TURN_IN_OFF
        self.approach_limit_m = float(approach_limit_m)
        self.track = ""
        self.car = ""
        self.track_len = 0.0
        self.path: Path | None = None
        self.profile: dict | None = None
        self.current_lap = None
        self.current_samples: list[list[float]] = []
        self.current_corners: list[dict] = []
        self.corner_state: dict | None = None
        self.peak_speed = 0.0
        self.clean_lap = True
        self.last_dist: float | None = None
        self.current_lap_start_et: float | None = None
        self.last_elapsed_time: float | None = None
        self.laps_recorded = 0
        self.last_recommendation: dict = {"available": False, "message": "Waiting for LMU"}

    def _select_profile(self, track: str, car: str, length: float) -> None:
        changed = (track != self.track or car != self.car or
                   abs(length - self.track_len) > max(5.0, self.track_len * 0.001))
        if not changed:
            return
        self.track, self.car, self.track_len = track, car, float(length)
        self.current_lap = None
        self.current_samples = []
        self.current_corners = []
        self.corner_state = None
        self.peak_speed = 0.0
        self.clean_lap = True
        self.last_dist = None
        self.current_lap_start_et = None
        self.last_elapsed_time = None
        self.profile = None
        self.laps_recorded = 0
        self.path = self.data_dir / f"{_slug(track)}__{_slug(car)}.json"
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if (data.get("track") == track and data.get("car") == car and
                    abs(float(data.get("track_len", 0)) - length) <= max(5.0, length * 0.001) and
                    int(data.get("schema", 0)) >= 2 and
                    len(data.get("samples", [])) >= 50 and
                    all(len(point) >= 3 for point in data.get("samples", [])) and data.get("corners")):
                self.profile = data
                self.laps_recorded = int(data.get("recorded_laps", 0))
        except (OSError, ValueError, TypeError):
            pass

    def _close_corner(self, exit_speed: float, exit_dist: float) -> None:
        c = self.corner_state
        if not c:
            return
        span = _wrap_distance(exit_dist, c["brake_dist"], self.track_len)
        # Ignore accidental pedal taps and tiny lift events.
        if span >= 12.0 and c["entry_speed"] >= 12.0 and c["min_speed"] < c["entry_speed"] * 0.94:
            self.current_corners.append({
                "brake_dist": round(c["brake_dist"], 2),
                "apex_dist": round(c["apex_dist"], 2),
                "throttle_dist": round(exit_dist, 2),
                "entry_speed": round(c["entry_speed"], 3),
                "apex_speed": round(c["min_speed"], 3),
                "exit_speed": round(max(0.0, exit_speed), 3),
                "entry_type": c.get("entry_type", "BRAKE"),
            })
        self.corner_state = None
        self.peak_speed = max(0.0, exit_speed)

    def _finish_lap(self, lap_time: float) -> None:
        length = self.track_len
        if (not self.clean_lap or length <= 0 or lap_time < 20 or lap_time > 1200 or
                len(self.current_samples) < max(80, int(length / 12))):
            return
        if self.corner_state:
            # An unfinished corner at the line is not a usable reference event.
            self.corner_state = None
        corners = sorted(self.current_corners, key=lambda c: c["brake_dist"])
        if not corners:
            return
        # Remove duplicate samples at almost identical distances and keep the latest reading.
        samples = sorted(self.current_samples, key=lambda p: p[0])
        compact: list[list[float]] = []
        for point in samples:
            if compact and point[0] - compact[-1][0] < 0.35:
                compact[-1] = point
            else:
                compact.append(point)
        if len(compact) < 50:
            return
        self.laps_recorded += 1
        old_time = float(self.profile.get("lap_time", math.inf)) if self.profile else math.inf
        # Fastest clean lap becomes the speed reference. Keep the count of all learned laps.
        if lap_time < old_time:
            for i, corner in enumerate(corners, 1):
                corner["number"] = i
            self.profile = {
                "schema": 2,
                "track": self.track,
                "track_len": self.track_len,
                "car": self.car,
                "lap_time": round(float(lap_time), 3),
                "recorded_laps": self.laps_recorded,
                "samples": [[round(d, 2), round(v, 3), round(t, 3)] for d, v, t in compact],
                "corners": corners,
            }
            try:
                self.data_dir.mkdir(parents=True, exist_ok=True)
                self.path.write_text(json.dumps(self.profile, separators=(",", ":")), encoding="utf-8")
            except OSError:
                pass
        elif self.profile:
            self.profile["recorded_laps"] = self.laps_recorded
            try:
                self.path.write_text(json.dumps(self.profile, separators=(",", ":")), encoding="utf-8")
            except OSError:
                pass

    def update(self, s: dict | None) -> dict:
        if not s:
            self.last_recommendation = {"available": False, "message": "Waiting for LMU"}
            return self.last_recommendation
        track, car = str(s.get("track", "")), str(s.get("car", "Unknown car"))
        length = float(s.get("track_len", 0) or 0)
        if not track or not car or length <= 0:
            self.last_recommendation = {"available": False, "message": "Waiting for track and car data"}
            return self.last_recommendation
        self._select_profile(track, car, length)

        lap = s.get("lap")
        dist = float(s.get("player_dist", 0.0) or 0.0) % length
        speed = max(0.0, float(s.get("speed", 0.0) or 0.0)) / 3.6
        brake = max(0.0, min(1.0, float(s.get("brake", 0.0) or 0.0)))
        throttle = max(0.0, min(1.0, float(s.get("throttle", 0.0) or 0.0)))
        steer = abs(float(s.get("steer", 0.0) or 0.0))
        elapsed = float(s.get("elapsed_time", 0.0) or 0.0)
        valid = bool(s.get("lap_valid", True))
        on_track = bool(s.get("on_track", True)) and not bool(s.get("in_pits", False))

        # A new session may reuse the same track/car and reset LMU's elapsed clock.
        if self.last_elapsed_time is not None and elapsed + 0.5 < self.last_elapsed_time:
            self.current_lap = None
            self.current_samples = []
            self.current_corners = []
            self.corner_state = None
            self.peak_speed = 0.0
            self.clean_lap = True
            self.current_lap_start_et = None
            self.last_dist = None

        lap_start = float(s.get("lap_start_time", 0.0) or 0.0)
        if self.current_lap is None:
            self.current_lap = lap
            self.current_lap_start_et = lap_start if lap_start > 0 else elapsed
        elif lap is not None and lap != self.current_lap:
            last_time = float(s.get("last_lap_time", 0.0) or 0.0)
            if last_time <= 0 and self.current_lap_start_et is not None and elapsed > self.current_lap_start_et:
                last_time = elapsed - self.current_lap_start_et
            self._finish_lap(last_time)
            self.current_lap = lap
            self.current_samples = []
            self.current_corners = []
            self.corner_state = None
            self.peak_speed = 0.0
            self.clean_lap = True
            self.current_lap_start_et = lap_start if lap_start > 0 else elapsed
            self.last_dist = None

        if not valid:
            self.clean_lap = False
            self.corner_state = None
        elif not on_track:
            # Sitting in the garage before the first timed sample does not invalidate a lap.
            if self.current_samples:
                self.clean_lap = False
            self.corner_state = None
        elif speed >= CRAWL_MPS:
            if self.last_dist is not None:
                # A large backwards jump without a lap change generally means a reset/teleport.
                delta = (dist - self.last_dist) % length
                if delta > 120.0 and delta < length - 120.0:
                    self.clean_lap = False
            lap_elapsed = max(0.0, elapsed - (self.current_lap_start_et if self.current_lap_start_et is not None else elapsed))
            self.current_samples.append([dist, speed, lap_elapsed])
            if self.corner_state is None:
                self.peak_speed = max(self.peak_speed, speed)
                if brake >= self.brake_on and speed >= 12.0:
                    self.corner_state = {
                        "brake_dist": dist,
                        "entry_speed": max(speed, self.peak_speed),
                        "min_speed": speed,
                        "apex_dist": dist,
                        "entry_type": "BRAKE",
                    }
                elif steer >= self.turn_in_on and speed >= 12.0:
                    # Lift/coast corners still count. If the driver later brakes, the event is
                    # promoted to a brake-defined corner and its braking point is moved forward.
                    self.corner_state = {
                        "brake_dist": dist,
                        "entry_speed": max(speed, self.peak_speed),
                        "min_speed": speed,
                        "apex_dist": dist,
                        "entry_type": "TURN",
                    }
            else:
                if self.corner_state.get("entry_type") == "TURN" and brake >= self.brake_on:
                    self.corner_state["entry_type"] = "BRAKE"
                    self.corner_state["brake_dist"] = dist
                    self.corner_state["entry_speed"] = max(speed, self.peak_speed)
                    self.corner_state["min_speed"] = speed
                    self.corner_state["apex_dist"] = dist
                if speed < self.corner_state["min_speed"]:
                    self.corner_state["min_speed"] = speed
                    self.corner_state["apex_dist"] = dist
                if self.corner_state.get("entry_type") == "BRAKE":
                    if throttle >= self.throttle_on and brake < self.brake_on:
                        self._close_corner(speed, dist)
                elif steer <= self.turn_in_off and _wrap_distance(dist, self.corner_state["brake_dist"], length) >= 20.0:
                    self._close_corner(speed, dist)
        self.last_dist = dist
        self.last_elapsed_time = elapsed
        lap_elapsed = max(0.0, elapsed - (self.current_lap_start_et if self.current_lap_start_et is not None else elapsed))
        self.last_recommendation = self.recommendation(dist, speed, lap_elapsed)
        return self.last_recommendation

    def _reference_value(self, dist: float, column: int) -> float | None:
        if not self.profile:
            return None
        pts = self.profile.get("samples", [])
        if len(pts) < 2 or any(len(p) <= column for p in pts):
            return None
        xs = [p[0] for p in pts]
        i = bisect.bisect_right(xs, dist)
        if i == 0:
            a, b = pts[-1], pts[0]
            x0, x1 = a[0] - self.track_len, b[0]
            y0 = float(a[column]) - float(self.profile.get("lap_time", 0.0)) if column == 2 else float(a[column])
            y1 = float(b[column])
            x = dist
        elif i >= len(pts):
            a, b = pts[-1], pts[0]
            x0, x1 = a[0], b[0] + self.track_len
            y0 = float(a[column])
            y1 = float(b[column]) + (float(self.profile.get("lap_time", 0.0)) if column == 2 else 0.0)
            x = dist
        else:
            a, b = pts[i - 1], pts[i]
            x0, x1 = a[0], b[0]
            y0, y1 = float(a[column]), float(b[column])
            x = dist
        if x1 <= x0:
            return y0
        t = max(0.0, min(1.0, (x - x0) / (x1 - x0)))
        return y0 + (y1 - y0) * t

    def _reference_speed(self, dist: float) -> float | None:
        return self._reference_value(dist, 1)

    def _reference_time(self, dist: float) -> float | None:
        return self._reference_value(dist, 2)

    def recommendation(self, dist: float, speed_mps: float, lap_elapsed: float | None = None) -> dict:
        if not self.profile:
            return {
                "available": False,
                "message": "Complete a clean lap to create a reference",
                "recorded_laps": self.laps_recorded,
                "track": self.track,
                "car": self.car,
            }
        corners = self.profile.get("corners", [])
        if not corners:
            return {"available": False, "message": "No braking zones learned yet", "recorded_laps": self.laps_recorded}
        active = None
        upcoming = None
        nearest = self.approach_limit_m + 1
        for corner in corners:
            brake_dist = float(corner["brake_dist"])
            throttle_dist = float(corner["throttle_dist"])
            span = _wrap_distance(throttle_dist, brake_dist, self.track_len)
            since_brake = _wrap_distance(dist, brake_dist, self.track_len)
            if since_brake <= span and span > 0:
                active = corner
                break
            ahead = _wrap_distance(brake_dist, dist, self.track_len)
            if 0 < ahead < nearest:
                nearest, upcoming = ahead, corner
        chosen = active or upcoming
        reference_time = self._reference_time(dist)
        lap_delta = (float(lap_elapsed) - reference_time
                     if lap_elapsed is not None and reference_time is not None else None)
        if not chosen or (not active and nearest > self.approach_limit_m):
            return {"available": True, "message": "Reference loaded — no corner nearby",
                    "reference_lap": self.profile.get("lap_time"), "lap_delta": lap_delta}
        ref_speed = self._reference_speed(dist)
        if ref_speed is None:
            return {"available": False, "message": "Reference speed unavailable"}
        target_kmh = ref_speed * 3.6
        current_kmh = speed_mps * 3.6
        delta_kmh = current_kmh - target_kmh
        apex_kmh = float(chosen["apex_speed"]) * 3.6
        entry_type = str(chosen.get("entry_type", "BRAKE"))
        if active:
            status = "BRAKING" if (entry_type == "BRAKE" and self.corner_state) or (current_kmh > apex_kmh + 8 and delta_kmh > 2) else "CORNER"
            brake_in = 0.0
        else:
            brake_in = max(0.0, nearest)
            if brake_in <= 12:
                status = "BRAKE NOW" if entry_type == "BRAKE" else "TURN IN NOW"
            elif delta_kmh >= 7:
                status = "SLOW DOWN"
            else:
                status = "APPROACH"
        return {
            "available": True,
            "status": status,
            "corner": int(chosen.get("number", 0)),
            "distance_to_brake": brake_in,
            "current_speed": current_kmh,
            "target_speed": target_kmh,
            "speed_delta": delta_kmh,
            "apex_speed": apex_kmh,
            "entry_speed": float(chosen["entry_speed"]) * 3.6,
            "reference_lap": float(self.profile.get("lap_time", 0.0)),
            "lap_delta": lap_delta,
            "recorded_laps": self.laps_recorded,
            "active": bool(active),
            "entry_type": entry_type,
        }
