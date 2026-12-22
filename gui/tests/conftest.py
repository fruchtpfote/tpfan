from __future__ import annotations
import os

import pytest

# Ist zusätzlich PySide6 installiert, wählen pytest-qt und pyqtgraph sonst
# das falsche Binding (pytest-qt: siehe qt_api in pyproject.toml).
os.environ["PYQTGRAPH_QT_LIB"] = "PyQt6"
# Tests sollen keine Fenster auf dem Desktop öffnen.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(autouse=True)
def _no_modal_dialogs(monkeypatch):
    """Modale Dialoge blockieren den Testlauf, bis jemand klickt.

    Tests, die eine bestimmte Antwort brauchen, patchen selbst darüber.
    """
    try:
        from PyQt6.QtWidgets import QInputDialog, QMessageBox
    except ImportError:
        return
    ok = QMessageBox.StandardButton.Ok
    for name in ("warning", "critical", "information"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(lambda *a, **k: ok))
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda *a, **k: QMessageBox.StandardButton.No))
    monkeypatch.setattr(QInputDialog, "getText",
                        staticmethod(lambda *a, **k: ("", False)))
