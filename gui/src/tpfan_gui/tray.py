from __future__ import annotations
from typing import Optional

from PyQt6.QtCore import Qt, QObject, QRectF, pyqtSignal
from PyQt6.QtGui import (QAction, QActionGroup, QColor, QFont, QIcon,
                         QLinearGradient, QPainter, QPixmap)
from PyQt6.QtWidgets import QMenu, QSystemTrayIcon

from .ipc.dbus_client import TickPayload
from .views.curve_editor import format_mode_label, level_label


# Dunkel genug, damit die weiße Zahl darauf lesbar bleibt.
LEVEL_COLOR_GRAY = QColor(90, 99, 110)
LEVEL_COLOR_GREEN = QColor(22, 132, 80)
LEVEL_COLOR_YELLOW = QColor(176, 101, 0)
LEVEL_COLOR_RED = QColor(196, 43, 43)


def color_for_level(level: str) -> QColor:
    if level in ("0", "1", "2"):
        return LEVEL_COLOR_GREEN
    if level in ("3", "4", "5"):
        return LEVEL_COLOR_YELLOW
    if level in ("6", "7", "disengaged", "full-speed"):
        return LEVEL_COLOR_RED
    return LEVEL_COLOR_GRAY


def _bar_fraction(level: str) -> float:
    if level in ("disengaged", "full-speed"):
        return 1.0
    return int(level) / 7 if level.isdigit() else 0.0


def make_level_icon(level: str, size: int = 64, temp: Optional[float] = None) -> QIcon:
    """Kachel in der Level-Farbe: Temperatur groß, darunter das Level als Balken."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)

    color = color_for_level(level)
    gradient = QLinearGradient(0, 0, 0, size)
    gradient.setColorAt(0.0, color.lighter(118))
    gradient.setColorAt(1.0, color)
    painter.setBrush(gradient)
    painter.drawRoundedRect(QRectF(0, 0, size, size), size * 0.24, size * 0.24)

    bar = QRectF(size * 0.16, size * 0.78, size * 0.68, size * 0.11)
    radius = bar.height() / 2
    painter.setBrush(QColor(255, 255, 255, 80))
    painter.drawRoundedRect(bar, radius, radius)
    fraction = _bar_fraction(level)
    if fraction > 0:
        painter.setBrush(QColor(255, 255, 255))
        painter.drawRoundedRect(
            QRectF(bar.x(), bar.y(), bar.width() * fraction, bar.height()),
            radius, radius)

    if temp is not None:
        text = f"{int(round(temp))}"
        font = QFont()
        font.setWeight(QFont.Weight.ExtraBold)
        # Dreistellige Werte etwas kleiner, damit sie in die Kachel passen.
        font.setPixelSize(max(8, int(size * (0.56 if len(text) < 3 else 0.44))))
        painter.setFont(font)
        painter.setPen(QColor(255, 255, 255))
        painter.drawText(QRectF(0, size * 0.04, size, size * 0.74),
                         Qt.AlignmentFlag.AlignCenter, text)
    painter.end()
    return QIcon(pm)


class TrayController(QObject):
    """System-tray UI with status display and quick actions.

    Signals:
        modeRequested(str)    - Auto/Kurve/Manuell aus dem Submenü
        levelRequested(str)   - 0..7 oder 'disengaged' aus dem Submenü
        openRequested()       - 'Öffnen' oder Doppelklick aufs Tray-Icon
        quitRequested()       - 'Beenden'
    """

    modeRequested = pyqtSignal(str)
    levelRequested = pyqtSignal(str)
    openRequested = pyqtSignal()
    quitRequested = pyqtSignal()

    MODES = [("auto", "Auto"), ("curve", "Kurve"), ("manual", "Manuell")]
    LEVELS = ["0", "1", "2", "3", "4", "5", "6", "7", "disengaged"]

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._mode: str = "auto"
        self._curve_points: list = []
        self._last_payload: Optional[TickPayload] = None

        self.tray = QSystemTrayIcon(make_level_icon("auto"), parent)

        self.menu = QMenu()
        self._status_action = self.menu.addAction("tpfan — keine Daten")
        self._status_action.setEnabled(False)
        self._max_action = self.menu.addAction("Max: —")
        self._max_action.setEnabled(False)
        self._level_action = self.menu.addAction("Level: —")
        self._level_action.setEnabled(False)
        self.menu.addSeparator()

        mode_menu = self.menu.addMenu("Modus")
        self._mode_group = QActionGroup(self.menu)
        self._mode_group.setExclusive(True)
        self._mode_actions: dict[str, QAction] = {}
        for key, label in self.MODES:
            a = QAction(label, mode_menu, checkable=True)
            a.triggered.connect(lambda _=False, k=key: self.modeRequested.emit(k))
            self._mode_group.addAction(a)
            mode_menu.addAction(a)
            self._mode_actions[key] = a

        self._level_menu = self.menu.addMenu("Manuelles Level")
        for lvl in self.LEVELS:
            a = QAction(level_label(lvl), self._level_menu)
            a.triggered.connect(lambda _=False, v=lvl: self.levelRequested.emit(v))
            self._level_menu.addAction(a)
        self._level_menu.setEnabled(False)

        self.menu.addSeparator()
        open_act = self.menu.addAction("Öffnen")
        open_act.triggered.connect(self.openRequested)
        quit_act = self.menu.addAction("Beenden")
        quit_act.triggered.connect(self.quitRequested)

        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self._on_activated)
        self.tray.setToolTip("tpfan — Daemon nicht verbunden")
        self.apply_mode(self._mode)

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.openRequested.emit()

    def show(self) -> None:
        self.tray.show()

    def notify(self, message: str) -> None:
        self.tray.showMessage("tpfan", message,
                              QSystemTrayIcon.MessageIcon.Critical)

    def apply_mode(self, mode: str) -> None:
        self._mode = mode
        for key, a in self._mode_actions.items():
            a.setChecked(key == mode)
        self._level_menu.setEnabled(mode == "manual")
        self._refresh_status_header()
        self._refresh_tooltip()

    def apply_curve(self, curve_points) -> None:
        self._curve_points = list(curve_points or [])
        self._refresh_status_header()
        self._refresh_tooltip()

    def _refresh_status_header(self) -> None:
        self._status_action.setText(
            f"Modus: {format_mode_label(self._mode, self._curve_points)}"
        )

    def apply_tick(self, p: TickPayload) -> None:
        self._last_payload = p
        if p.temps:
            name, val = max(p.temps.items(), key=lambda kv: kv[1])
            self.tray.setIcon(make_level_icon(p.level, temp=val))
            self._max_action.setText(f"Max: {name} {val:.1f} °C")
        else:
            self.tray.setIcon(make_level_icon(p.level))
            self._max_action.setText("Max: —")
        rpm = p.fans[0][0] if p.fans else None
        if rpm is not None:
            self._level_action.setText(f"Level: {level_label(p.level)}  ·  {rpm} RPM")
        else:
            self._level_action.setText(f"Level: {level_label(p.level)}")
        self._refresh_tooltip()

    def set_connected(self, ok: bool) -> None:
        if not ok:
            self.tray.setToolTip("tpfan — Daemon nicht verbunden")
            self._status_action.setText("tpfan — Daemon nicht verbunden")
            self.tray.setIcon(make_level_icon("auto"))
        else:
            self._refresh_status_header()
            self._refresh_tooltip()

    def _refresh_tooltip(self) -> None:
        mode_label = format_mode_label(self._mode, self._curve_points)
        p = self._last_payload
        if p is None:
            self.tray.setToolTip(f"tpfan — Modus: {mode_label}")
            return
        lines = [f"tpfan — Modus: {mode_label}"]
        if p.temps:
            name, val = max(p.temps.items(), key=lambda kv: kv[1])
            lines.append(f"Max: {name} {val:.1f} °C")
        rpm = p.fans[0][0] if p.fans else None
        if rpm is not None:
            lines.append(f"Level: {level_label(p.level)} · {rpm} RPM")
        else:
            lines.append(f"Level: {level_label(p.level)}")
        self.tray.setToolTip("\n".join(lines))
