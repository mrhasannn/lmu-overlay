"""Extra overlays for LMU Hybrid.

Original implementations: the layouts follow the ideas of the NeoPedal / Apex
overlays (dash, shift lights, G-force circle, pedal trace, fuel calculator,
start lights, weather) but no code from those projects is used.
"""
import math
import time
from collections import deque

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainterPath, QPen

from overlay_base import GREY, WHITE, YELLOW, Overlay

GREEN, RED, BLUE, ORANGE, PURPLE = "#22c55e", "#ef4444", "#38bdf8", "#f97316", "#a855f7"
FOLLOW_DATA = 100000          # REFRESH_HZ value meaning "repaint on every data tick"


def card(p, x, y, w, h, fill=None, r=6):
    p.setPen(Qt.NoPen)
    p.setBrush(fill or QColor(255, 255, 255, 16))
    p.drawRoundedRect(QRectF(x, y, w, h), r, r)


def gear_text(g):
    return {-1: "R", 0: "N"}.get(int(g), str(int(g)))


def temp_color(t):
    return BLUE if t < 70 else GREEN if t < 110 else ORANGE


def shift_leds(p, x, y, w, frac, n=12, lo=0.80, hi=0.985):
    """Row of shift LEDs: fills from `lo` to `hi` of max rpm, blinks at the limiter."""
    lit = 0 if frac <= lo else min(n, int((frac - lo) / (hi - lo) * n) + 1)
    blink = frac >= hi
    flash = blink and int(time.monotonic() * 10) % 2 == 0
    step = w / n
    for i in range(n):
        col = GREEN if i < n * 0.4 else RED if i < n * 0.75 else PURPLE
        on = flash if blink else i < lit
        c = QColor(col) if on else QColor(255, 255, 255, 26)
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(QRectF(x + i * step + 2, y, step - 4, 12), 4, 4)


class DashWidget(Overlay):
    name, W, H = "dash", 400, 226
    DEFAULT_ON, DEFAULT_X, DEFAULT_Y = False, 480, 40
    REFRESH_HZ = FOLLOW_DATA

    def meter(self, p, y, label, frac, text, color):
        self.txt(p, 10, y - 3, label, 10, GREY, True, 52)
        self.bar(p, 62, y, self.W - 62 - 138, 10, frac, QColor(color).name())
        self.txt(p, self.W - 134, y - 3, text, 11, WHITE, True, 124, Qt.AlignRight)

    def draw(self, p, s):
        W = self.W
        rpm, rmax = float(s.get("rpm", 0)), float(s.get("rpm_max", 0))
        shift_leds(p, 10, 8, W - 20, rpm / rmax if rmax > 0 else 0.0)
        pos = ((10, 32), (W - 82, 32), (10, 98), (W - 82, 98))
        for (x, y), t, lab in zip(pos, s["tyres"], ("FL", "FR", "RL", "RR")):
            col = temp_color(t["temp"])
            c = QColor(col)
            c.setAlpha(55)
            card(p, x, y, 72, 60, c)
            self.txt(p, x, y + 2, f"{t['temp']:.0f}\u00b0", 22, col, True, 72, Qt.AlignCenter)
            self.txt(p, x, y + 30, f"{t['wear']:.0f}% \u00b7 {lab}", 11, WHITE, w=72, align=Qt.AlignCenter)
            self.txt(p, x, y + 43, f"{t['press']:.0f} kPa", 10, GREY, w=72, align=Qt.AlignCenter)
        self.txt(p, W / 2 - 60, 20, gear_text(s["gear"]), 92, WHITE, True, 120, Qt.AlignCenter)
        self.txt(p, W / 2 - 80, 112, f"{s['speed']:.0f}", 46, WHITE, True, 160, Qt.AlignCenter)
        self.txt(p, W / 2 + 54, 134, "KM/H", 10, GREY, True, 40)
        st = s.get("settings") or {}
        bb = st.get("brake_bias_rear", 0) * 100
        self.txt(p, 0, 158, f"BB {bb:.1f}%   \u00b7   OIL {s.get('oil_temp', 0):.0f}\u00b0   \u00b7   "
                            f"H2O {s.get('water_temp', 0):.0f}\u00b0", 11, GREY, w=W, align=Qt.AlignCenter)
        self.bar(p, 10, 180, W - 20, 6, rpm / rmax if rmax > 0 else 0, YELLOW)
        fuel, cap, avg = s["fuel"], s["fuel_cap"] or 1.0, s.get("fuel_avg")
        self.meter(p, 192, "FUEL", fuel / cap, f"{fuel:.1f} L" + (f"  \u00b7  {fuel / avg:.1f} lap" if avg else ""), YELLOW)
        if s.get("energy") is not None:
            e, eavg = s["energy"], s.get("energy_avg")
            self.meter(p, 208, "ENERGY", e, f"{e * 100:.0f}%" + (f"  \u00b7  {e / eavg:.1f} lap" if eavg else ""), BLUE)


class ShiftLightsWidget(Overlay):
    name, W, H = "shift_lights", 420, 34
    DEFAULT_ON, DEFAULT_X, DEFAULT_Y = False, 480, 4
    REFRESH_HZ = FOLLOW_DATA

    def draw(self, p, s):
        rmax = float(s.get("rpm_max", 0))
        shift_leds(p, 10, 11, self.W - 20, float(s.get("rpm", 0)) / rmax if rmax > 0 else 0.0)


class GForceWidget(Overlay):
    """Lateral/longitudinal G circle. Braking moves the dot up, acceleration down."""
    name, W, H = "gforce", 210, 262
    DEFAULT_ON, DEFAULT_X, DEFAULT_Y = False, 900, 40
    REFRESH_HZ = FOLLOW_DATA

    def __init__(self, cfg):
        super().__init__(cfg)
        self.trail, self.max_lat, self.max_long, self.lap = deque(maxlen=30), 0.0, 0.0, None

    def draw(self, p, s):
        lat, lon = float(s.get("lat_g", 0.0)), float(s.get("long_g", 0.0))
        if s["lap"] != self.lap:                       # maxima are per lap
            self.lap, self.max_lat, self.max_long = s["lap"], 0.0, 0.0
        self.max_lat, self.max_long = max(self.max_lat, abs(lat)), max(self.max_long, abs(lon))
        cx, cy, R, full = self.W / 2, 108, 86, 3.0
        p.setBrush(Qt.NoBrush)
        for g in (1, 2, 3):
            p.setPen(QPen(QColor(255, 255, 255, 40 if g < 3 else 80), 1))
            p.drawEllipse(QPointF(cx, cy), R * g / full, R * g / full)
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        p.drawLine(QPointF(cx - R, cy), QPointF(cx + R, cy))
        p.drawLine(QPointF(cx, cy - R), QPointF(cx, cy + R))
        def pt(a, b):
            x, y = a / full * R, b / full * R
            m = math.hypot(x, y)
            k = R / m if m > R else 1.0
            return QPointF(cx + x * k, cy + y * k)
        self.trail.append((lat, lon))
        p.setPen(Qt.NoPen)
        n = len(self.trail)
        for i, (a, b) in enumerate(self.trail):
            p.setBrush(QColor(250, 204, 21, int(10 + 110 * i / max(1, n))))
            p.drawEllipse(pt(a, b), 2.5, 2.5)
        p.setBrush(QColor(YELLOW))
        p.drawEllipse(pt(lat, lon), 6, 6)
        for i, (lab, v, mx) in enumerate((("LAT", lat, self.max_lat), ("LONG", lon, self.max_long))):
            x = 14 + i * 98
            self.txt(p, x, 204, lab + " G", 10, GREY, True, 80)
            self.txt(p, x, 218, f"{abs(v):.2f}", 22, WHITE, True, 84)
            self.txt(p, x, 242, f"max {mx:.2f}", 10, ORANGE, w=84)


class PedalTraceWidget(Overlay):
    """Throttle (green) and brake (red) over the last few seconds, plus a thin steering line."""
    name, W, H = "pedal_trace", 400, 120
    DEFAULT_ON, DEFAULT_X, DEFAULT_Y = False, 480, 300
    REFRESH_HZ = FOLLOW_DATA
    WINDOW = 10.0

    def __init__(self, cfg):
        super().__init__(cfg)
        self.hist = deque()

    def draw(self, p, s):
        now = time.monotonic()
        self.hist.append((now, float(s["throttle"]), float(s["brake"]), float(s["steer"])))
        while self.hist and now - self.hist[0][0] > self.WINDOW:
            self.hist.popleft()
        x0, y0, w, h = 10, 10, self.W - 20, self.H - 34
        card(p, x0, y0, w, h, QColor(255, 255, 255, 12), 4)
        for idx, color in ((1, GREEN), (2, RED)):
            line, area = QPainterPath(), QPainterPath()
            area.moveTo(x0, y0 + h)
            for i, smp in enumerate(self.hist):
                x = x0 + w * (1 - (now - smp[0]) / self.WINDOW)
                y = y0 + h - h * max(0.0, min(1.0, smp[idx]))
                if i == 0:
                    line.moveTo(x, y)
                else:
                    line.lineTo(x, y)
                area.lineTo(x, y)
            if not self.hist:
                continue
            area.lineTo(x0 + w, y0 + h)
            fill = QColor(color)
            fill.setAlpha(70)
            p.setPen(Qt.NoPen)
            p.setBrush(fill)
            p.drawPath(area)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(color), 1.6))
            p.drawPath(line)
        steer = QPainterPath()
        for i, smp in enumerate(self.hist):
            x = x0 + w * (1 - (now - smp[0]) / self.WINDOW)
            y = y0 + h * (1 - (max(-1.0, min(1.0, smp[3])) + 1) / 2)
            steer.moveTo(x, y) if i == 0 else steer.lineTo(x, y)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 110), 1))
        p.drawPath(steer)
        self.txt(p, 10, self.H - 22, f"THR {s['throttle'] * 100:3.0f}%", 11, GREEN, True, 90)
        self.txt(p, 110, self.H - 22, f"BRK {s['brake'] * 100:3.0f}%", 11, RED, True, 90)
        self.txt(p, self.W - 110, self.H - 22, "STEER (thin)", 10, GREY, w=100, align=Qt.AlignRight)


class SteeringWidget(Overlay):
    name, W, H = "steering", 250, 84
    DEFAULT_ON, DEFAULT_X, DEFAULT_Y = False, 900, 320
    REFRESH_HZ = FOLLOW_DATA

    def draw(self, p, s):
        steer = max(-1.0, min(1.0, float(s["steer"])))
        cx, cy, r = 44, 42, 28
        p.save()
        p.translate(cx, cy)
        p.rotate(steer * 270)          # visual only; the value is normalised -1..1
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(WHITE), 5))
        p.drawEllipse(QPointF(0, 0), r, r)
        p.setPen(QPen(QColor(WHITE), 4))
        p.drawLine(QPointF(-r, 0), QPointF(r, 0))
        p.drawLine(QPointF(0, 0), QPointF(0, r))
        p.setPen(QPen(QColor(YELLOW), 5))
        p.drawLine(QPointF(0, -r), QPointF(0, -r + 9))
        p.restore()
        self.txt(p, 90, 8, "STEERING", 10, GREY, True, 100)
        self.txt(p, 90, 22, f"{steer:+.3f}", 24, YELLOW if abs(steer) > 0.02 else WHITE, True, 150)
        self.bar(p, 90, 58, 140, 8, 0, WHITE)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(YELLOW))
        mid = 90 + 70
        p.drawRoundedRect(QRectF(min(mid, mid + steer * 70), 58, abs(steer) * 70, 8), 3, 3)


def race_laps_left(s):
    """Laps still to drive (fractional) for lap- or time-limited sessions, else None."""
    L = s.get("track_len") or 0
    me = next((c for c in s["cars"] if c["me"]), None)
    if not me or not L:
        return None
    frac = (me["dist"] % L) / L
    lt = max(20.0, s.get("ref_lap") or 100.0)
    max_laps = int(s.get("max_laps", 0))
    if 0 < max_laps < 10000:
        return max(0.0, max_laps - me["laps"] - frac)
    t_rem = float(s.get("session_time_left", 0) or 0)
    if t_rem > 0:
        first = (1 - frac) * lt                 # time to the next line crossing
        crossings = 1 if t_rem <= first else 1 + math.ceil((t_rem - first) / lt)
        return (1 - frac) + (crossings - 1)
    return None


class FuelCalcWidget(Overlay):
    name, W, H = "fuel_calc", 320, 214
    DEFAULT_ON, DEFAULT_X, DEFAULT_Y = False, 50, 560
    REFRESH_HZ = 5

    def cell(self, p, i, label, value, color=WHITE):
        x, y = 12 + (i % 3) * 102, 118 + (i // 3) * 46
        self.txt(p, x, y, label, 9, GREY, True, 96)
        self.txt(p, x, y + 12, value, 17, color, True, 96)

    def draw(self, p, s):
        fuel, cap, avg = s["fuel"], s["fuel_cap"] or 1.0, s.get("fuel_avg")
        togo = race_laps_left(s)
        me = next((c for c in s["cars"] if c["me"]), None)
        frac = ((me["dist"] % s["track_len"]) / s["track_len"]) if me and s["track_len"] else 0.0
        self.txt(p, 12, 6, "FUEL", 11, GREY, True, 60)
        if not avg:
            self.txt(p, 12, 38, "Complete a clean lap", 15, WHITE, w=296)
            self.txt(p, 12, 60, "to estimate consumption", 12, GREY, w=296)
            self.bar(p, 12, 92, self.W - 24, 8, fuel / cap, YELLOW)
            self.txt(p, 12, 104, f"{fuel:.1f} L", 17, WHITE, True, 120)
            return
        laps_fuel = fuel / avg
        need = togo * avg if togo is not None else None
        at_finish = fuel - need if need is not None else None
        short = at_finish is not None and at_finish < 0
        stops = math.ceil(-at_finish / cap) if short else 0
        if at_finish is not None:
            chip = f"{stops} STOP{'S' if stops != 1 else ''} \u00b7 ADD {-at_finish:.1f} L" if short else "FUEL OK"
            self.txt(p, 110, 6, chip, 11, RED if short else GREEN, True, 198, Qt.AlignRight)
        col = RED if short else (GREEN if togo is not None else WHITE)
        self.txt(p, 12, 24, f"{laps_fuel:.1f}", 46, col, True, 150)
        self.txt(p, 14, 76, "LAPS LEFT", 10, GREY, True, 100)
        self.txt(p, 150, 28, f"{fuel:.1f} L", 30, WHITE, True, 158, Qt.AlignRight)
        self.bar(p, 12, 98, self.W - 24, 8, fuel / cap, YELLOW)
        n = int(math.floor(laps_fuel + frac))          # lap boundaries we can still reach
        pit_by = f"L{me['laps'] + n}" if me and n > 0 else "NOW"
        last = s.get("fuel_last")
        self.cell(p, 0, "PER LAP", f"{avg:.2f} L")
        self.cell(p, 1, "LAPS TO GO", f"{togo:.1f}" if togo is not None else "\u2014")
        self.cell(p, 2, "AT FINISH", f"{at_finish:+.1f} L" if at_finish is not None else "\u2014",
                  RED if short else GREEN if at_finish is not None else WHITE)
        self.cell(p, 3, "LAST LAP", f"{last:.2f} L" if last else "\u2014")
        self.cell(p, 4, "STOPS", str(stops) if at_finish is not None else "\u2014")
        self.cell(p, 5, "PIT BY (END OF)", pit_by, ORANGE if n <= 2 else WHITE)


class StartLightsWidget(Overlay):
    """Shows itself during the start sequence and for a few seconds after green."""
    name, W, H = "start_lights", 300, 96
    DEFAULT_ON, DEFAULT_X, DEFAULT_Y = False, 560, 120
    REFRESH_HZ = 20

    def __init__(self, cfg):
        super().__init__(cfg)
        self.prev_phase, self.green_until = None, 0.0

    def auto_visible(self, s):
        phase, now = int(s.get("game_phase", 0)), time.monotonic()
        if self.prev_phase in (3, 4) and phase == 5:
            self.green_until = now + 3.0
        self.prev_phase = phase
        return (phase in (3, 4) and int(s.get("start_light", 0)) > 0) or now < self.green_until

    def draw(self, p, s):
        n = max(1, int(s.get("num_red", 0)) or 5)
        green = int(s.get("game_phase", 0)) == 5
        lit = n if green else min(int(s.get("start_light", 0)), n)
        col = GREEN if green else RED
        step = (self.W - 24) / n
        for i in range(n):
            cx = 12 + step * (i + 0.5)
            for row in (0, 1):
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(col) if i < lit else QColor(255, 255, 255, 24))
                p.drawEllipse(QPointF(cx, 26 + row * 38), 14, 14)
        self.txt(p, 0, self.H - 16, "GO" if green else "SET", 11, col if green else GREY, True, self.W, Qt.AlignCenter)


class WeatherWidget(Overlay):
    """Current conditions only: LMU's shared memory has no forecast."""
    name, W, H = "weather", 360, 86
    DEFAULT_ON, DEFAULT_X, DEFAULT_Y = False, 900, 420
    REFRESH_HZ = 2

    def draw(self, p, s):
        w = s.get("weather") or {}
        rain, wet = float(w.get("rain", 0)), float(w.get("wet", 0))
        tiles = (("AIR", f"{w.get('air', 0):.0f}\u00b0C", WHITE),
                 ("TRACK", f"{w.get('track', 0):.0f}\u00b0C", ORANGE),
                 ("RAIN", f"{rain * 100:.0f}%", BLUE if rain > 0.02 else WHITE),
                 ("WET", f"{wet * 100:.0f}%", BLUE if wet > 0.05 else WHITE))
        for i, (lab, val, col) in enumerate(tiles):
            x = 8 + i * 87
            card(p, x, 8, 81, 70)
            self.txt(p, x, 14, lab, 10, GREY, True, 81, Qt.AlignCenter)
            self.txt(p, x, 34, val, 22, col, True, 81, Qt.AlignCenter)
