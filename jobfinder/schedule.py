"""Run the job search every day with launchd, the scheduler built into macOS.

If the Mac is asleep at the chosen time, launchd runs the search when it wakes up.
"""
import os
import plistlib
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict

LABEL = "io.github.job-finder.daily"


class ScheduleError(Exception):
    pass


def plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def build_plist(at: str, config_path: Path) -> Dict[str, Any]:
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", at)
    if not match or int(match.group(1)) > 23 or int(match.group(2)) > 59:
        raise ScheduleError(f"'{at}' is not a time; use 24-hour HH:MM, such as 09:00")
    log = str(config_path.parent / "data" / "daily.log")
    return {
        "Label": LABEL,
        "ProgramArguments": [sys.executable, "-m", "jobfinder", "run", "--daily", "--config", str(config_path)],
        "WorkingDirectory": str(Path(__file__).resolve().parent.parent),
        "StartCalendarInterval": {"Hour": int(match.group(1)), "Minute": int(match.group(2))},
        "StandardOutPath": log,
        "StandardErrorPath": log,
        "EnvironmentVariables": {"PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"},
    }


def _launchctl(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["launchctl", *args], capture_output=True, text=True)


def turn_on(at: str, config_path: Path) -> None:
    if sys.platform != "darwin":
        raise ScheduleError("the daily run works on macOS only; elsewhere, use cron with 'run --daily'")
    content = build_plist(at, config_path)
    (config_path.parent / "data").mkdir(exist_ok=True)
    turn_off()
    path = plist_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(plistlib.dumps(content))
    result = _launchctl("bootstrap", f"gui/{os.getuid()}", str(path))
    if result.returncode:
        path.unlink()
        raise ScheduleError(f"macOS did not accept the schedule: {result.stderr.strip()}")


def turn_off() -> bool:
    """Returns whether a daily run was set up before."""
    path = plist_path()
    existed = path.exists()
    if existed:
        _launchctl("bootout", f"gui/{os.getuid()}/{LABEL}")
        path.unlink()
    return existed
