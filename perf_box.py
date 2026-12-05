"""Photorealistic Racelogic-style instruments for LMU Hybrid.

The case, LCD surround and physical controls are high-resolution transparent PNG
assets. Only the changing telemetry is painted by Qt, so the hardware retains its
photographic texture while the lap time and delta stay live.
"""
from pathlib import Path
import sys
import time

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QPixmap

from overlay_base import YELLOW, Overlay

LCD_WHITE = QColor("#f3f5f7")


def _asset_path(filename):
    """Find assets in a source run or a PyInstaller one-folder/one-file build."""
    candidates = [
        Path(__file__).resolve().parent / "assets" / filename,
        Path(sys.executable).resolve().parent / "assets" / filename,
    ]
    bundle_root = getattr(sys, "_MEIPASS", None)
    if bundle_root:
        candidates.append(Path(bundle_root) / "assets" / filename)
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    searched = "\n".join(str(p) for p in candidates)
    raise FileNotFoundError(
        f"Racelogic image asset not found: {filename}\nSearched:\n{searched}"
    )


def _fit_font(text, width, pixel_size, family="Arial", bold=True):
    font = QFont(family)
    font.setBold(bold)
    font.setPixelSize(pixel_size)
    while pixel_size > 8 and QFontMetrics(font).horizontalAdvance(text) > width:
        pixel_size -= 1
        font.setPixelSize(pixel_size)
    return font


def _lcd_text(painter, rect, text, size, align=Qt.AlignLeft, bold=True,
              color=LCD_WHITE, family="Arial"):
    font = _fit_font(text, rect.width() - 2, size, family, bold)
    painter.setFont(font)
    painter.setPen(color)
    painter.drawText(rect, align | Qt.AlignVCenter, text)


def _valid_number(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def lap_string(seconds):
    seconds = _valid_number(seconds)
    if seconds is None or seconds < 0:
        return "--'--.---"
    minutes, remainder = divmod(seconds, 60.0)
    return f"{int(minutes)}'{remainder:06.3f}"


class DeviceBase(Overlay):
    """A physical-looking device image with live telemetry painted into its LCD."""

    W, H = 520, 225
    IMAGE = ""
    REFRESH_HZ = 100000
    DEFAULT_ON = False

    def __init__(self, cfg):
        super().__init__(cfg)
        asset = _asset_path(self.IMAGE)
        self._device = QPixmap(str(asset))
        if self._device.isNull():
            raise RuntimeError(f"Could not load Racelogic image: {asset}")

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.TextAntialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.setOpacity(self.opacity / 100.0)

        # The edit border is kept in physical widget coordinates so it remains
        # aligned with the window while the instrument image itself is scaled.
        if self.edit:
            painter.setPen(QPen(QColor(YELLOW), 2))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 8, 8)

        painter.scale(self.scale, self.scale)
        painter.drawPixmap(
            QRectF(0, 0, self.W, self.H),
            self._device,
            QRectF(0, 0, self._device.width(), self._device.height()),
        )
        if self.snap:
            self.screen(painter, self.snap)

    def screen(self, painter, snapshot):
        raise NotImplementedError


class LapTimerBox(DeviceBase):
    """Lap time and lap count on the compact blue Racelogic-style instrument."""

    name = "lap_timer_box"
    IMAGE = "racelogic_lap.png"
    DEFAULT_X, DEFAULT_Y = 60, 60

    # Coordinates are measured directly from the photographed 520 x 225 cutout.
    LCD = QRectF(105, 73, 326, 103)

    def __init__(self, cfg):
        super().__init__(cfg)
        self._lap = None
        self._hold_until = 0.0

    def screen(self, painter, snapshot):
        now = time.monotonic()
        current_lap = snapshot.get("lap")
        last_lap = _valid_number(snapshot.get("last_lap_time", 0.0)) or 0.0

        if self._lap is not None and current_lap != self._lap and last_lap > 0:
            self._hold_until = now + 5.0
        self._lap = current_lap

        if now < self._hold_until and last_lap > 0:
            elapsed = last_lap
        else:
            elapsed = max(
                0.0,
                (_valid_number(snapshot.get("elapsed_time")) or 0.0)
                - (_valid_number(snapshot.get("lap_start_time")) or 0.0),
            )

        player = next(
            (car for car in (snapshot.get("cars") or []) if car.get("me")),
            None,
        )
        if player:
            lap_count = str(max(0, int(_valid_number(player.get("laps")) or 0)))
        else:
            lap_count = str(max(0, int(current_lap or 0) - 1))

        lcd = self.LCD
        # Large timer at left, compact Lap label and counter at the right,
        # matching the proportions of the supplied reference photograph.
        _lcd_text(
            painter,
            QRectF(lcd.left() + 16, lcd.top() + 8, 242, lcd.height() - 12),
            lap_string(elapsed),
            57,
            Qt.AlignLeft,
            True,
        )
        _lcd_text(
            painter,
            QRectF(lcd.left() + 264, lcd.top() + 9, 54, 30),
            "Lap",
            19,
            Qt.AlignHCenter,
            False,
            QColor("#e6e8ec"),
        )
        _lcd_text(
            painter,
            QRectF(lcd.left() + 264, lcd.top() + 38, 54, 48),
            lap_count,
            34,
            Qt.AlignHCenter,
            False,
            QColor("#f0f2f5"),
        )


class DeltaBox(DeviceBase):
    """Best-lap delta with a fine horizontal scale and moving white marker."""

    name = "delta_box"
    IMAGE = "racelogic_delta.png"
    DEFAULT_X, DEFAULT_Y = 620, 60
    W, H = 500, 215
    RANGE = 1.0  # seconds from centre to either end of the visual scale
    LCD = QRectF(80, 70, 341, 95)

    def screen(self, painter, snapshot):
        delta = _valid_number(snapshot.get("delta_best"))
        valid = delta is not None and abs(delta) < 60.0
        value = f"{delta:+.3f}" if valid and delta >= 0 else (
            f"{delta:.3f}" if valid else "--.---"
        )

        lcd = self.LCD
        _lcd_text(
            painter,
            QRectF(lcd.left() + 12, lcd.top() + 2, lcd.width() - 24, 38),
            value,
            37,
            Qt.AlignHCenter,
            True,
        )

        # Eleven graduations like the reference unit, with longer marks at the
        # ends and centre. The block grows from the centre toward the delta side.
        x0 = lcd.left() + 31
        x1 = lcd.right() - 12
        centre = (x0 + x1) / 2.0
        step = (x1 - x0) / 10.0
        tick_y = lcd.top() + 48
        painter.setPen(QPen(QColor("#e8ebef"), 1.35))
        painter.drawLine(QPointF(x0, tick_y), QPointF(x1, tick_y))
        for index in range(11):
            x = x0 + index * step
            length = 11 if index in (0, 5, 10) else 6
            painter.drawLine(QPointF(x, tick_y), QPointF(x, tick_y + length))

        if valid:
            fraction = max(-1.0, min(1.0, delta / self.RANGE))
            half = (x1 - x0) / 2.0
            if fraction < 0:
                marker_left = centre + fraction * half
                marker_width = -fraction * half
            else:
                marker_left = centre
                marker_width = fraction * half
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("#f0f2f5"))
            painter.drawRect(
                QRectF(marker_left, tick_y + 13, max(2.0, marker_width), 20)
            )
