from __future__ import annotations
from PyQt6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QPushButton,
                              QGridLayout,
                              QDoubleSpinBox, QComboBox, QLabel, QGroupBox)
from PyQt6.QtCore import pyqtSignal


class ModesPanel(QWidget):
    modeRequested = pyqtSignal(str)
    manualLevelRequested = pyqtSignal(str)
    failsafeRequested = pyqtSignal(float)

    def __init__(self, profiles: list[str], parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)

        gb_modes = QGroupBox("Modus")
        ml = QHBoxLayout(gb_modes)
        self.auto_btn   = QPushButton("Auto")
        self.curve_btn  = QPushButton("Kurve")
        self.manual_btn = QPushButton("Manuell")
        self._mode = "auto"
        self._mode_buttons = {"auto": self.auto_btn, "curve": self.curve_btn,
                              "manual": self.manual_btn}
        for name, b in self._mode_buttons.items():
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, n=name: self._on_mode_clicked(n))
            ml.addWidget(b)
        root.addWidget(gb_modes)
        self.active_lbl = QLabel()
        root.addWidget(self.active_lbl)

        gb_man = QGroupBox("Manuelles Level")
        manl = QGridLayout(gb_man)
        self._manual_buttons: list[QPushButton] = []
        for i, lvl in enumerate(["0", "1", "2", "3", "4", "5", "6", "7", "disengaged"]):
            b = QPushButton(lvl)
            b.clicked.connect(lambda _=False, v=lvl: self.manualLevelRequested.emit(v))
            # Zwei Zeilen, damit das Fenster schmal bleiben kann.
            manl.addWidget(b, i // 5, i % 5)
            self._manual_buttons.append(b)
        root.addWidget(gb_man)

        gb_prof = QGroupBox("Profil")
        pl = QHBoxLayout(gb_prof)
        self.profile_combo = QComboBox()
        self.profile_combo.addItems(profiles)
        self.apply_profile_btn = QPushButton("Anwenden")
        self.apply_profile_btn.clicked.connect(self._on_apply_profile)
        pl.addWidget(self.profile_combo); pl.addWidget(self.apply_profile_btn)
        root.addWidget(gb_prof)

        gb_fs = QGroupBox("Failsafe (°C)")
        fl = QHBoxLayout(gb_fs)
        self.failsafe_spin = QDoubleSpinBox()
        self.failsafe_spin.setRange(40.0, 110.0)
        self.failsafe_spin.setDecimals(1)
        self.failsafe_spin.setValue(95.0)
        self._last_failsafe = 95.0
        self.failsafe_spin.editingFinished.connect(self._on_failsafe_finished)
        fl.addWidget(QLabel("Schwelle:")); fl.addWidget(self.failsafe_spin)
        root.addWidget(gb_fs)
        root.addStretch(1)
        self.set_mode_state("auto")

    def _on_failsafe_finished(self) -> None:
        v = self.failsafe_spin.value()
        if v != self._last_failsafe:
            self._last_failsafe = v
            self.failsafeRequested.emit(v)

    def _on_mode_clicked(self, name: str) -> None:
        # Der Klick hat den Button bereits umgeschaltet. Angezeigt wird aber
        # erst, was der Daemon bestätigt hat.
        self.set_mode_state(self._mode)
        self.modeRequested.emit(name)

    def set_mode_state(self, mode: str) -> None:
        self._mode = mode
        for name, b in self._mode_buttons.items():
            b.setChecked(name == mode)
        for b in self._manual_buttons:
            b.setEnabled(mode == "manual")
        if mode.startswith("profile:"):
            profile = mode.split(":", 1)[1]
            self.profile_combo.setCurrentText(profile)
            label = f"Profil {profile}"
        else:
            button = self._mode_buttons.get(mode)
            label = button.text() if button else mode
        self.active_lbl.setText(f"Aktiv: {label}")

    def set_failsafe(self, temp: float) -> None:
        # Eine laufende Eingabe nicht überschreiben.
        if self.failsafe_spin.hasFocus() and self.failsafe_spin.value() != self._last_failsafe:
            return
        self.failsafe_spin.setValue(temp)
        self._last_failsafe = self.failsafe_spin.value()

    def _on_apply_profile(self):
        name = self.profile_combo.currentText()
        if name:
            self.modeRequested.emit(f"profile:{name}")
