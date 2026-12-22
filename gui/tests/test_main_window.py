from __future__ import annotations
import pytest

pytest.importorskip("pytestqt")


class _FakeClient:
    """Minimal fake DBus client exposing the signals/methods MainWindow needs."""
    def __init__(self):
        from PyQt6.QtCore import QObject, pyqtSignal

        class _Signals(QObject):
            tickReceived = pyqtSignal(object)
            emergency = pyqtSignal(float, str)
            connected = pyqtSignal(bool)
            propertiesChanged = pyqtSignal(dict)

        self._s = _Signals()
        self.tickReceived = self._s.tickReceived
        self.emergency = self._s.emergency
        self.connected = self._s.connected
        self.propertiesChanged = self._s.propertiesChanged
        self.mode_calls: list[str] = []
        self.manual_calls: list[str] = []
        self.failsafe_calls: list[float] = []
        self.curve_calls: list = []
        self.save_calls: list = []
        self.delete_calls: list[str] = []
        self.props: dict = {}

    def set_mode(self, m: str): self.mode_calls.append(m)
    def set_manual_level(self, v: str): self.manual_calls.append(v)
    def set_failsafe_temp(self, t: float): self.failsafe_calls.append(t)
    def set_curve(self, points, sensors): self.curve_calls.append((list(points), list(sensors)))
    def get(self, name): return self.props.get(name)
    def save_user_preset(self, name, points, sensors):
        self.save_calls.append((name, list(points), list(sensors)))
    def delete_user_preset(self, name):
        self.delete_calls.append(name)


def test_mode_request_propagates_state(qtbot):
    from tpfan_gui.main_window import MainWindow
    client = _FakeClient()
    win = MainWindow(client)
    qtbot.addWidget(win)

    win.overview.modeRequested.emit("manual")
    assert client.mode_calls == ["manual"]
    assert not win.overview.level_row.isHidden()

    win.overview.modeRequested.emit("auto")
    assert client.mode_calls == ["manual", "auto"]
    assert win.overview.level_row.isHidden()


def test_send_curve_switches_to_curve_mode(qtbot):
    from tpfan_gui.main_window import MainWindow
    client = _FakeClient()
    win = MainWindow(client)
    qtbot.addWidget(win)

    pts = [(40.0, 0), (60.0, 4), (80.0, 7)]
    win._send_curve(pts)

    assert client.curve_calls == [(pts, ["CPU", "GPU", "NVMe"])]
    assert client.mode_calls == ["curve"]
    assert win.overview.level_row.isHidden()


def test_send_curve_does_not_switch_mode_if_set_curve_fails(qtbot):
    from tpfan_gui.main_window import MainWindow
    client = _FakeClient()

    def boom(points, sensors):
        raise RuntimeError("polkit denied")

    client.set_curve = boom
    win = MainWindow(client)
    qtbot.addWidget(win)

    win._send_curve([(40.0, 0), (80.0, 7)])
    assert client.mode_calls == []


def test_reconnect_resets_t0(qtbot):
    from tpfan_gui.main_window import MainWindow
    client = _FakeClient()
    win = MainWindow(client)
    qtbot.addWidget(win)

    win._t0 = 123.0
    win._on_connected(False)
    assert win._t0 == 123.0
    win._on_connected(True)
    assert win._t0 is None


def test_friendly_error_maps_polkit_and_disconnected():
    from tpfan_gui.main_window import MainWindow
    assert "polkit" in MainWindow._friendly_error(RuntimeError("AccessDenied: blah")).lower() \
        or "Berechtigung" in MainWindow._friendly_error(RuntimeError("AccessDenied: blah"))
    assert MainWindow._friendly_error(RuntimeError("polkit denied")) == "Keine Berechtigung (polkit verweigert)"
    assert MainWindow._friendly_error(RuntimeError("daemon not connected")) == "Daemon nicht verbunden"
    assert MainWindow._friendly_error(RuntimeError("something else")) == "something else"


def test_main_window_syncs_user_presets_on_connect(qtbot):
    from tpfan_gui.main_window import MainWindow
    client = _FakeClient()
    client.props = {
        "Curve": [(40.0, 0), (80.0, 7)],
        "UserPresets": {"Meins": ([(42.0, 0), (80.0, 7)], ["CPU"])},
    }
    w = MainWindow(client)
    qtbot.addWidget(w)
    client.connected.emit(True)
    names = [b.text() for b in w.curve_editor.user_preset_buttons]
    assert names == ["Meins"]


def test_main_window_save_preset_calls_client(qtbot, monkeypatch):
    from tpfan_gui.main_window import MainWindow
    from PyQt6 import QtWidgets

    client = _FakeClient()
    client.props = {"Curve": [(40.0, 0), (80.0, 7)], "UserPresets": {}}

    monkeypatch.setattr(QtWidgets.QInputDialog, "getText",
                        staticmethod(lambda *a, **k: ("Mein", True)))
    w = MainWindow(client)
    qtbot.addWidget(w)
    client.connected.emit(True)
    w.curve_editor.save_as_btn.click()
    assert len(client.save_calls) == 1
    name, pts, sensors = client.save_calls[0]
    assert name == "Mein"
    assert sensors == ["CPU", "GPU", "NVMe"]


def _window(qtbot, **props):
    from tpfan_gui.main_window import MainWindow
    client = _FakeClient()
    client.props = dict(props)
    win = MainWindow(client)
    qtbot.addWidget(win)
    return client, win


def test_repeated_emergency_signals_are_one_event_without_dialog(qtbot, monkeypatch):
    from PyQt6 import QtWidgets
    dialogs = []
    monkeypatch.setattr(QtWidgets.QMessageBox, "critical",
                        staticmethod(lambda *a, **k: dialogs.append(a)))
    client, win = _window(qtbot)
    events = []
    win.emergencyStarted.connect(events.append)

    client.emergency.emit(96.0, "CPU")
    client.emergency.emit(97.0, "CPU")

    assert dialogs == []
    assert len(events) == 1
    assert not win.emergency_banner.isHidden()
    assert "97.0" in win.emergency_label.text()


def test_emergency_after_quiet_period_is_a_new_event(qtbot):
    client, win = _window(qtbot)
    events = []
    win.emergencyStarted.connect(events.append)

    client.emergency.emit(96.0, "CPU")
    win._emergency_quiet.timeout.emit()
    assert "war aktiv" in win.emergency_label.text()
    win._emergency_quiet.stop()
    client.emergency.emit(98.0, "GPU")

    assert len(events) == 2


def test_modes_panel_and_failsafe_show_daemon_state_on_start(qtbot):
    _, win = _window(qtbot, Mode="manual", FailsafeTemp=85.0)
    assert win.overview.manual_btn.isChecked()
    assert not win.overview.level_row.isHidden()
    assert win.more.failsafe_spin.value() == 85.0


def test_modes_panel_follows_property_changes(qtbot):
    client, win = _window(qtbot, Mode="auto")
    client.props["Mode"] = "curve"
    client.propertiesChanged.emit({"Mode": "curve"})
    assert win.overview.curve_btn.isChecked()
    assert not win.overview.auto_btn.isChecked()


def test_rejected_mode_click_keeps_previous_mode_checked(qtbot):
    client, win = _window(qtbot, Mode="auto")

    def deny(mode):
        raise RuntimeError("polkit denied")

    client.set_mode = deny
    win.overview.manual_btn.click()
    assert win.overview.auto_btn.isChecked()
    assert not win.overview.manual_btn.isChecked()


def test_apply_and_save_keep_the_daemons_curve_sensors(qtbot):
    client, win = _window(qtbot, CurveSensors=["CPU", "RAM"])
    pts = [(40.0, 0), (80.0, 7)]
    win._send_curve(pts)
    win._save_user_preset("x", pts)
    assert client.curve_calls[0][1] == ["CPU", "RAM"]
    assert client.save_calls[0][2] == ["CPU", "RAM"]


def test_window_fits_a_small_screen(qtbot):
    _, win = _window(qtbot, Mode="curve",
                     Curve=[(40.0 + 5 * i, i) for i in range(8)])
    win.more.refresh()
    hint = win.minimumSizeHint()
    assert hint.width() <= 700
    assert hint.height() <= 600


def test_window_has_the_four_tabs(qtbot):
    _, win = _window(qtbot)
    names = [win.tabs.tabText(i) for i in range(win.tabs.count())]
    assert names == ["Übersicht", "Kurve", "Verlauf", "Mehr"]


def test_tick_marks_the_hottest_curve_sensor_in_the_curve(qtbot):
    from tpfan_gui.ipc.dbus_client import TickPayload
    client, win = _window(qtbot, CurveSensors=["CPU", "GPU"])
    client.tickReceived.emit(TickPayload(
        temps={"CPU": 50.0, "GPU": 55.0, "RAM": 90.0}, fans=[], level="2"))
    assert win.curve_editor.temp_line.value() == 55.0


def test_boot_grace_is_reread_on_ticks_until_it_ends(qtbot):
    from tpfan_gui.ipc.dbus_client import TickPayload
    client, win = _window(qtbot, BootGraceRemaining=10.0)
    assert not win.overview.boot_lbl.isHidden()
    client.props["BootGraceRemaining"] = 0.0
    client.tickReceived.emit(TickPayload(temps={}, fans=[], level="auto"))
    assert win.overview.boot_lbl.isHidden()


def test_failsafe_change_is_sent_and_reverted_when_rejected(qtbot):
    client, win = _window(qtbot, FailsafeTemp=95.0)

    def deny(temp):
        raise RuntimeError("polkit denied")

    client.set_failsafe_temp = deny
    win.more.failsafe_spin.setValue(60.0)
    win.more.failsafe_spin.editingFinished.emit()
    assert win.more.failsafe_spin.value() == 95.0
