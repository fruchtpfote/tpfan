from __future__ import annotations
import pytest

pytest.importorskip("pytestqt")

from tpfan_gui.views.more import MorePage, rpm_rows


class _FakeClient:
    def __init__(self, values):
        self._v = values

    def get(self, name):
        return self._v.get(name)


def test_rpm_rows_renders_stats_dict():
    rows = {r[0]: r for r in rpm_rows({"3": (2600, 2400, 2800, 7), "7": (4800, 4800, 4800, 1)})}
    assert rows["3"] == ("3", "2600", "2400 / 2800", "7")
    assert rows["7"][1] == "4800"
    assert rows["0"][1] == "—"


def test_rpm_rows_ignores_malformed_entries():
    rows = {r[0]: r for r in rpm_rows({"3": "bad"})}
    assert rows["3"][1] == "—"


def test_status_pulls_rpm_stats_from_daemon(qtbot):
    v = MorePage(_FakeClient({"LevelRpmStats": {"3": (2750, 2700, 2800, 4)}}))
    qtbot.addWidget(v)
    v.refresh()
    # row for level "3" is index 3 (0..7, then auto, disengaged)
    assert v.rpm_table.item(3, 0).text() == "3"
    assert v.rpm_table.item(3, 1).text() == "2750"
    assert v.rpm_table.item(3, 2).text() == "2700 / 2800"


def test_refresh_handles_missing_values(qtbot):
    v = MorePage(_FakeClient({}))
    qtbot.addWidget(v)
    v.refresh()
    assert "Daemon —" in v.version_lbl.text()
    assert v.rpm_table.item(3, 1).text() == "—"


def test_version_and_failsafe_from_daemon(qtbot):
    v = MorePage(_FakeClient({"DaemonVersion": "1.2.3"}))
    qtbot.addWidget(v)
    v.refresh()
    assert "1.2.3" in v.version_lbl.text()
    v.set_failsafe(85.0)
    assert v.failsafe_spin.value() == 85.0


def test_failsafe_emits_only_on_change(qtbot):
    v = MorePage(_FakeClient({}))
    qtbot.addWidget(v)
    received: list[float] = []
    v.failsafeRequested.connect(received.append)
    v.failsafe_spin.editingFinished.emit()
    v.failsafe_spin.setValue(85.0)
    v.failsafe_spin.editingFinished.emit()
    v.failsafe_spin.editingFinished.emit()
    assert received == [85.0]


@pytest.mark.parametrize("answer, expected", [("No", 0), ("Yes", 1)])
def test_reset_rpm_stats_asks_first(qtbot, monkeypatch, answer, expected):
    from PyQt6 import QtWidgets

    resets = []
    client = _FakeClient({})
    client.reset_rpm_stats = lambda: resets.append(True)
    v = MorePage(client)
    qtbot.addWidget(v)
    reply = getattr(QtWidgets.QMessageBox.StandardButton, answer)
    monkeypatch.setattr(QtWidgets.QMessageBox, "question",
                        staticmethod(lambda *a, **k: reply))
    v.reset_rpm_btn.click()
    assert len(resets) == expected
