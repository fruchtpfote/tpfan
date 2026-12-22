from __future__ import annotations
import subprocess
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "install.sh"

# getent und runuser ersetzen, damit der Test ohne Root in tmp_path arbeitet.
STUBS = '''
getent() { echo "$2:x:1000:1000::$FAKE_HOME:/bin/sh"; }
runuser() { echo "als $2"; shift 3; "$@"; }
'''


def _run(tmp_path: Path, call: str, sudo_user: str | None):
    env = {"PATH": "/usr/bin:/bin", "FAKE_HOME": str(tmp_path)}
    if sudo_user:
        env["SUDO_USER"] = sudo_user
    # '--help' definiert alle Funktionen, ohne etwas zu verändern.
    code = f'source "{SCRIPT}" --help >/dev/null\n{STUBS}\n{call}'
    return subprocess.run(["bash", "-c", code], env=env, check=True,
                          capture_output=True, text=True).stdout


def _user_files(home: Path) -> list[Path]:
    autostart = home / ".config" / "autostart"
    autostart.mkdir(parents=True)
    (autostart / "tpfan-gui.desktop").write_text("x")
    (autostart / "andere.desktop").write_text("x")
    settings = home / ".config" / "tpfan"
    settings.mkdir()
    (settings / "tpfan.conf").write_text("x")
    return [autostart / "tpfan-gui.desktop", settings, autostart / "andere.desktop"]


def test_removes_autostart_and_settings_of_the_sudo_user(tmp_path: Path):
    entry, settings, other = _user_files(tmp_path)
    out = _run(tmp_path, "remove_user_files", "alice")
    assert not entry.exists() and not settings.exists()
    assert other.exists()
    assert "als alice" in out


def test_keeps_files_without_an_invoking_user(tmp_path: Path):
    entry, settings, _ = _user_files(tmp_path)
    for user in (None, "root"):
        _run(tmp_path, "remove_user_files", user)
    assert entry.exists() and settings.exists()


def test_uninstall_includes_the_user_files(tmp_path: Path):
    out = _run(tmp_path, 'require_root() { :; }\nstep() { echo "$2"; }\ndo_uninstall', "alice")
    assert "remove_user_files" in out.split()
