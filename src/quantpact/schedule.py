"""Per-user launchd job. Shanghai slot and retry decisions live in watchlist.due."""
import os
from pathlib import Path
import plistlib
import subprocess
import sys

from .watchlist import SLOTS

LABEL = "local.quantpact.watchlist"
AGENT = Path.home() / "Library/LaunchAgents" / (LABEL + ".plist")


def definition():
    return dict(Label=LABEL, ProgramArguments=[
        sys.executable, "-IB", "-c", "from quantpact.cli import main; main()", "quotes-update"],
        RunAtLoad=True, StartInterval=900,
        StartCalendarInterval=[dict(Hour=t//100, Minute=t%100) for t in SLOTS],
        ProcessType="Background", Umask=0o077)


def install():
    AGENT.parent.mkdir(exist_ok=True, parents=True)
    job = definition()
    if AGENT.exists():
        if AGENT.is_symlink() or plistlib.loads(AGENT.read_bytes()) != job:
            raise ValueError("已有不同的同名任务，请先核对，未覆盖")
    else:
        with os.fdopen(os.open(AGENT, os.O_WRONLY | os.O_EXCL | os.O_CREAT, 0o600), "wb") as out:
            plistlib.dump(job, out)
    domain = f"gui/{os.getuid()}"
    if subprocess.run(["launchctl", "print", domain + "/" + LABEL], capture_output=True).returncode:
        subprocess.run(["launchctl", "bootstrap", domain, str(AGENT)], check=True)
