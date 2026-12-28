"""Single-pool snapshots. Expose a release only after both groups are checked."""
from contextlib import closing
from dataclasses import dataclass
from hashlib import file_digest, sha256
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from .indicators import DailyEngine
from .inputs import Inputs
from .reconcile import QualityError
from .universe import universe

CALCULATION = "breadth-ma20-v1"


@dataclass(frozen=True)
class Release:
    path: Path
    digest: str


def _write(inputs: Inputs, db: sqlite3.Connection):
    pools = {pool for pool, _, _ in inputs.members}
    if len(pools) != 1:
        raise QualityError("SINGLE_POOL_REQUIRED")
    pool = pools.pop()
    opened = {d for d, state in inputs.calendar.items() if state == "OPEN"}
    if not opened or any(d not in opened or p != pool for d, p in inputs.manifest):
        raise QualityError("CALENDAR_OR_POOL_CONFLICT")
    if any(d not in opened for d, _ in inputs.bars):
        raise QualityError("BAR_OUTSIDE_CALENDAR")
    engine = DailyEngine(inputs, pool)

    db.executescript(Path(__file__).with_name("schema.sql").read_text())
    for d in sorted(opened):
        scope = universe(inputs, d, pool)
        key = d.isoformat(), pool
        n = len(scope.trading)
        batch = inputs.manifest.get((d, pool))
        db.execute("INSERT INTO evidence VALUES (?,?,?,?,?,?)",
                   (*key, scope.version, batch[2] if batch else None,
                    json.dumps(sorted(scope.members)), json.dumps(sorted(scope.trading))))
        try:
            flags = engine.compute(d)
        except QualityError as exc:
            for table in ("market_batch", "trend_batch"):
                db.execute(f"INSERT INTO {table} VALUES (?,?,?,?,?)",
                           (*key, "BLOCKED", n, exc.code))
            continue
        directions = flags.directions
        db.execute("INSERT INTO market_batch VALUES (?,?,?,?,NULL)", (*key, "READY", n))
        state = "READY" if flags.trends is not None else "BLOCKED"
        db.execute("INSERT INTO trend_batch VALUES (?,?,?,?,?)", (*key, state, n, flags.trend_error))
        if flags.trends is not None:
            db.executemany("INSERT INTO trend_flags VALUES (?,?,?,?,?)",
                           [(*key, s, above is not None, above is True)
                            for s, above in flags.trends.items()])
        db.executemany("INSERT INTO market_flags VALUES (?,?,?,?)",
                       [(*key, s, value) for s, value in directions.items()])


def _hash(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def publish(inputs: Inputs, out: Path) -> Release:
    out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".building-", dir=out) as work:
        stage = Path(work)
        path = stage / "snapshot.sqlite"
        with closing(sqlite3.connect(path)) as db, db:
            _write(inputs, db)
            if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise QualityError("SNAPSHOT_INVALID")

        digest = _hash(path)
        metadata = dict(input_digest=inputs.digest, sha256=digest, calculation=CALCULATION)
        record = json.dumps(metadata, sort_keys=True, indent=2) + "\n"
        target = out / sha256(record.encode()).hexdigest()
        info = stage / "release.json"
        info.write_text(record)
        path.chmod(0o444)
        info.chmod(0o444)
        final = target / path.name
        try:
            stage.rename(target)
        except OSError:
            # Repeated or concurrent publication is safe only for an identical release.
            if not target.is_dir():
                raise
            if (target / info.name).read_text() != record or _hash(final) != digest:
                raise QualityError("RELEASE_CONFLICT") from None
        return Release(final, digest)
