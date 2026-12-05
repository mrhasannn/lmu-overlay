"""LMU Hybrid Overlay: relative, fuel/energy, tyres and inputs for Le Mans Ultimate.

Python + PySide6. Reads LMU's built-in shared memory (LMU_Data) through the
MIT-licensed pyLMUSharedMemory reader in ./lmu_reader. No game plugin needed,
but Settings > Gameplay > Enable Plugins must be ON in LMU (restart the game
after enabling) and the game must run borderless/windowed.

Run:   python lmu_hybrid.py          (with LMU running)
       python lmu_hybrid.py --demo   (fake data, to arrange the layout)
Control: system tray icon -> Edit mode (drag = move, mouse wheel = resize).
"""
import argparse
import json
import math
import os
import sys
import time
from collections import deque

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QInputDialog, QMenu, QMessageBox, QSystemTrayIcon, QWidget

CFG_PATH = os.path.join(os.path.expanduser("~"), ".lmu_hybrid.json")
DATA_DIR = os.path.join(os.path.expanduser("~"), ".lmu_hybrid")
from corner_coach import CornerCoach
from track_map import TrackMapRecorder
from control_panel import ControlPanel
from extra_widgets import (DashWidget, FuelCalcWidget, GForceWidget, PedalTraceWidget, ShiftLightsWidget,
                           StartLightsWidget, SteeringWidget, WeatherWidget)
from overlay_base import CLASS_COLORS, GREY, WHITE, YELLOW, Overlay
from perf_box import LapTimerBox, DeltaBox


# ----------------------------------------------------------------- data ----
def build_snapshot(root):
    """Convert LMU shared memory to a compact, UI-friendly snapshot."""
    if not root.generic.gameVersion or not root.telemetry.playerHasVehicle:
        return None
    tel, sc = root.telemetry, root.scoring
    t = tel.telemInfo[tel.playerVehicleIdx]
    si = sc.scoringInfo
    cars, track_points, me_est, me_info = [], [], 0.0, None
    for i in range(si.mNumVehicles):
        v = sc.vehScoringInfo[i]
        is_player = bool(v.mIsPlayer)
        if is_player:
            me_info = v
            me_est = v.mEstimatedLapTime or v.mBestLapTime
        vel_v = v.mLocalVel
        car_speed = math.sqrt(vel_v.x ** 2 + vel_v.y ** 2 + vel_v.z ** 2)
        pos = v.mPos
        track_points.append(dict(
            id=int(v.mID), dist=float(v.mLapDist), x=float(pos.x), z=float(pos.z),
            speed=car_speed, pit=bool(v.mInPits), garage=bool(v.mInGarageStall),
            control=int(v.mControl), lateral=float(v.mPathLateral), edge=float(v.mTrackEdge),
            cls=v.mVehicleClass.decode(errors="ignore"), me=is_player))
        cars.append(dict(
            name=v.mDriverName.decode(errors="ignore"),
            cls=v.mVehicleClass.decode(errors="ignore"),
            place=v.mPlace, dist=v.mLapDist, laps=v.mTotalLaps,
            pit=bool(v.mInPits), me=is_player,
            gap=float(v.mTimeBehindLeader), laps_behind=int(v.mLapsBehindLeader),
            last_lap=float(v.mLastLapTime), best_lap=float(v.mBestLapTime)))
    vel = t.mLocalVel
    energy = float(t.mVirtualEnergy)
    player_dist = float(me_info.mLapDist) if me_info is not None else 0.0
    on_track = bool(me_info is not None and not me_info.mInPits and not me_info.mInGarageStall)
    if me_info is not None and me_info.mTrackEdge > 0:
        on_track = on_track and abs(me_info.mPathLateral) <= abs(me_info.mTrackEdge) + 1.0
    return dict(
        track=si.mTrackName.decode(errors="ignore"), track_len=float(si.mLapDist),
        car=t.mVehicleName.decode(errors="ignore") or (me_info.mVehicleName.decode(errors="ignore") if me_info else "Unknown car"),
        ref_lap=me_est if me_est and me_est > 20 else 100.0, cars=cars, track_points=track_points,
        sample_time=float(si.mCurrentET), player_dist=player_dist,
        player_pos=(float(me_info.mPos.x), float(me_info.mPos.z)) if me_info is not None else None,
        speed=math.sqrt(vel.x ** 2 + vel.y ** 2 + vel.z ** 2) * 3.6,
        gear=t.mGear, rpm=float(t.mEngineRPM), rpm_max=float(t.mEngineMaxRPM),
        settings=dict(tc=int(t.mTC), tc_max=int(t.mTCMax), tc_cut=int(t.mTCCut),
                      tc_cut_max=int(t.mTCCutMax), abs=int(t.mABS), abs_max=int(t.mABSMax),
                      brake_bias_rear=float(t.mRearBrakeBias), motor_map=int(t.mMotorMap),
                      motor_map_max=int(t.mMotorMapMax)),
        throttle=t.mUnfilteredThrottle, brake=t.mUnfilteredBrake,
        steer=t.mUnfilteredSteering, abs_active=bool(t.mABSActive),
        # LMU local axes: +x left, +z rearwards -> lat_g > 0 = turning right, long_g > 0 = accelerating
        lat_g=-t.mLocalAccel.x / 9.81, long_g=-t.mLocalAccel.z / 9.81,
        oil_temp=float(t.mEngineOilTemp), water_temp=float(t.mEngineWaterTemp),
        session=int(si.mSession), game_phase=int(si.mGamePhase),
        start_light=int(si.mStartLight), num_red=int(si.mNumRedLights),
        max_laps=int(si.mMaxLaps), session_time_left=float(si.mSessionTimeRemaining),
        weather=dict(air=float(si.mAmbientTemp), track=float(si.mTrackTemp),
                     rain=float(si.mRaining), wet=float(si.mAvgPathWetness)),
        lap=t.mLapNumber, lap_valid=not bool(t.mLapInvalidated),
        elapsed_time=float(t.mElapsedTime), lap_start_time=float(t.mLapStartET),
        delta_best=float(t.mDeltaBest),
        last_lap_time=float(me_info.mLastLapTime) if me_info is not None else 0.0,
        on_track=on_track, in_pits=any(c["pit"] and c["me"] for c in cars),
        fuel=t.mFuel, fuel_cap=t.mFuelCapacity,
        energy=energy if energy > 0 else None,
        tyres=[dict(temp=sum(w.mTemperature) / 3 - 273.15, press=w.mPressure,
                    wear=(1 - w.mWear) * 100, brake=w.mBrakeTemp)
               for w in t.mWheels])


class LiveSource:
    def __init__(self):
        from lmu_reader import lmu_data, lmu_mmap
        self.d, self.m, self.rd = lmu_data, lmu_mmap, None

    def read(self):
        try:
            if self.rd is None:
                self.rd = self.m.MMapControl(
                    self.d.LMUConstants.LMU_SHARED_MEMORY_FILE, self.d.LMUObjectOut)
                self.rd.create()
            self.rd.update()
            return build_snapshot(self.rd.data)
        except Exception:
            self.rd = None  # game closed or mapping not ready: retry next tick
            return None


class DemoSource:
    """Synthetic but spatially coherent telemetry for arranging and testing overlays."""
    def __init__(self):
        self.t = 0.0

    def read(self):
        self.t += 0.05
        t, L = self.t, 5400.0
        player_progress_speed = 58.0
        my_dist = (t * player_progress_speed) % L
        lap = int((t * player_progress_speed) // L)
        lap_start = lap * L / player_progress_speed
        cars, track_points = [], []
        for i in range(12):
            dist = my_dist if i == 5 else (L * (i / 12) + t * (48 - i * 0.25)) % L
            a = dist / L * math.tau
            x, z = 850 * math.cos(a), 530 * math.sin(a)
            me = i == 5
            cls = ("Hypercar", "LMGT3")[i % 2]
            cars.append(dict(name=f"Driver {i}", cls=cls, place=i + 1,
                             dist=dist, laps=lap, pit=False, me=me,
                             gap=float(i) * 1.7, laps_behind=0, last_lap=90.0 + i * 0.1,
                             best_lap=89.0 + i * 0.1))
            track_points.append(dict(id=i, dist=dist, x=x, z=z,
                                     speed=48 - i * 0.25, pit=False, garage=False,
                                     control=0, lateral=0.0, edge=7.0, cls=cls, me=me))
        phase = (my_dist / L * math.tau) % math.tau
        # Several braking/lifting zones make the demo trace visibly change around the lap.
        corner_phase = (phase * 3.0) % math.tau
        braking = max(0.0, min(1.0, (math.cos(corner_phase) - 0.15) * 2.0))
        speed = 190 + 45 * (1.0 - braking) + 12 * math.sin(phase * 2.0)
        throttle = max(0.0, min(1.0, 1.0 - braking * 0.9))
        steer = 0.45 * math.sin(phase * 3.0)
        return dict(
            track="Demo Circuit", track_len=L, car="Porsche 911 GT3 R",
            ref_lap=90.0, cars=cars, track_points=track_points, sample_time=t,
            player_dist=my_dist, player_pos=(850 * math.cos(my_dist / L * math.tau), 530 * math.sin(my_dist / L * math.tau)),
            speed=speed, gear=4 + int(throttle * 2), rpm=8500 * (0.72 + 0.2 * throttle), rpm_max=9000,
            throttle=throttle, brake=braking, steer=steer, abs_active=braking > 0.75,
            lat_g=steer * 5.0, long_g=-braking * 2.5 + throttle * 0.6,
            oil_temp=104.0, water_temp=82.0, session=10, num_red=5,
            game_phase=4 if t < 5.5 else 5, start_light=min(5, int(t) + 1) if t < 5.5 else 0,
            max_laps=2147483647, session_time_left=1800.0 - t,
            weather=dict(air=22.0, track=31.0, rain=0.0, wet=0.1 + 0.05 * math.sin(t)),
            lap=lap, lap_valid=True, elapsed_time=t, lap_start_time=lap_start,
            delta_best=0.58 * math.sin(t * 0.72),
            last_lap_time=L / player_progress_speed, on_track=True, in_pits=False,
            fuel=90 - (t % 40), fuel_cap=105.0, energy=1 - (t % 40) / 45,
            tyres=[dict(temp=85 + 5 * math.sin(t), press=138 + i,
                        wear=97 - i, brake=420 + 30 * i) for i in range(4)])


class Tracker:
    """Average consumption of a value (fuel L or energy fraction) per clean lap."""
    def __init__(self, key):
        self.key, self.lap, self.start, self.pit = key, None, None, False
        self.hist = deque(maxlen=5)

    def update(self, s):
        v = s.get(self.key)
        if v is None:
            return None
        self.pit = self.pit or s["in_pits"]
        if self.lap is None or s["lap"] < self.lap:   # first tick or new session
            self.lap, self.start, self.pit = s["lap"], v, False
        elif s["lap"] != self.lap:                    # crossed the line
            if self.start is not None and not self.pit and self.start > v:
                self.hist.append(self.start - v)
            self.lap, self.start, self.pit = s["lap"], v, False
        return sum(self.hist) / len(self.hist) if self.hist else None


# -------------------------------------------------------------- widgets ----
def fmt_gap(sec):
    return f"{sec:+.1f}"


class RelativeWidget(Overlay):
    name, W, H = "relative", 340, 7 * 26 + 12
    DEFAULT_X, DEFAULT_Y = 50, 55

    def draw(self, p, s):
        L, ref = s["track_len"] or 1.0, s["ref_lap"]
        me = next((c for c in s["cars"] if c["me"]), None)
        if not me:
            return
        rows = []
        for c in s["cars"]:
            if c["me"]:
                continue
            d = (c["dist"] - me["dist"]) % L
            d = d - L if d > L / 2 else d
            rows.append((d / L * ref, c))
        ahead = sorted((r for r in rows if r[0] > 0), key=lambda r: r[0])[:3][::-1]
        behind = sorted((r for r in rows if r[0] <= 0), key=lambda r: -r[0])[:3]
        classes = sorted({c["cls"] for c in s["cars"]})
        lines = [(g, c) for g, c in ahead] + [(0.0, me)] + [(g, c) for g, c in behind]
        for i, (g, c) in enumerate(lines):
            y = 6 + i * 26
            is_me = c["me"]
            if is_me:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(250, 204, 21, 40))
                p.drawRoundedRect(QRectF(4, y, self.W - 8, 24), 4, 4)
            col = CLASS_COLORS[classes.index(c["cls"]) % len(CLASS_COLORS)]
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(col))
            p.drawRect(QRectF(8, y + 3, 4, 18))
            self.txt(p, 18, y, f"P{c['place']}", 13, GREY, w=36)
            self.txt(p, 56, y, c["name"][:20], 14, YELLOW if is_me else WHITE, bold=is_me, w=180)
            if c["pit"]:
                self.txt(p, 240, y, "PIT", 12, "#f97316", True, 34)
            if not is_me:
                self.txt(p, 270, y, fmt_gap(g), 14, "#4ade80" if g < 0 else "#f87171",
                         w=62, align=Qt.AlignRight)


class FuelWidget(Overlay):
    name, W, H = "fuel", 250, 130
    DEFAULT_X, DEFAULT_Y = 410, 55

    def __init__(self, cfg):
        super().__init__(cfg)
        self.fuel_avg = self.energy_avg = None

    def draw(self, p, s):
        fuel, cap = s["fuel"], s["fuel_cap"] or 1.0
        self.txt(p, 12, 6, "FUEL", 12, GREY, True, 60)
        self.txt(p, 90, 4, f"{fuel:5.1f} L", 17, WHITE, True, 148, Qt.AlignRight)
        self.bar(p, 12, 30, self.W - 24, 8, fuel / cap, "#facc15")
        if self.fuel_avg:
            self.txt(p, 12, 42, f"{self.fuel_avg:.2f} L/lap", 13, WHITE, w=130)
            self.txt(p, 130, 42, f"{fuel / self.fuel_avg:.1f} laps", 13, "#4ade80", True,
                     108, Qt.AlignRight)
        else:
            self.txt(p, 12, 42, "avg: complete a clean lap", 12, GREY, w=220)
        if s["energy"] is not None:
            e = s["energy"]
            self.txt(p, 12, 68, "ENERGY", 12, GREY, True, 70)
            self.txt(p, 90, 66, f"{e * 100:5.1f} %", 17, WHITE, True, 148, Qt.AlignRight)
            self.bar(p, 12, 92, self.W - 24, 8, e, "#38bdf8")
            if self.energy_avg:
                self.txt(p, 12, 102, f"{self.energy_avg * 100:.1f} %/lap", 12, WHITE, w=130)
                self.txt(p, 130, 102, f"{e / self.energy_avg:.1f} laps", 12, "#38bdf8", True,
                         108, Qt.AlignRight)


class TyresWidget(Overlay):
    name, W, H = "tyres", 250, 150
    DEFAULT_X, DEFAULT_Y = 410, 215

    def draw(self, p, s):
        for i, (lab, t) in enumerate(zip(("FL", "FR", "RL", "RR"), s["tyres"])):
            x, y = 8 + (i % 2) * 120, 6 + (i // 2) * 72
            temp = t["temp"]
            col = "#60a5fa" if temp < 70 else "#4ade80" if temp < 110 else "#f97316"
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 18))
            p.drawRoundedRect(QRectF(x, y, 114, 66), 6, 6)
            self.txt(p, x + 6, y + 2, lab, 12, GREY, True, 30)
            self.txt(p, x + 34, y, f"{temp:.0f}\u00b0", 20, col, True, 76, Qt.AlignRight)
            self.txt(p, x + 6, y + 28, f"{t['press']:.0f} kPa", 12, WHITE, w=100)
            self.txt(p, x + 6, y + 44, f"wear {t['wear']:.0f}%  b{t['brake']:.0f}\u00b0", 11, GREY, w=106)


class InputsWidget(Overlay):
    name, W, H = "inputs", 360, 145
    DEFAULT_X, DEFAULT_Y = 50, 275

    def __init__(self, cfg):
        super().__init__(cfg)
        self.history = deque(maxlen=100)

    def draw(self, p, s):
        self.bar(p, 14, 10, 18, 90, s["brake"], "#ef4444", vertical=True)
        self.bar(p, 38, 10, 18, 90, s["throttle"], "#22c55e", vertical=True)
        g = {-1: "R", 0: "N"}.get(s["gear"], str(s["gear"]))
        self.txt(p, 68, 2, g, 48, WHITE, True, 68, Qt.AlignCenter)
        self.txt(p, 145, 6, f"{s['speed']:.0f}", 30, WHITE, True, 90, Qt.AlignRight)
        self.txt(p, 240, 17, "km/h", 12, GREY, w=50)
        rpm, rpm_max = float(s.get("rpm", 0)), float(s.get("rpm_max", 0))
        self.bar(p, 145, 48, 138, 7, rpm / rpm_max if rpm_max > 0 else 0, YELLOW)
        self.txt(p, 145, 56, f"{rpm:.0f} RPM", 10, GREY, w=138)
        if rpm_max > 0 and rpm / rpm_max >= 0.93:
            self.txt(p, 238, 54, "SHIFT", 11, YELLOW, True, 45, Qt.AlignRight)
        self.txt(p, 14, 104, "ABS", 9, YELLOW if s.get("abs_active") else GREY, True, 36)
        if s.get("abs_active"):
            self.txt(p, 14, 114, "ACTIVE", 9, YELLOW, True, 45)
        steer = min(1.0, max(-1.0, s["steer"]))
        self.txt(p, 68, 102, "STEER", 9, GREY, True, 50)
        cx = 128
        p.setPen(QPen(QColor("#55555f"), 3))
        p.drawLine(cx - 46, 112, cx + 46, 112)
        p.setPen(QPen(QColor(YELLOW), 5))
        p.drawPoint(QPointF(cx + steer * 46, 112))

        # Apex-style scrolling input trace: throttle, brake and steering over recent seconds.
        self.history.append((float(s["throttle"]), float(s["brake"]), float(s["steer"])))
        x0, y0, w, h = 170, 82, 174, 48
        p.setPen(QPen(QColor(255, 255, 255, 35), 1))
        p.drawRoundedRect(QRectF(x0, y0, w, h), 4, 4)
        for idx, color in ((0, "#22c55e"), (1, "#ef4444"), (2, "#e5e7eb")):
            path = QPainterPath()
            for i, sample in enumerate(self.history):
                xx = x0 + 4 + (w - 8) * i / max(1, len(self.history) - 1)
                value = sample[idx]
                if idx == 2:
                    value = (value + 1.0) * 0.5
                yy = y0 + 4 + (h - 8) * (1.0 - max(0.0, min(1.0, value)))
                if i == 0:
                    path.moveTo(xx, yy)
                else:
                    path.lineTo(xx, yy)
            p.setPen(QPen(QColor(color), 1.5))
            p.drawPath(path)
        self.txt(p, 170, 130, "THR   BRK   STR", 8, GREY, w=174)


class CornerCoachWidget(Overlay):
    name, W, H = "corner_coach", 310, 168
    DEFAULT_X, DEFAULT_Y = 690, 315

    def draw(self, p, s):
        coach = s.get("coach") or {}
        self.txt(p, 12, 5, "CORNER COACH", 11, GREY, True, 150)
        lap_delta = coach.get("lap_delta")
        header = (f"LAP Δ {lap_delta:+.2f}s" if lap_delta is not None
                  else ("LEARNED REF" if coach.get("available") else "LEARNING"))
        header_color = "#f87171" if lap_delta is not None and lap_delta > 0.05 else "#4ade80"
        self.txt(p, 190, 5, header, 10, header_color, True, 108, Qt.AlignRight)
        if not coach.get("available"):
            self.txt(p, 12, 40, "REFERENCE NOT READY", 15, WHITE, True, 285)
            self.txt(p, 12, 70, coach.get("message", "Complete a clean lap"), 11, GREY, w=285)
            count = coach.get("recorded_laps", 0)
            self.txt(p, 12, 110, f"CLEAN LAPS RECORDED: {count}", 10, YELLOW, True, 280)
            return
        if "corner" not in coach:
            self.txt(p, 12, 42, coach.get("message", "No corner nearby"), 13, WHITE, True, 280)
            self.txt(p, 12, 73, "Reference profile is active", 10, GREY, w=280)
            return
        status = coach.get("status", "APPROACH")
        status_color = "#facc15" if status in ("BRAKE NOW", "TURN IN NOW", "SLOW DOWN", "BRAKING") else "#4ade80"
        self.txt(p, 12, 27, f"TURN {int(coach['corner']):02d}", 22, WHITE, True, 130)
        self.txt(p, 174, 31, status, 13, status_color, True, 122, Qt.AlignRight)
        if coach.get("active"):
            self.txt(p, 12, 58, "IN CORNER", 10, GREY, True, 120)
        else:
            cue = "BRAKE IN" if coach.get("entry_type") == "BRAKE" else "TURN IN"
            self.txt(p, 12, 58, cue, 10, GREY, True, 120)
            self.txt(p, 88, 49, f"{coach.get('distance_to_brake', 0):.0f} m", 23, status_color, True, 130)
        self.txt(p, 12, 86, "CURRENT", 9, GREY, True, 90)
        self.txt(p, 12, 99, f"{coach.get('current_speed', 0):.0f}", 23, WHITE, True, 88)
        self.txt(p, 93, 105, "km/h", 9, GREY, w=40)
        self.txt(p, 158, 86, "TARGET HERE", 9, GREY, True, 115)
        self.txt(p, 158, 99, f"{coach.get('target_speed', 0):.0f}", 23, "#4ade80", True, 88)
        self.txt(p, 238, 105, "km/h", 9, GREY, w=40)
        delta = float(coach.get("speed_delta", 0))
        dcol = "#f87171" if delta > 3 else "#4ade80" if delta < -3 else GREY
        self.txt(p, 12, 137, f"SPEED DELTA {delta:+.0f} km/h", 10, dcol, True, 150)
        self.txt(p, 174, 137, f"APEX {coach.get('apex_speed', 0):.0f} km/h", 10, WHITE, True, 122, Qt.AlignRight)


class TrackMapWidget(Overlay):
    name, W, H = "track_map", 300, 250
    DEFAULT_X, DEFAULT_Y = 690, 55

    @staticmethod
    def _map_xy(x, z, bounds, rect):
        min_x, min_z, max_x, max_z = bounds
        span_x, span_z = max(1.0, max_x - min_x), max(1.0, max_z - min_z)
        scale = min(rect.width() / span_x, rect.height() / span_z)
        draw_w, draw_h = span_x * scale, span_z * scale
        ox = rect.x() + (rect.width() - draw_w) / 2
        oy = rect.y() + (rect.height() - draw_h) / 2
        return QPointF(ox + (x - min_x) * scale, oy + draw_h - (z - min_z) * scale)

    def draw(self, p, s):
        self.txt(p, 12, 5, "TRACK MAP", 11, GREY, True, 120)
        track_map = s.get("track_map")
        if not track_map:
            progress = int(float(s.get("track_map_progress", 0)) * 100)
            self.txt(p, 12, 100, f"LEARNING CIRCUIT  {progress}%", 13, YELLOW, True, 276, Qt.AlignCenter)
            self.txt(p, 12, 124, "Map is built from live car positions", 9, GREY, w=276, align=Qt.AlignCenter)
            return
        pts = track_map.get("points", [])
        bounds = track_map.get("bounds")
        if len(pts) < 10 or not bounds:
            self.txt(p, 12, 100, "TRACK MAP UNAVAILABLE", 12, GREY, True, 276, Qt.AlignCenter)
            return
        rect = QRectF(18, 30, self.W - 36, self.H - 48)
        path = QPainterPath()
        for i, (x, z) in enumerate(pts):
            point = self._map_xy(float(x), float(z), bounds, rect)
            if i == 0:
                path.moveTo(point)
            else:
                path.lineTo(point)
        path.closeSubpath()
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(0, 0, 0, 180), 10, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(path)
        p.setPen(QPen(QColor("#9ca3af"), 5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(path)
        for car in s.get("track_points", []):
            if car.get("pit") or car.get("garage"):
                continue
            point = self._map_xy(float(car.get("x", 0)), float(car.get("z", 0)), bounds, rect)
            if car.get("me"):
                p.setPen(QPen(QColor("#111827"), 1))
                p.setBrush(QColor(YELLOW))
                p.drawEllipse(point, 5.5, 5.5)
            else:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#e5e7eb"))
                p.drawEllipse(point, 2.5, 2.5)
        profile = s.get("corner_profile") or {}
        for corner in profile.get("corners", []):
            if not pts:
                continue
            idx = int((float(corner.get("brake_dist", 0)) / max(1.0, float(track_map.get("track_len", s.get("track_len", 1))))) * len(pts)) % len(pts)
            x, z = pts[idx]
            point = self._map_xy(float(x), float(z), bounds, rect)
            p.setPen(QPen(QColor("#111827"), 1))
            p.setBrush(QColor(YELLOW))
            p.drawEllipse(point, 7, 7)
            self.txt(p, point.x() - 7, point.y() - 8, str(int(corner.get("number", 0))), 8,
                     "#111827", True, 14, Qt.AlignCenter)
        self.txt(p, 12, self.H - 17, s.get("track", ""), 9, GREY, w=self.W - 24)


class StandingsWidget(Overlay):
    """Compact multiclass standings sourced directly from LMU scoring data."""
    name, W, H = "standings", 370, 218
    DEFAULT_ON = False
    DEFAULT_X, DEFAULT_Y = 50, 435

    def draw(self, p, s):
        rows = sorted(s.get("cars", []), key=lambda car: int(car.get("place", 999)))
        self.txt(p, 12, 5, "STANDINGS", 11, GREY, True, 120)
        self.txt(p, 244, 5, "POS   DRIVER                  GAP", 8, GREY, True, 112, Qt.AlignRight)
        if not rows:
            self.txt(p, 12, 70, "No scoring data", 12, GREY, w=self.W - 24, align=Qt.AlignCenter)
            return
        me_index = next((i for i, car in enumerate(rows) if car.get("me")), 0)
        if len(rows) > 8:
            start = max(0, min(len(rows) - 8, me_index - 3))
            rows = rows[start:start + 8]
        classes = sorted({str(car.get("cls", "")) for car in rows})
        for i, car in enumerate(rows):
            y = 26 + i * 23
            is_me = bool(car.get("me"))
            if is_me:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(250, 204, 21, 35))
                p.drawRoundedRect(QRectF(5, y, self.W - 10, 21), 4, 4)
            cls = str(car.get("cls", ""))
            col = CLASS_COLORS[classes.index(cls) % len(CLASS_COLORS)] if classes else GREY
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(col))
            p.drawRoundedRect(QRectF(10, y + 4, 4, 13), 2, 2)
            self.txt(p, 20, y, f"P{int(car.get('place', 0)):02d}", 11, GREY, True, 34)
            self.txt(p, 58, y, str(car.get("name", ""))[:20], 11,
                     YELLOW if is_me else WHITE, is_me, 145)
            self.txt(p, 206, y, cls[:10], 9, col, True, 58)
            laps_behind = int(car.get("laps_behind", 0) or 0)
            gap = float(car.get("gap", 0.0) or 0.0)
            gap_text = "YOU" if is_me else (f"L+{laps_behind}" if laps_behind > 0 else ("LEAD" if int(car.get("place", 0)) == 1 else f"+{gap:.1f}s"))
            self.txt(p, 270, y, gap_text, 10, "#4ade80" if is_me or int(car.get("place", 0)) == 1 else WHITE,
                     True, 86, Qt.AlignRight)


class SettingsWidget(Overlay):
    """Highlights live onboard control changes, adapted from Apex's in-car setup view."""
    name, W, H = "settings", 270, 132
    DEFAULT_ON = False
    DEFAULT_X, DEFAULT_Y = 410, 390

    def __init__(self, cfg):
        super().__init__(cfg)
        self.previous = None
        self.changed = {}
        self.frame = 0

    def draw(self, p, s):
        values = s.get("settings") or {}
        self.frame += 1
        self.txt(p, 12, 5, "IN-CAR SETTINGS", 11, GREY, True, 180)
        if not values:
            self.txt(p, 12, 55, "Settings unavailable", 11, GREY, w=240)
            return
        keys = ("tc", "tc_cut", "abs", "brake_bias_rear", "motor_map")
        labels = ("TC", "TC CUT", "ABS", "BB REAR", "MOTOR MAP")
        formatted = (
            f"{values.get('tc', 0)}/{max(1, values.get('tc_max', 1))}",
            f"{values.get('tc_cut', 0)}/{max(1, values.get('tc_cut_max', 1))}",
            f"{values.get('abs', 0)}/{max(1, values.get('abs_max', 1))}",
            f"{values.get('brake_bias_rear', 0) * 100:.1f}%",
            f"{values.get('motor_map', 0)}/{max(1, values.get('motor_map_max', 1))}",
        )
        if self.previous is not None:
            for key in keys:
                if values.get(key) != self.previous.get(key):
                    self.changed[key] = self.frame
        self.previous = dict(values)
        for i, (key, label, value) in enumerate(zip(keys, labels, formatted)):
            x = 10 + (i % 2) * 130
            y = 29 + (i // 2) * 34
            flash = self.frame - self.changed.get(key, -999) < 35
            self.txt(p, x, y, label, 9, YELLOW if flash else GREY, True, 90)
            self.txt(p, x, y + 11, value, 16, YELLOW if flash else WHITE, True, 112)
        self.txt(p, 140, 97, "Changed values flash briefly", 8, GREY, w=120, align=Qt.AlignRight)


# ------------------------------------------------------------------ app ----
# Repaint-rate caps per overlay (Hz). Anything not listed uses its class default;
# 100000 = repaint on every data tick.
RATES = {"inputs": 100000, "lap_timer_box": 100000, "delta_box": 100000, "relative": 10, "standings": 5, "track_map": 15, "fuel": 5,
         "tyres": 5, "settings": 30, "corner_coach": 30}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true", help="use fake data")
    ap.add_argument("--hz", type=int, default=0, help="data rate in Hz (default: saved value, else 60)")
    ap.add_argument("--tray", action="store_true", help="start minimised to the tray")
    args = ap.parse_args()

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    try:
        cfg = json.load(open(CFG_PATH))
    except Exception:
        cfg = {}
    hz = [max(10, min(240, args.hz or int(cfg.get("_app", {}).get("hz", 60))))]

    wins = [LapTimerBox(cfg), DeltaBox(cfg), RelativeWidget(cfg), FuelWidget(cfg), TyresWidget(cfg), InputsWidget(cfg),
            TrackMapWidget(cfg), CornerCoachWidget(cfg), StandingsWidget(cfg), SettingsWidget(cfg),
            DashWidget(cfg), ShiftLightsWidget(cfg), GForceWidget(cfg), PedalTraceWidget(cfg),
            SteeringWidget(cfg), FuelCalcWidget(cfg), StartLightsWidget(cfg), WeatherWidget(cfg)]
    # Fail visibly rather than silently omitting the Racelogic controls from the panel.
    loaded_widget_names = {w.name for w in wins}
    required_racelogic = {"lap_timer_box", "delta_box"}
    missing_racelogic = sorted(required_racelogic - loaded_widget_names)
    if missing_racelogic:
        QMessageBox.critical(
            None,
            "LMU Hybrid – Racelogic yüklenemedi",
            "Racelogic cihazları uygulamaya eklenmemiş: " + ", ".join(missing_racelogic)
            + "\nProjeyi güncel tam ZIP içinden yeniden derleyin."
        )
        return
    for w in wins:
        w.REFRESH_HZ = RATES.get(w.name, w.REFRESH_HZ)
        w._last = 0.0
    fuel_win = next(w for w in wins if w.name == "fuel")
    map_recorder = TrackMapRecorder(os.path.join(DATA_DIR, "maps"))
    coach_engine = CornerCoach(os.path.join(DATA_DIR, "corners"))
    try:
        src = DemoSource() if args.demo else LiveSource()
    except ImportError:
        QMessageBox.critical(None, 'LMU Hybrid',
                             "'lmu_reader' klasoru bulunamadi.\nlmu_hybrid.py ile ayni klasorde olmali; "
                             "exe'yi de bu klasorden uretmelisin (build.bat).")
        return
    fuel_t, energy_t = Tracker("fuel"), Tracker("energy")
    edit = [False]

    def save():
        data = {w.name: w.state() for w in wins}
        data["_app"] = {"hz": hz[0]}
        try:
            json.dump(data, open(CFG_PATH, "w"), indent=1)
        except OSError:
            pass

    stats = dict(n=0, t0=time.perf_counter(), busy=0.0)

    def tick():
        t0 = time.perf_counter()
        snap = src.read()
        if snap:
            fuel_win.fuel_avg = fuel_t.update(snap)
            fuel_win.energy_avg = energy_t.update(snap)
            snap["fuel_avg"], snap["energy_avg"] = fuel_win.fuel_avg, fuel_win.energy_avg
            snap["fuel_last"] = fuel_t.hist[-1] if fuel_t.hist else None
            map_recorder.update(snap)
            snap["track_map"] = map_recorder.map
            snap["track_map_progress"] = map_recorder.progress()
            snap["coach"] = coach_engine.update(snap)
            snap["corner_profile"] = coach_engine.profile
        for w in wins:
            w.snap = snap
            want = w.enabled and (snap is not None or w.edit or args.demo)
            if want and snap is not None and not w.edit:
                want = w.auto_visible(snap)
            if want != w.isVisible():
                w.setVisible(want)
            if want and t0 - w._last >= 0.8 / min(w.REFRESH_HZ, hz[0]):
                w.update()
                w._last = t0
        stats["n"] += 1
        stats["busy"] += time.perf_counter() - t0
        if t0 - stats["t0"] >= 1.0:
            rate = stats["n"] / (t0 - stats["t0"])
            ms = stats["busy"] / stats["n"] * 1000
            panel.set_stats(f"okunan: {rate:.0f} Hz \u00b7 {ms:.1f} ms/tick")
            if args.demo:
                panel.set_status("DEMO", "#38bdf8")
            elif snap is None:
                panel.set_status("LMU bekleniyor", "#facc15")
            else:
                panel.set_status("LMU bağlı", "#22c55e")
            stats.update(n=0, t0=t0, busy=0.0)

    timer = QTimer()
    timer.setTimerType(Qt.PreciseTimer)
    timer.timeout.connect(tick)
    timer.start(max(1, round(1000 / hz[0])))

    def set_edit(on):
        edit[0] = on
        for w in wins:
            w.set_edit(on)
        if not on:
            save()
        panel.set_edit(on)
        edit_act.blockSignals(True)
        edit_act.setChecked(on)
        edit_act.blockSignals(False)

    def toggle(w, on):
        w.enabled = on
        save()

    def set_background(w, v):
        w.background_opacity = v
        w.update()
        save()

    def set_hz(v):
        hz[0] = int(v)
        timer.setInterval(max(1, round(1000 / hz[0])))
        save()

    def all_toggle(on):
        for w in wins:
            w.enabled = on
        save()
        panel.sync(wins, edit[0])

    def reset_positions():
        for w in wins:
            w.scale = 1.0
            w.resize(w.W, w.H)
            w.move(getattr(w, "DEFAULT_X", 60), getattr(w, "DEFAULT_Y", 60))
        save()

    def quit_app():
        save()
        app.quit()

    panel = ControlPanel(wins, hz[0], toggle, set_background, set_edit, set_hz, all_toggle,
                         reset_positions, quit_app)

    def show_panel():
        panel.show()
        panel.raise_()
        panel.activateWindow()

    pm = QPixmap(32, 32)
    pm.fill(QColor(YELLOW))
    tray = QSystemTrayIcon(QIcon(pm))
    menu = QMenu()
    menu.addAction("Kontrol panelini aç", show_panel)
    edit_act = QAction("Düzenleme modu", checkable=True)
    edit_act.toggled.connect(set_edit)
    menu.addAction(edit_act)
    menu.addSeparator()
    menu.addAction("Çıkış", quit_app)
    tray.setContextMenu(menu)
    tray.setToolTip("LMU Hybrid Overlay")
    tray.activated.connect(lambda r: show_panel() if r in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) else None)
    tray.show()
    if not args.tray:
        show_panel()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
