from __future__ import annotations
from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QFormLayout, QGroupBox,
                              QLabel, QTableWidget, QTableWidgetItem,
                              QPushButton, QHBoxLayout, QHeaderView,
                              QCheckBox, QMessageBox)

from .curve_editor import format_mode_label
from .. import __version__ as GUI_VERSION


LEVEL_ORDER = ["0", "1", "2", "3", "4", "5", "6", "7", "auto", "disengaged"]


def rpm_rows(stats: dict) -> list[tuple[str, str, str, str]]:
    """Bringt das vom Daemon gelieferte Stats-Dict in Tabellenform.

    stats: dict[level -> (last, min, max, count)] (alle int).
    """
    out: list[tuple[str, str, str, str]] = []
    for lvl in LEVEL_ORDER:
        v = stats.get(lvl)
        if v:
            try:
                last, mn, mx, n = v
                out.append((lvl, str(int(last)), f"{int(mn)} / {int(mx)}", str(int(n))))
                continue
            except (TypeError, ValueError):
                pass
        out.append((lvl, "—", "—", "0"))
    return out


def _fmt_curve(points: list) -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    for p in points:
        try:
            t = float(p[0])
            lvl = int(p[1])
            rows.append((f"{t:.1f} °C", str(lvl)))
        except (TypeError, ValueError, IndexError):
            continue
    return rows


class StatusView(QWidget):
    """Read-only Übersicht der aktuell gesetzten Daemon-Einstellungen."""

    def __init__(self, client, parent=None):
        super().__init__(parent)
        self._client = client

        root = QVBoxLayout(self)

        gb_general = QGroupBox("Aktuelle Einstellungen")
        form = QFormLayout(gb_general)
        self.mode_lbl = QLabel("—")
        self.level_lbl = QLabel("—")
        self.fan_rpm_lbl = QLabel("—")
        self.failsafe_lbl = QLabel("—")
        self.boot_grace_lbl = QLabel("—")
        self.version_lbl = QLabel("—")
        form.addRow("Modus:", self.mode_lbl)
        form.addRow("Aktueller Level:", self.level_lbl)
        form.addRow("Lüfter-Drehzahl:", self.fan_rpm_lbl)
        form.addRow("Failsafe-Schwelle:", self.failsafe_lbl)
        form.addRow("Boot-Grace:", self.boot_grace_lbl)
        form.addRow("Version:", self.version_lbl)
        root.addWidget(gb_general)

        gb_curve = QGroupBox("Aktive Kurve")
        cl = QVBoxLayout(gb_curve)
        self.sensors_lbl = QLabel("Sensoren: —")
        self.sensors_lbl.setWordWrap(True)
        cl.addWidget(self.sensors_lbl)
        self.curve_table = QTableWidget(0, 2)
        self.curve_table.setHorizontalHeaderLabels(["Temperatur", "Level"])
        self.curve_table.verticalHeader().setVisible(False)
        self.curve_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.curve_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.curve_table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.curve_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.curve_table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        cl.addWidget(self.curve_table)
        root.addWidget(gb_curve)

        gb_rpm = QGroupBox("Beobachtete Drehzahlen pro Level")
        rl = QVBoxLayout(gb_rpm)
        hint = QLabel("Werte werden im Daemon gesammelt (auch ohne GUI). "
                      "RPM-zu-Level-Zuordnung ist nicht fest in der Firmware "
                      "definiert und kann variieren.")
        hint.setWordWrap(True)
        rl.addWidget(hint)
        self.rpm_enabled_chk = QCheckBox("Drehzahlen pro Level beobachten")
        self.rpm_enabled_chk.setChecked(True)
        self.rpm_enabled_chk.toggled.connect(self._on_rpm_enabled_toggled)
        rl.addWidget(self.rpm_enabled_chk)
        self.rpm_table = QTableWidget(0, 4)
        self.rpm_table.setHorizontalHeaderLabels(["Level", "RPM (zuletzt)", "min / max", "n"])
        self.rpm_table.verticalHeader().setVisible(False)
        self.rpm_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.rpm_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.rpm_table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.rpm_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.rpm_table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.rpm_visible_rows = 5
        rl.addWidget(self.rpm_table)
        root.addWidget(gb_rpm)

        row = QHBoxLayout()
        self.reset_rpm_btn = QPushButton("RPM-Statistik zurücksetzen")
        self.reset_rpm_btn.clicked.connect(self._reset_rpm_stats)
        self.refresh_btn = QPushButton("Aktualisieren")
        self.refresh_btn.clicked.connect(self.refresh)
        row.addWidget(self.reset_rpm_btn)
        row.addStretch(1)
        row.addWidget(self.refresh_btn)
        root.addLayout(row)

    @staticmethod
    def _autosize_table(t: QTableWidget) -> None:
        h = t.horizontalHeader().height()
        for i in range(t.rowCount()):
            h += t.rowHeight(i)
        h += 2 * t.frameWidth()
        t.setFixedHeight(h)

    def _autosize_rpm_table(self) -> None:
        t = self.rpm_table
        h = t.horizontalHeader().height() + 2 * t.frameWidth()
        if t.rowCount() == 0:
            t.setFixedHeight(h)
            return
        row_h = t.rowHeight(0)
        rows = min(t.rowCount(), self.rpm_visible_rows)
        t.setFixedHeight(h + rows * row_h)

    def _on_rpm_enabled_toggled(self, checked: bool) -> None:
        # Daemon-Call nur, wenn das vom Benutzer kommt — beim Sync aus
        # refresh() blockieren wir Signale, damit kein Echo entsteht.
        try:
            self._client.set_rpm_stats_enabled(bool(checked))
        except Exception:
            pass
        self.rpm_table.setEnabled(checked)
        self.reset_rpm_btn.setEnabled(checked)

    def _reset_rpm_stats(self) -> None:
        if QMessageBox.question(
                self, "RPM-Statistik zurücksetzen",
                "Alle beobachteten Drehzahlen unwiderruflich löschen?"
                ) != QMessageBox.StandardButton.Yes:
            return
        try:
            self._client.reset_rpm_stats()
        except Exception:
            pass
        self.refresh()

    def refresh(self) -> None:
        mode = self._get("Mode")
        curve = self._get("Curve") or []
        self.mode_lbl.setText(format_mode_label(str(mode) if mode else "—", curve))
        self._set_label(self.level_lbl, self._get("CurrentLevel"))
        self.fan_rpm_lbl.setText(self._format_fan_rpm(self._get("Fans")))
        fs = self._get("FailsafeTemp")
        self.failsafe_lbl.setText(f"{float(fs):.1f} °C" if fs is not None else "—")
        bg = self._get("BootGraceRemaining")
        try:
            bgf = float(bg) if bg is not None else 0.0
        except (TypeError, ValueError):
            bgf = 0.0
        self.boot_grace_lbl.setText(f"noch {bgf:.0f} s (auto)" if bgf > 0 else "—")
        daemon_v = self._get("DaemonVersion")
        if daemon_v and str(daemon_v) == GUI_VERSION:
            self.version_lbl.setText(GUI_VERSION)
        elif daemon_v:
            self.version_lbl.setText(f"GUI {GUI_VERSION} / Daemon {daemon_v}")
        else:
            self.version_lbl.setText(f"GUI {GUI_VERSION} / Daemon —")

        sensors = self._get("CurveSensors") or []
        self.sensors_lbl.setText("Sensoren: " + (", ".join(sensors) if sensors else "—"))

        rows = _fmt_curve(curve)
        self.curve_table.setRowCount(len(rows))
        for i, (t, l) in enumerate(rows):
            it_t = QTableWidgetItem(t)
            it_l = QTableWidgetItem(l)
            it_t.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            it_l.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.curve_table.setItem(i, 0, it_t)
            self.curve_table.setItem(i, 1, it_l)
        self._autosize_table(self.curve_table)

        enabled = self._get("RpmStatsEnabled")
        if enabled is not None:
            want = bool(enabled)
            if self.rpm_enabled_chk.isChecked() != want:
                self.rpm_enabled_chk.blockSignals(True)
                self.rpm_enabled_chk.setChecked(want)
                self.rpm_enabled_chk.blockSignals(False)
            self.rpm_table.setEnabled(want)
            self.reset_rpm_btn.setEnabled(want)
        self._refresh_rpm_table()

    def _refresh_rpm_table(self) -> None:
        stats = self._get("LevelRpmStats") or {}
        rows = rpm_rows(dict(stats))
        self.rpm_table.setRowCount(len(rows))
        for i, cells in enumerate(rows):
            for j, val in enumerate(cells):
                item = QTableWidgetItem(val)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.rpm_table.setItem(i, j, item)
        self._autosize_rpm_table()

    def _get(self, name: str) -> Any:
        try:
            return self._client.get(name)
        except Exception:
            return None

    @staticmethod
    def _set_label(lbl: QLabel, value: Any) -> None:
        lbl.setText(str(value) if value not in (None, "") else "—")

    @staticmethod
    def _format_fan_rpm(fans: Any) -> str:
        if not fans:
            return "—"
        rpms: list[str] = []
        for entry in fans:
            try:
                rpm = int(entry[0])
            except (TypeError, ValueError, IndexError):
                continue
            rpms.append(f"{rpm} RPM")
        return " / ".join(rpms) if rpms else "—"
