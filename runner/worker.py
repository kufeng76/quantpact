"""Container entry point. The host independently validates every byte returned."""
from decimal import Decimal
import json
import os
import random
import sys


def main():
    payload = json.load(sys.stdin)
    rows = payload["rows"]
    for row in rows:
        for key in ("close", "pre_close", "amount", "turnover"):
            if key in row:
                row[key] = Decimal(row[key])
    random.seed(28)
    scope = {"rows": rows, "__name__": "__main__"}
    try:
        exec(compile(payload["code"], "analysis.py", "exec"), scope)
    except BaseException:
        return 31
    try:
        if os.listdir("/tmp"):
            return 32
        print(json.dumps(scope["result"], allow_nan=False, separators=(",", ":")))
    except BaseException:
        return 32
    return 0


if __name__ == "__main__":
    sys.exit(main())
