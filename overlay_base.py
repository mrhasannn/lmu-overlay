"""Shared overlay window base class and colours."""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

YELLOW, WHITE, GREY = "#facc15", "#e8e8e8", "#8a8a93"
CLASS_COLORS = ["#ef4444", "#3b82f6", "#22c55e", "#f59e0b", "#a855f7", "#06b6d4"]


class Overlay(QWidget):
    name, W, H = "base", 300, 100
    REFRESH_HZ = 30   # repaint rate cap; a huge value = follow the data rate

    def __init__(self, cfg):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        c = cfg.get(self.name, {})
        self.scale = c.get("scale", 1.0)
        self.enabled = c.get("on", getattr(self, "DEFAULT_ON", True))
        self.opacity = max(10, min(100, int(c.get("opacity", 100))))
        self.background_opacity = max(0, min(100, int(c.get("background_opacity", 78))))
        self.snap, self.edit, self.drag = None, False, None
        self.move(c.get("x", getattr(self, "DEFAULT_X", 60)),
                  c.get("y", getattr(self, "DEFAULT_Y", 60)))
        self.resize(int(self.W * self.scale), int(self.H * self.scale))
        self.setWindowFlag(Qt.WindowTransparentForInput, True)  # click-through

    def state(self):
        return dict(x=self.x(), y=self.y(), scale=self.scale, on=self.enabled,
                    opacity=self.opacity, background_opacity=self.background_opacity)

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
        p.setOpacity(self.opacity / 100.0)
        bg_alpha = 245 if self.edit else int(255 * self.background_opacity / 100)
        p.setBrush(QColor(14, 14, 18, bg_alpha))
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

    def auto_visible(self, s):
        """Overlays that matter only at certain moments (e.g. start lights) override this."""
        return True
