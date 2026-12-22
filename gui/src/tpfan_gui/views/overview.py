"""Übersicht: Zustand auf einen Blick und die häufigen Handgriffe."""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel,
                             QPushButton, QVBoxLayout, QWidget)

from ..ipc.dbus_client import TickPayload
from .curve_editor import format_mode_label, level_label

SENSOR_ORDER = ["CPU", "GPU", "NVMe", "RAM", "WLAN", "MB-CPU", "MB-GPU", "ACPI"]
MODES = [("auto", "Auto"), ("curve", "Kurve"), ("manual", "Manuell")]
LEVELS = ["0", "1", "2", "3", "4", "5", "6", "7", "disengaged"]


def _sensor_rank(name: str) -> int:
    return SENSOR_ORDER.index(name) if name in SENSOR_ORDER else len(SENSOR_ORDER)


def _tile() -> tuple[QFrame, QLabel, QLabel]:
    frame = QFrame()
    frame.setFrameShape(QFrame.Shape.StyledPanel)
    lay = QVBoxLayout(frame)
    big = QLabel("—")
    font = big.font()
    font.setPointSizeF(font.pointSizeF() * 2.2)
    font.setBold(True)
    big.setFont(font)
    small = QLabel()
    for lbl in (big, small):
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(lbl)
    return frame, big, small


class Overview(QWidget):
    modeRequested = pyqtSignal(str)
    manualLevelRequested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._mode = "auto"
        self._curve_sensors: list[str] = []
        self._temps: dict[str, float] = {}
        self._max: dict[str, float] = {}
        self.name_labels: dict[str, QLabel] = {}
        self.value_labels: dict[str, QLabel] = {}
        self.max_labels: dict[str, QLabel] = {}

        root = QVBoxLayout(self)

        tiles = QHBoxLayout()
        frame, self.temp_lbl, self.temp_name_lbl = _tile()
        self.temp_name_lbl.setText("höchste Temperatur")
        tiles.addWidget(frame, 1)
        frame, self.rpm_lbl, caption = _tile()
        caption.setText("Lüfter")
        tiles.addWidget(frame, 1)
        frame, self.level_lbl, self.mode_lbl = _tile()
        tiles.addWidget(frame, 1)
        root.addLayout(tiles)

        self.boot_lbl = QLabel()
        self.boot_lbl.hide()
        root.addWidget(self.boot_lbl)

        mode_row = QHBoxLayout()
        mode_row.addWidget(QLabel("Modus"))
        self._mode_buttons: dict[str, QPushButton] = {}
        for key, text in MODES:
            b = QPushButton(text)
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=key: self._on_mode_clicked(k))
            mode_row.addWidget(b, 1)
            self._mode_buttons[key] = b
        self.auto_btn, self.curve_btn, self.manual_btn = self._mode_buttons.values()
        root.addLayout(mode_row)

        self.level_row = QWidget()
        row = QHBoxLayout(self.level_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(QLabel("Level"))
        self.level_buttons: dict[str, QPushButton] = {}
        for lvl in LEVELS:
            b = QPushButton(level_label(lvl))
            b.setMinimumWidth(36)
            if lvl == "disengaged":
                b.setToolTip("Maximale Drehzahl, ungeregelt (disengaged)")
            b.clicked.connect(lambda _=False, v=lvl: self.manualLevelRequested.emit(v))
            row.addWidget(b, 1)
            self.level_buttons[lvl] = b
        root.addWidget(self.level_row)

        self._sensor_grid = QGridLayout()
        self._sensor_grid.setHorizontalSpacing(16)
        root.addLayout(self._sensor_grid)

        footer = QHBoxLayout()
        footer.addWidget(QLabel("● steuert die Kurve"))
        footer.addStretch(1)
        self.reset_max_btn = QPushButton("Max zurücksetzen")
        self.reset_max_btn.clicked.connect(self.reset_max)
        footer.addWidget(self.reset_max_btn)
        root.addLayout(footer)
        root.addStretch(1)

        self.set_mode_state("auto")

    # --- Zustand vom Daemon ---
    def _on_mode_clicked(self, key: str) -> None:
        # Angezeigt wird erst, was der Daemon bestätigt hat.
        self.set_mode_state(self._mode, self._curve)
        self.modeRequested.emit(key)

    def set_mode_state(self, mode: str, curve=None) -> None:
        self._mode = mode
        self._curve = curve
        for key, b in self._mode_buttons.items():
            b.setChecked(key == mode)
        self.level_row.setVisible(mode == "manual")
        # Ohne Kurvenpunkte lässt sich die Vorlage nicht benennen.
        label = "Kurve" if mode == "curve" and not curve else format_mode_label(mode, curve)
        self.mode_lbl.setText(label)

    @property
    def curve_sensors(self) -> list[str]:
        return self._curve_sensors

    def set_curve_sensors(self, names) -> None:
        self._curve_sensors = list(names)
        self._update_names()

    def set_boot_grace(self, seconds: float) -> None:
        self.boot_lbl.setText(f"Anlaufphase: noch {seconds:.0f} s im Auto-Modus")
        self.boot_lbl.setVisible(seconds > 0)

    def apply_tick(self, p: TickPayload) -> None:
        self._temps = dict(p.temps)
        for name, v in p.temps.items():
            self._max[name] = max(self._max.get(name, v), v)
        if any(name not in self.value_labels for name in p.temps):
            self._rebuild_sensors()
        self._update_values()
        if p.temps:
            name, val = max(p.temps.items(), key=lambda kv: kv[1])
            self.temp_lbl.setText(f"{val:.1f} °C")
            self.temp_name_lbl.setText(f"höchste: {name}")
        else:
            self.temp_lbl.setText("—")
        self.rpm_lbl.setText(" / ".join(str(rpm) for rpm, _ in p.fans) + " RPM"
                             if p.fans else "—")
        self.level_lbl.setText(f"Level {level_label(p.level)}")

    def reset_max(self) -> None:
        self._max = dict(self._temps)
        self._update_values()

    # --- Sensortabelle ---
    def _rebuild_sensors(self) -> None:
        names = sorted(self._max, key=_sensor_rank)
        while self._sensor_grid.count():
            widget = self._sensor_grid.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()
        self.name_labels, self.value_labels, self.max_labels = {}, {}, {}
        rows = (len(names) + 1) // 2
        right = Qt.AlignmentFlag.AlignRight
        for block in range(2):
            for offset, title in enumerate(("Sensor", "aktuell", "Max")):
                head = QLabel(f"<b>{title}</b>")
                if offset:
                    head.setAlignment(right)
                self._sensor_grid.addWidget(head, 0, block * 3 + offset)
        for i, name in enumerate(names):
            block, row = divmod(i, rows)
            cells = (QLabel(), QLabel(), QLabel())
            for offset, lbl in enumerate(cells):
                if offset:
                    lbl.setAlignment(right)
                self._sensor_grid.addWidget(lbl, row + 1, block * 3 + offset)
            self.name_labels[name], self.value_labels[name], self.max_labels[name] = cells
        self._update_names()

    def _update_names(self) -> None:
        for name, lbl in self.name_labels.items():
            lbl.setText(f"{name} ●" if name in self._curve_sensors else name)

    def _update_values(self) -> None:
        for name, lbl in self.value_labels.items():
            v = self._temps.get(name)
            lbl.setText("—" if v is None else f"{v:.1f} °C")
            mx = self._max.get(name)
            self.max_labels[name].setText("—" if mx is None else f"{mx:.1f} °C")
