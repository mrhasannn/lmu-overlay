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
from collections import deque

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon, QWidget

CFG_PATH = os.path.join(os.path.expanduser("~"), ".lmu_hybrid.json")
YELLOW, WHITE, GREY = "#facc15", "#e8e8e8", "#8a8a93"
CLASS_COLORS = ["#ef4444", "#3b82f6", "#22c55e", "#f59e0b", "#a855f7", "#06b6d4"]


# ----------------------------------------------------------------- data ----
def build_snapshot(root):
    """Turn LMU's ctypes structure into a plain dict the widgets can use."""
    if not root.generic.gameVersion or not root.telemetry.playerHasVehicle:
        return None
    tel, sc = root.telemetry, root.scoring
    t = tel.telemInfo[tel.playerVehicleIdx]
    si = sc.scoringInfo
    cars, me_est = [], 0.0
    for i in range(si.mNumVehicles):
        v = sc.vehScoringInfo[i]
        if v.mIsPlayer:
            me_est = v.mEstimatedLapTime or v.mBestLapTime
        cars.append(dict(
            name=v.mDriverName.decode(errors="ignore"),
            cls=v.mVehicleClass.decode(errors="ignore"),
            place=v.mPlace, dist=v.mLapDist, laps=v.mTotalLaps,
            pit=bool(v.mInPits), me=bool(v.mIsPlayer)))
    vel = t.mLocalVel
    energy = float(t.mVirtualEnergy)
    return dict(
        track=si.mTrackName.decode(errors="ignore"), track_len=si.mLapDist,
        ref_lap=me_est if me_est and me_est > 20 else 100.0, cars=cars,
        speed=math.sqrt(vel.x ** 2 + vel.y ** 2 + vel.z ** 2) * 3.6,
        gear=t.mGear, throttle=t.mUnfilteredThrottle, brake=t.mUnfilteredBrake,
        steer=t.mUnfilteredSteering, lap=t.mLapNumber,
        in_pits=any(c["pit"] and c["me"] for c in cars),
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
    """Synthetic data so the layout can be arranged without the game."""
    def __init__(self):
        self.t = 0.0

    def read(self):
        self.t += 0.05
        t, L = self.t, 13626.0
        cars = [dict(name=f"Driver {i}", cls=("Hypercar", "LMGT3")[i % 2],
                     place=i + 1, dist=(L * (0.5 + 0.02 * (i - 5)) + t * (60 - i)) % L,
                     laps=3, pit=False, me=(i == 5)) for i in range(12)]
        return dict(
            track="Demo Circuit", track_len=L, ref_lap=205.0, cars=cars,
            speed=200 + 90 * math.sin(t), gear=4 + int(2 * math.sin(t)),
            throttle=max(0, math.sin(t)), brake=max(0, -math.sin(t)),
            steer=0.4 * math.sin(t * 0.7), lap=int(t // 8), in_pits=False,
            fuel=90 - (t % 40), fuel_cap=105.0, energy=1 - (t % 40) / 45,
            tyres=[dict(temp=85 + 10 * i + 5 * math.sin(t), press=138 + i,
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
class Overlay(QWidget):
    name, W, H = "base", 300, 100

    def __init__(self, cfg):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        c = cfg.get(self.name, {})
        self.scale, self.enabled = c.get("scale", 1.0), c.get("on", True)
        self.snap, self.edit, self.drag = None, False, None
        self.move(c.get("x", 60), c.get("y", 60))
        self.resize(int(self.W * self.scale), int(self.H * self.scale))
        self.setWindowFlag(Qt.WindowTransparentForInput, True)  # click-through

    def state(self):
        return dict(x=self.x(), y=self.y(), scale=self.scale, on=self.enabled)

    def set_edit(self, on):
        self.edit = on
        self.setWindowFlag(Qt.WindowTransparentForInput, not on)
        if self.enabled:
            self.show()

    def mousePressEvent(self, e):
        if self.edit:
            self.drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self.edit and self.drag is not None:
            self.move(e.globalPosition().toPoint() - self.drag)

    def wheelEvent(self, e):
        if self.edit:
            self.scale = min(3.0, max(0.5, self.scale + e.angleDelta().y() / 1200))
            self.resize(int(self.W * self.scale), int(self.H * self.scale))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(14, 14, 18, 235 if self.edit else 200))
        p.setPen(QPen(QColor(YELLOW), 2) if self.edit else Qt.NoPen)
        p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 8, 8)
        p.scale(self.scale, self.scale)
        if self.snap:
            self.draw(p, self.snap)
        else:
            self.txt(p, 12, 10, "Waiting for LMU...", color=GREY, w=self.W)

    def txt(self, p, x, y, s, size=13, color=WHITE, bold=False, w=120, align=Qt.AlignLeft):
        f = QFont("Segoe UI")
        f.setPixelSize(size)
        f.setBold(bold)
        p.setFont(f)
        p.setPen(QColor(color))
        p.drawText(QRectF(x, y, w, size + 8), align | Qt.AlignVCenter, s)

    def bar(self, p, x, y, w, h, frac, color, vertical=False):
        frac = min(1.0, max(0.0, frac))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 30))
        p.drawRoundedRect(QRectF(x, y, w, h), 3, 3)
        p.setBrush(QColor(color))
        if vertical:
            p.drawRoundedRect(QRectF(x, y + h * (1 - frac), w, h * frac), 3, 3)
        else:
            p.drawRoundedRect(QRectF(x, y, w * frac, h), 3, 3)


def fmt_gap(sec):
    return f"{sec:+.1f}"


class RelativeWidget(Overlay):
    name, W, H = "relative", 340, 7 * 26 + 12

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
    name, W, H = "inputs", 300, 110

    def draw(self, p, s):
        self.bar(p, 14, 10, 18, 90, s["brake"], "#ef4444", vertical=True)
        self.bar(p, 38, 10, 18, 90, s["throttle"], "#22c55e", vertical=True)
        g = {-1: "R", 0: "N"}.get(s["gear"], str(s["gear"]))
        self.txt(p, 70, 4, g, 54, WHITE, True, 70, Qt.AlignCenter)
        self.txt(p, 150, 20, f"{s['speed']:.0f}", 30, WHITE, True, 90, Qt.AlignRight)
        self.txt(p, 242, 30, "km/h", 12, GREY, w=50)
        self.bar(p, 150, 80, 136, 10, 0, "#000000")
        steer = min(1.0, max(-1.0, s["steer"]))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(YELLOW))
        cx = 150 + 68
        p.drawRoundedRect(QRectF(min(cx, cx + steer * 68), 80, abs(steer) * 68, 10), 3, 3)


# ------------------------------------------------------------------ app ----
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true", help="use fake data")
    ap.add_argument("--hz", type=int, default=20, help="update rate (default 20)")
    args = ap.parse_args()

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    try:
        cfg = json.load(open(CFG_PATH))
    except Exception:
        cfg = {}

    wins = [RelativeWidget(cfg), FuelWidget(cfg), TyresWidget(cfg), InputsWidget(cfg)]
    fuel_win = wins[1]
    try:
        src = DemoSource() if args.demo else LiveSource()
    except ImportError:
        QMessageBox.critical(None, 'LMU Hybrid',
                             "'lmu_reader' klasoru bulunamadi.\nlmu_hybrid.py ile ayni klasorde olmali; "
                             "exe'yi de bu klasorden uretmelisin (build.bat).")
        return
    fuel_t, energy_t = Tracker("fuel"), Tracker("energy")

    def save():
        try:
            json.dump({w.name: w.state() for w in wins}, open(CFG_PATH, "w"), indent=1)
        except OSError:
            pass

    def tick():
        snap = src.read()
        if snap:
            fuel_win.fuel_avg = fuel_t.update(snap)
            fuel_win.energy_avg = energy_t.update(snap)
        for w in wins:
            w.snap = snap
            want = w.enabled and (snap is not None or w.edit or args.demo)
            if want != w.isVisible():
                w.setVisible(want)
            if want:
                w.update()

    timer = QTimer()
    timer.timeout.connect(tick)
    timer.start(max(10, 1000 // args.hz))

    pm = QPixmap(32, 32)
    pm.fill(QColor(YELLOW))
    tray = QSystemTrayIcon(QIcon(pm))
    menu = QMenu()
    edit_act = QAction("Edit mode (drag / wheel = resize)", checkable=True)

    def toggle_edit(on):
        for w in wins:
            w.set_edit(on)
        if not on:
            save()
    edit_act.toggled.connect(toggle_edit)
    menu.addAction(edit_act)
    for w in wins:
        a = QAction(f"Show {w.name}", checkable=True, checked=w.enabled)
        a.toggled.connect(lambda on, w=w: (setattr(w, "enabled", on), save()))
        menu.addAction(a)
    menu.addSeparator()
    menu.addAction("Quit", lambda: (save(), app.quit()))
    tray.setContextMenu(menu)
    tray.setToolTip("LMU Hybrid Overlay")
    tray.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
