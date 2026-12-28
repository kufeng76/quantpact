"""Recover the exact stable01 readings, including final successful double reviews."""
from pathlib import Path
import json
import runpy
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
base = SimpleNamespace(**runpy.run_path(str(HERE / "planning_replay.py")))
require = base.require
FILE = HERE / "stable01-versions.json"
HEAD = "25cc55765108690e3b54867c1760fad980a8e8a8"
REVISIONS = {'AUTO': [3, 4], 'V2': [1, 2, 3], 'S1': [3, 4, 5, 6], 'M3': [1], 'V1': [1, 2], 'V3': [1], 'V4': [1]}
PASSED = ['AUTO', 'V2', 'S1', 'V1']
INCOMPLETE = {}
PIN = "db81da552d25ad86a4b3823d50f1e9ffe8683462fc5dcb445c070a488f851047"


def extract():
    return base.extract(batch="stable01", head=HEAD, revisions=REVISIONS, incomplete=INCOMPLETE, passed=PASSED)


def materials():
    return base.materials(batch="stable01", file=FILE, pin=PIN, revisions=REVISIONS,
                          incomplete=INCOMPLETE, stable=True, passed=PASSED)


if __name__ == "__main__":
    require(sys.argv[1:] in ([], ["--verify-local"]))
    if "--verify-local" in sys.argv:
        require(extract() == FILE.read_bytes())
    print(json.dumps(base.previous.history.history.analysis(materials()), indent=2))
