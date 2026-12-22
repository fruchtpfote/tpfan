from __future__ import annotations
from typing import Any

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QCheckBox, QDoubleSpinBox, QGroupBox, QHBoxLayout,
                              QHeaderView, QLabel, QMessageBox, QPushButton,
                              QTableWidget, QTableWidgetItem, QVBoxLayout,
                              QWidget)

from .curve_editor import level_label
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


class MorePage(QWidget):
    """Failsafe-Schwelle, RPM-Statistik und Angaben zum Programm."""

    failsafeRequested = pyqtSignal(float)

    def __init__(self, client, parent=None):
        super().__init__(parent)
        self._client = client

        root = QVBoxLayout(self)

        gb_fs = QGroupBox("Failsafe")
        fl = QHBoxLayout(gb_fs)
        fl.addWidget(QLabel("Ab dieser Temperatur läuft der Lüfter maximal:"))
        self.failsafe_spin = QDoubleSpinBox()
        self.failsafe_spin.setRange(40.0, 110.0)
        self.failsafe_spin.setDecimals(1)
        self.failsafe_spin.setSuffix(" °C")
        self.failsafe_spin.setValue(95.0)
        self._last_failsafe = 95.0
        self.failsafe_spin.editingFinished.connect(self._on_failsafe_finished)
        fl.addWidget(self.failsafe_spin)
        fl.addStretch(1)
        root.addWidget(gb_fs)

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
        row.addWidget(self.reset_rpm_btn)
        row.addStretch(1)
        root.addLayout(row)

        gb_info = QGroupBox("Info")
        il = QVBoxLayout(gb_info)
        self.version_lbl = QLabel("—")
        il.addWidget(self.version_lbl)
        for text in ("made by Matthias Gruß with Claude Code by Anthropic",
                     "Lizenz: GPLv3 oder neuer",
                     "Kontakt: matthiasgruss@posteo.de"):
            il.addWidget(QLabel(text))
        for lbl in gb_info.findChildren(QLabel):
            lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        root.addWidget(gb_info)
        root.addStretch(1)

    def _on_failsafe_finished(self) -> None:
        v = self.failsafe_spin.value()
        if v != self._last_failsafe:
            self._last_failsafe = v
            self.failsafeRequested.emit(v)

    def set_failsafe(self, temp: float) -> None:
        # Eine laufende Eingabe nicht überschreiben.
        if self.failsafe_spin.hasFocus() and self.failsafe_spin.value() != self._last_failsafe:
            return
        self.failsafe_spin.setValue(temp)
        self._last_failsafe = self.failsafe_spin.value()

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
        daemon_v = self._get("DaemonVersion")
        if daemon_v and str(daemon_v) == GUI_VERSION:
            self.version_lbl.setText(f"Version {GUI_VERSION}")
        else:
            self.version_lbl.setText(
                f"Version: GUI {GUI_VERSION} / Daemon {daemon_v or '—'}")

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
            for j, val in enumerate((level_label(cells[0]), *cells[1:])):
                item = QTableWidgetItem(val)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.rpm_table.setItem(i, j, item)
        self._autosize_rpm_table()

    def _get(self, name: str) -> Any:
        try:
            return self._client.get(name)
        except Exception:
            return None
