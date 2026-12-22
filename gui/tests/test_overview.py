from __future__ import annotations
import pytest

pytest.importorskip("pytestqt")

from tpfan_gui.ipc.dbus_client import TickPayload


def _overview(qtbot):
    from tpfan_gui.views.overview import Overview
    v = Overview()
    qtbot.addWidget(v)
    return v


def _tick(temps, rpm=2200, level="2"):
    return TickPayload(temps=temps, fans=[(rpm, level)], level=level)


def test_tiles_show_hottest_sensor_fan_and_level(qtbot):
    v = _overview(qtbot)
    v.apply_tick(_tick({"CPU": 45.5, "GPU": 50.0}, rpm=2874))
    assert v.temp_lbl.text() == "50.0 °C"
    assert "GPU" in v.temp_name_lbl.text()
    assert v.rpm_lbl.text() == "2874 RPM"
    assert v.level_lbl.text() == "Level 2"


def test_disengaged_is_shown_as_max(qtbot):
    v = _overview(qtbot)
    v.apply_tick(_tick({"CPU": 96.0}, level="disengaged"))
    assert v.level_lbl.text() == "Level max"


def test_only_reported_sensors_are_listed_including_unknown_ones(qtbot):
    v = _overview(qtbot)
    v.apply_tick(_tick({"CPU": 50.0, "nvme2-Composite": 40.0}))
    assert set(v.value_labels) == {"CPU", "nvme2-Composite"}


def test_session_max_and_reset(qtbot):
    v = _overview(qtbot)
    for t in (50.0, 60.0, 55.0):
        v.apply_tick(_tick({"CPU": t}))
    assert v.value_labels["CPU"].text() == "55.0 °C"
    assert v.max_labels["CPU"].text() == "60.0 °C"
    v.reset_max_btn.click()
    assert v.max_labels["CPU"].text() == "55.0 °C"


def test_vanished_sensor_shows_dash_and_keeps_max(qtbot):
    v = _overview(qtbot)
    v.apply_tick(_tick({"CPU": 50.0, "GPU": 40.0}))
    v.apply_tick(_tick({"CPU": 51.0}))
    assert v.value_labels["GPU"].text() == "—"
    assert v.max_labels["GPU"].text() == "40.0 °C"


def test_curve_sensors_are_marked(qtbot):
    v = _overview(qtbot)
    v.set_curve_sensors(["CPU"])
    v.apply_tick(_tick({"CPU": 50.0, "RAM": 40.0}))
    assert "●" in v.name_labels["CPU"].text()
    assert "●" not in v.name_labels["RAM"].text()


def test_level_buttons_only_visible_in_manual_mode(qtbot):
    v = _overview(qtbot)
    v.set_mode_state("auto")
    assert v.level_row.isHidden()
    v.set_mode_state("manual")
    assert not v.level_row.isHidden()
    assert v.manual_btn.isChecked()


def test_mode_click_only_requests_and_does_not_toggle(qtbot):
    v = _overview(qtbot)
    v.set_mode_state("auto")
    with qtbot.waitSignal(v.modeRequested, timeout=500) as blocker:
        v.curve_btn.click()
    assert blocker.args == ["curve"]
    assert v.auto_btn.isChecked() and not v.curve_btn.isChecked()


def test_max_button_requests_disengaged(qtbot):
    v = _overview(qtbot)
    button = v.level_buttons["disengaged"]
    assert button.text() == "max" and button.toolTip()
    with qtbot.waitSignal(v.manualLevelRequested, timeout=500) as blocker:
        button.setEnabled(True)
        button.click()
    assert blocker.args == ["disengaged"]


def test_active_profile_is_named_without_checked_button(qtbot):
    v = _overview(qtbot)
    v.set_mode_state("profile:quiet")
    assert v.mode_lbl.text() == "Profil quiet"
    assert not any(b.isChecked() for b in (v.auto_btn, v.curve_btn, v.manual_btn))


def test_boot_grace_hint(qtbot):
    v = _overview(qtbot)
    v.set_boot_grace(12.4)
    assert not v.boot_lbl.isHidden() and "12" in v.boot_lbl.text()
    v.set_boot_grace(0.0)
    assert v.boot_lbl.isHidden()
