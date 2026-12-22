from __future__ import annotations
import shlex
import subprocess
from pathlib import Path


UNIT = Path(__file__).resolve().parents[2] / "packaging" / "tpfan-daemon.service"


def test_exec_stop_post_resets_fan_to_auto(tmp_path: Path):
    # ExecStopPost läuft auch nach SIGKILL, Watchdog-Abbruch und OOM — dann
    # greift der SIGTERM-Handler des Daemons nicht.
    lines = [l for l in UNIT.read_text().splitlines() if l.startswith("ExecStopPost=")]
    assert len(lines) == 1
    argv = shlex.split(lines[0].removeprefix("ExecStopPost=").lstrip("-"))
    fake = tmp_path / "fan"
    argv = [a.replace("/proc/acpi/ibm/fan", str(fake)) for a in argv]
    subprocess.run(argv, check=True)
    assert fake.read_text().strip() == "level auto"
