from __future__ import annotations
from PyQt6.QtCore import QTime, QTimer, pyqtSignal
from PyQt6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QMainWindow, QMessageBox,
                             QPushButton, QScrollArea, QStatusBar, QTabWidget,
                             QVBoxLayout, QWidget)

from .ipc.dbus_client import TickPayload
from .views.dashboard import Dashboard
from .views.history import make_widget as make_history
from .views.curve_editor import CurveModel, make_widget as make_curve_editor
from .views.info import InfoView
from .views.modes import ModesPanel
from .views.status import StatusView

DEFAULT_SENSORS = ["CPU", "GPU", "NVMe"]
# Der Daemon meldet den Failsafe in jedem Tick erneut. Bleibt das Signal so
# lange aus, gilt das Ereignis als beendet.
EMERGENCY_QUIET_MS = 5000


def _scrollable(widget: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setWidget(widget)
    return area


class MainWindow(QMainWindow):
    emergencyStarted = pyqtSignal(str)

    def __init__(self, client):
        super().__init__()
        self.setWindowTitle("tpfan")
        self.client = client

        self.curve_model = CurveModel(points=[(40.0, 0), (55.0, 2), (70.0, 4), (80.0, 7)])
        self.dashboard = Dashboard()
        self.history = make_history()
        self.curve_editor = make_curve_editor(
            self.curve_model, self._send_curve,
            on_save_preset=self._save_user_preset,
            on_delete_preset=self._delete_user_preset,
        )
        self.modes = ModesPanel(profiles=["quiet", "balanced", "performance"])
        self.status = StatusView(client)
        self.info = InfoView()

        tabs = QTabWidget()
        tabs.addTab(self.dashboard, "Übersicht")
        tabs.addTab(self.history, "Verlauf")
        tabs.addTab(self.curve_editor, "Kurve")
        tabs.addTab(_scrollable(self.modes), "Modus")
        self.status_page = _scrollable(self.status)
        tabs.addTab(self.status_page, "Status")
        tabs.addTab(self.info, "Info")
        self.tabs = tabs
        tabs.currentChanged.connect(self._on_tab_changed)
        self.emergency_banner = QFrame()
        self.emergency_banner.setStyleSheet(
            "QFrame { background: #b3261e; } QLabel { color: white; font-weight: bold; }")
        banner = QHBoxLayout(self.emergency_banner)
        self.emergency_label = QLabel()
        self.emergency_label.setWordWrap(True)
        banner.addWidget(self.emergency_label, 1)
        close = QPushButton("Schließen")
        close.clicked.connect(self.emergency_banner.hide)
        banner.addWidget(close)
        self.emergency_banner.hide()

        self._emergency_text = ""
        self._emergency_quiet = QTimer(self)
        self._emergency_quiet.setSingleShot(True)
        self._emergency_quiet.setInterval(EMERGENCY_QUIET_MS)
        self._emergency_quiet.timeout.connect(self._on_emergency_over)

        central = QWidget()
        lay = QVBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.emergency_banner)
        lay.addWidget(tabs)
        self.setCentralWidget(central)
        self.setStatusBar(QStatusBar())

        client.tickReceived.connect(self._on_tick)
        client.emergency.connect(self._on_emergency)
        client.connected.connect(self._on_connected)
        client.propertiesChanged.connect(lambda _changed: self.sync_modes_from_daemon())

        self.modes.modeRequested.connect(self._send_mode)
        self.modes.manualLevelRequested.connect(self._wrap(self.client.set_manual_level))
        self.modes.failsafeRequested.connect(self._send_failsafe)

        self._t0 = None

        # Daemon kann bereits verbunden sein, bevor wir den Slot registriert haben
        # (make_client() ruft _try_connect() synchron in __init__). Daher initial syncen.
        self._sync_curve_from_daemon()
        self._sync_user_presets_from_daemon()
        self.sync_modes_from_daemon()

    @staticmethod
    def _friendly_error(e: Exception) -> str:
        msg = str(e)
        low = msg.lower()
        if "accessdenied" in low or "polkit" in low or "not authorized" in low:
            return "Keine Berechtigung (polkit verweigert)"
        if "not connected" in low or "daemonnotconnected" in low:
            return "Daemon nicht verbunden"
        return msg

    def _wrap(self, fn):
        def call(*args):
            try:
                fn(*args)
            except Exception as e:
                QMessageBox.warning(self, "tpfan", self._friendly_error(e))
        return call

    def _send_mode(self, mode: str):
        try:
            self.client.set_mode(mode)
            self.modes.set_mode_state(mode)
        except Exception as e:
            QMessageBox.warning(self, "tpfan", self._friendly_error(e))
        self.sync_modes_from_daemon()

    def _send_failsafe(self, temp: float):
        self._wrap(self.client.set_failsafe_temp)(temp)
        self.sync_modes_from_daemon()

    def sync_modes_from_daemon(self) -> None:
        try:
            mode = self.client.get("Mode")
            failsafe = self.client.get("FailsafeTemp")
        except Exception:
            return
        if mode:
            self.modes.set_mode_state(str(mode))
        if failsafe is not None:
            self.modes.set_failsafe(float(failsafe))

    def _curve_sensors(self) -> list[str]:
        try:
            sensors = self.client.get("CurveSensors")
        except Exception:
            sensors = None
        return [str(s) for s in sensors] if sensors else list(DEFAULT_SENSORS)

    def _send_curve(self, points):
        try:
            self.client.set_curve(points, self._curve_sensors())
            self.client.set_mode("curve")
            self.modes.set_mode_state("curve")
        except Exception as e:
            QMessageBox.warning(self, "tpfan", self._friendly_error(e))

    def _save_user_preset(self, name: str, points):
        try:
            self.client.save_user_preset(name, list(points), self._curve_sensors())
            self._sync_user_presets_from_daemon()
        except Exception as e:
            QMessageBox.warning(self, "tpfan", self._friendly_error(e))

    def _delete_user_preset(self, name: str):
        try:
            self.client.delete_user_preset(name)
            self._sync_user_presets_from_daemon()
        except Exception as e:
            QMessageBox.warning(self, "tpfan", self._friendly_error(e))

    def _sync_user_presets_from_daemon(self) -> None:
        try:
            presets = self.client.get("UserPresets")
        except Exception:
            return
        if presets is None:
            return
        normalized = {}
        for name, val in dict(presets).items():
            try:
                points, sensors = val
                normalized[str(name)] = (
                    [(float(t), int(l)) for t, l in points],
                    [str(s) for s in sensors],
                )
            except (TypeError, ValueError):
                continue
        setter = getattr(self.curve_editor, "set_user_presets", None)
        if callable(setter):
            setter(normalized)

    def _on_tab_changed(self, index: int) -> None:
        if self.tabs.widget(index) is self.status_page:
            self.status.refresh()

    def _on_tick(self, payload: TickPayload):
        self.dashboard.apply_tick(payload)
        import time
        t = time.monotonic()
        if self._t0 is None:
            self._t0 = t
        self.history.append(t - self._t0, payload.temps)
        if self.tabs.currentWidget() is self.status_page:
            self.status.refresh()

    def _on_emergency(self, temp: float, sensor: str):
        new_event = not self._emergency_quiet.isActive()
        self._emergency_quiet.start()
        self._emergency_text = f"{sensor} bei {temp:.1f} °C"
        self.emergency_label.setText(f"Failsafe ausgelöst: {self._emergency_text}")
        if new_event:
            self.emergency_banner.show()
            self.emergencyStarted.emit(f"Failsafe wegen {self._emergency_text} aktiviert.")

    def _on_emergency_over(self):
        now = QTime.currentTime().toString("HH:mm")
        self.emergency_label.setText(
            f"Failsafe war aktiv (zuletzt {self._emergency_text}, {now} Uhr)")

    def _on_connected(self, ok: bool):
        self.statusBar().showMessage("Verbunden" if ok else "Daemon nicht erreichbar")
        if ok:
            self._t0 = None
            self._sync_curve_from_daemon()
            self._sync_user_presets_from_daemon()
            self.sync_modes_from_daemon()

    def _sync_curve_from_daemon(self) -> None:
        try:
            pts = self.client.get("Curve")
        except Exception:
            return
        if not pts:
            return
        try:
            self.curve_model.points = [(float(t), int(l)) for t, l in pts]
        except (TypeError, ValueError):
            return
        refresh = getattr(self.curve_editor, "refresh", None)
        if callable(refresh):
            refresh()
