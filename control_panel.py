"""Control panel window: switch overlays on/off, edit layout, pick the data rate."""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QAbstractButton, QComboBox, QFrame, QHBoxLayout, QLabel,
                               QPushButton, QScrollArea, QSlider, QVBoxLayout, QWidget)

# overlay name -> (title, description, category)
META = {
    "lap_timer_box": ("Racelogic Lap Timer", "Canlı tur süresi ve tamamlanan tur sayısı", "Racelogic"),
    "delta_box": ("Racelogic Delta", "En iyi tura göre canlı delta ve gösterge skalası", "Racelogic"),
    "dash": ("Dash", "Vites, hız, devir, lastikler, yakıt ve enerji", "Sürüş"),
    "shift_lights": ("Shift lights", "Devre göre vites uyarı ışıkları", "Sürüş"),
    "inputs": ("Inputs", "Gaz, fren, direksiyon ve kısa iz grafiği", "Sürüş"),
    "pedal_trace": ("Pedal trace", "Son saniyelerin gaz / fren grafiği", "Sürüş"),
    "steering": ("Direksiyon", "Direksiyon değeri ve simgesi", "Sürüş"),
    "gforce": ("G-force", "Yanal ve boyuna G dairesi", "Sürüş"),
    "relative": ("Relative", "Önündeki ve arkandaki araçlar", "Yarış"),
    "standings": ("Standings", "Sınıf renkli sıralama", "Yarış"),
    "fuel": ("Fuel / Energy", "Yakıt ve enerji tüketimi", "Yarış"),
    "fuel_calc": ("Fuel calc", "Yarış sonu yakıt, pit sayısı ve pit zamanı", "Yarış"),
    "start_lights": ("Start lights", "Start ışıkları (kendiliğinden görünür)", "Yarış"),
    "weather": ("Hava durumu", "Hava / pist sıcaklığı, yağmur, ıslaklık", "Yarış"),
    "track_map": ("Track map", "Pist haritası ve araçlar", "Pist"),
    "corner_coach": ("Corner coach", "Viraj hedef hızı ve fren noktası", "Pist"),
    "tyres": ("Tyres", "Lastik sıcaklığı, basınç, aşınma", "Araç"),
    "settings": ("In-car settings", "TC, ABS, fren dengesi, motor haritası", "Araç"),
}
CATEGORIES = ("Racelogic", "Sürüş", "Yarış", "Pist", "Araç")
HZ_CHOICES = (30, 60, 90, 120, 144)

QSS = """
QWidget#root { background: #0e1014; }
QLabel { color: #e8e8e8; }
QLabel#title { font-size: 22px; font-weight: 700; }
QLabel#muted { color: #8a8a93; font-size: 11px; }
QLabel#section { color: #facc15; font-size: 11px; font-weight: 700; letter-spacing: 1px; }
QLabel#pill { border-radius: 10px; padding: 3px 10px; font-size: 11px; font-weight: 700; }
QFrame#card { background: #171a21; border: 1px solid #232733; border-radius: 10px; }
QPushButton { background: #232733; color: #e8e8e8; border: none; border-radius: 8px; padding: 7px 12px; }
QPushButton:hover { background: #2d3342; }
QPushButton#danger { background: #3a1d22; color: #fca5a5; }
QPushButton#danger:hover { background: #4b242b; }
QComboBox { background: #232733; color: #e8e8e8; border: none; border-radius: 8px; padding: 6px 10px; }
QComboBox QAbstractItemView { background: #171a21; color: #e8e8e8; selection-background-color: #facc15;
                              selection-color: #111; border: 1px solid #232733; }
QSlider::groove:horizontal { height: 4px; background: #2b303c; border-radius: 2px; }
QSlider::sub-page:horizontal { background: #facc15; border-radius: 2px; }
QSlider::handle:horizontal { background: #e8e8e8; width: 12px; margin: -5px 0; border-radius: 6px; }
QScrollArea { border: none; background: transparent; }
QScrollBar:vertical { background: transparent; width: 8px; }
QScrollBar::handle:vertical { background: #2b303c; border-radius: 4px; min-height: 24px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
"""


class Switch(QAbstractButton):
    def __init__(self, checked=False):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(checked)
        self.setFixedSize(42, 24)
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on = self.isChecked()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#facc15" if on else "#3b3f4a"))
        p.drawRoundedRect(QRectF(0, 0, 42, 24), 12, 12)
        p.setBrush(QColor("#111111" if on else "#9aa0ad"))
        p.drawEllipse(QRectF(21 if on else 3, 3, 18, 18))


def card():
    f = QFrame()
    f.setObjectName("card")
    return f


class ControlPanel(QWidget):
    def __init__(self, wins, hz, on_toggle, on_background, on_edit, on_hz, on_all, on_reset, on_quit):
        super().__init__()
        self.setObjectName("root")
        self.setWindowTitle("LMU Hybrid")
        self.resize(540, 720)
        self.setStyleSheet(QSS)
        self.switches, self.cb_hz, self.cb_edit = {}, on_hz, on_edit
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(12)

        head = QHBoxLayout()
        col = QVBoxLayout()
        t = QLabel("LMU Hybrid")
        t.setObjectName("title")
        sub = QLabel("Le Mans Ultimate · Racelogic Lap Timer + Delta")
        sub.setObjectName("muted")
        col.addWidget(t)
        col.addWidget(sub)
        head.addLayout(col)
        head.addStretch()
        self.pill = QLabel("LMU bekleniyor")
        self.pill.setObjectName("pill")
        head.addWidget(self.pill, 0, Qt.AlignTop)
        root.addLayout(head)
        self.set_status("LMU bekleniyor", "#facc15")

        ctl = card()
        cl = QVBoxLayout(ctl)
        cl.setContentsMargins(14, 12, 14, 12)
        cl.setSpacing(10)
        row = QHBoxLayout()
        self.edit_sw = Switch(False)
        self.edit_sw.toggled.connect(on_edit)
        et = QVBoxLayout()
        et.addWidget(QLabel("Düzenleme modu"))
        eh = QLabel("Overlay'leri sürükle, fare tekeriyle boyutlandır")
        eh.setObjectName("muted")
        et.addWidget(eh)
        row.addWidget(self.edit_sw)
        row.addLayout(et)
        row.addStretch()
        cl.addLayout(row)
        row2 = QHBoxLayout()
        lab = QLabel("Veri hızı")
        self.combo = QComboBox()
        for h in HZ_CHOICES:
            self.combo.addItem(f"{h} Hz", h)
        idx = self.combo.findData(hz)
        if idx < 0:
            self.combo.addItem(f"{hz} Hz", hz)
            idx = self.combo.count() - 1
        self.combo.setCurrentIndex(idx)
        self.combo.currentIndexChanged.connect(lambda _: on_hz(self.combo.currentData()))
        self.stats = QLabel("")
        self.stats.setObjectName("muted")
        row2.addWidget(lab)
        row2.addWidget(self.combo)
        row2.addWidget(self.stats)
        row2.addStretch()
        cl.addLayout(row2)
        row3 = QHBoxLayout()
        for text, fn in (("Tümünü aç", lambda: on_all(True)), ("Tümünü kapat", lambda: on_all(False)),
                         ("Konumları sıfırla", on_reset)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row3.addWidget(b)
        cl.addLayout(row3)
        root.addWidget(ctl)

        area = QScrollArea()
        area.setWidgetResizable(True)
        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        il = QVBoxLayout(inner)
        il.setContentsMargins(0, 0, 4, 0)
        il.setSpacing(8)
        by_name = {w.name: w for w in wins}
        for cat in CATEGORIES:
            names = [n for n, m in META.items() if m[2] == cat and n in by_name]
            if not names:
                continue
            s = QLabel(cat.upper())
            s.setObjectName("section")
            il.addWidget(s)
            for n in names:
                il.addWidget(self._row(by_name[n], on_toggle, on_background))
        il.addStretch()
        area.setWidget(inner)
        root.addWidget(area, 1)

        foot = QHBoxLayout()
        hint = QLabel("Pencereyi kapatırsan tepsiye küçülür.")
        hint.setObjectName("muted")
        q = QPushButton("Çıkış")
        q.setObjectName("danger")
        q.clicked.connect(on_quit)
        foot.addWidget(hint)
        foot.addStretch()
        foot.addWidget(q)
        root.addLayout(foot)

    def _row(self, w, on_toggle, on_background):
        title, desc, _ = META[w.name]
        f = card()
        h = QHBoxLayout(f)
        h.setContentsMargins(12, 9, 12, 9)
        sw = Switch(w.enabled)
        sw.toggled.connect(lambda on, w=w: on_toggle(w, on))
        self.switches[w.name] = sw
        h.addWidget(sw)
        col = QVBoxLayout()
        col.setSpacing(1)
        col.addWidget(QLabel(title))
        d = QLabel(desc)
        d.setObjectName("muted")
        col.addWidget(d)
        h.addLayout(col, 1)
        sl = QSlider(Qt.Horizontal)
        sl.setRange(0, 100)
        sl.setValue(w.background_opacity)
        sl.setFixedWidth(90)
        sl.setToolTip("Arka plan saydamlığı")
        sl.valueChanged.connect(lambda v, w=w: on_background(w, v))
        h.addWidget(sl)
        return f

    # --- called by the app -------------------------------------------------
    def set_status(self, text, color):
        self.pill.setText(text)
        c = QColor(color)
        self.pill.setStyleSheet(f"background: rgba({c.red()},{c.green()},{c.blue()},40); color: {color};")

    def set_stats(self, text):
        self.stats.setText(text)

    def sync(self, wins, edit):
        for w in wins:
            sw = self.switches.get(w.name)
            if sw is not None and sw.isChecked() != w.enabled:
                sw.blockSignals(True)
                sw.setChecked(w.enabled)
                sw.blockSignals(False)
                sw.update()
        self.set_edit(edit)

    def set_edit(self, on):
        if self.edit_sw.isChecked() != on:
            self.edit_sw.blockSignals(True)
            self.edit_sw.setChecked(on)
            self.edit_sw.blockSignals(False)
            self.edit_sw.update()

    def closeEvent(self, e):          # hide to tray instead of quitting
        e.ignore()
        self.hide()
