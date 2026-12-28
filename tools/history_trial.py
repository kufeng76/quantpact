"""Run a local, disposable writing trial. No production writes or provider routes."""

import argparse
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from editorial_trial import trial, trial_source

if __name__ == "__main__":
    import uvicorn

    p = argparse.ArgumentParser()
    p.add_argument("version", choices=["14", "15"])
    version = p.parse_args().version
    if version == "14":
        sys.path.insert(0, str(trial_source(version)))
    from quantpact import market

    with TemporaryDirectory() as d:
        uvicorn.run(
            trial(market.ROOT.parent / "editorial-review-15", Path(d)),
            host="127.0.0.1",
            port=18900 + int(version),
            access_log=False,
        )
