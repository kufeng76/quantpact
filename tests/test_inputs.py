import json
import subprocess
from datetime import date
from decimal import Decimal

import pytest

from quantpact.inputs import load_inputs


def test_capture(sample):
    inputs = load_inputs(sample)
    key = date(2026, 12, 16), "A"
    assert inputs.bars[key] == (Decimal("10.000000000000000001"), Decimal("10"))
    assert inputs.factors[key] == Decimal("1.1")
    assert len(inputs.bars) > 100
    assert len(inputs.digest) == 64
    assert inputs.digest == load_inputs(sample).digest
    path = sample / "manifest.csv"
    path.write_text(path.read_text().replace("v2", "v3"))
    assert inputs.digest != load_inputs(sample).digest


@pytest.mark.parametrize("file,old,new", [
    ("bars", "pre_close", "previous"),
    ("bars", "2026-12-16", "2026-02-30"),
    ("bars", "10.000000000000000001", "NaN"),
    ("bars", "10.000000000000000001", "0"),
    ("factors", ",1.1", ",-1"),
    ("factors", ",1.1", ",Infinity"),
    ("manifest", "READY,5", "READY,-1"),
    ("sessions", "TRADE", "UNKNOWN"),
    ("members", "2026-11-01", "2027-01-01"),
    ("calendar", "OPEN", "MAYBE"),
])
def test_reject_bad_cells(sample, file, old, new):
    path = sample / (file + ".csv")
    assert old in path.read_text()
    path.write_text(path.read_text().replace(old, new, 1))
    with pytest.raises(ValueError, match=file):
        load_inputs(sample)


@pytest.mark.parametrize("file", ["members", "calendar", "sessions", "bars", "factors", "manifest"])
def test_reject_duplicate_key(sample, file):
    path = sample / (file + ".csv")
    path.write_text(path.read_text() + path.read_text().splitlines()[1] + "\n")
    with pytest.raises(ValueError, match=file):
        load_inputs(sample)


def test_cli_ingest(sample):
    report = json.loads(subprocess.check_output(["quantpact", "ingest", str(sample)]))
    assert report["digest"] == load_inputs(sample).digest
    assert report["rows"]["bars"] > 100
