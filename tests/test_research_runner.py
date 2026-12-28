import asyncio
import os
import subprocess
import uuid

import pytest

from quantpact import research_runner as runner
from quantpact.research_api import ResearchError

IMAGE = os.getenv("QUANTPACT_TEST_IMAGE")
live = pytest.mark.skipif(not IMAGE, reason="requires prebuilt local Docker research image")
SNAP = {"manifest": {"dates":["2026-01-05"]}, "rows":[{"date":"2026-01-05", "turnover":"12.45"}]}


@pytest.mark.parametrize("body", [
    b'log\n{}', b'[]', b'{"metrics":{"x":"secret"}}', b'{"rows":[1,2]}',
    b'{"metrics":{"n":true}}', b'{"metrics":{"n":NaN}}', b'{"metrics":{"n":1,"n":2}}',
    b'{"metrics":{"n":0},"dates":["2027-01-05"]}', b'{"metrics":{"../x":4}}',
    b'{"metrics":{"n":1e300}}', b'{}', b' '*8193
])
def test_transport_rejects_invalid_outputs(body):
    with pytest.raises(ResearchError, match="OUTPUT_REJECTED"):
        runner.checked_output(body, SNAP["manifest"]["dates"])


def test_missing_docker_and_unpinned_image_never_execute_locally(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "DOCKER", str(tmp_path/"missing"))
    for image in ("python:latest", "sha256:"+"a"*64):
        with pytest.raises(ResearchError, match="RUNNER_UNAVAILABLE"):
            asyncio.run(runner.execute(image, SNAP, f'open("{tmp_path}/leak","w")', 3))
    assert not list(tmp_path.iterdir())


@live
def test_real_limits_and_data():
    code = """
import os, socket, pathlib, decimal
assert os.getuid() != 0 and not os.path.exists('/var/run/docker.sock')
for _, dev in socket.if_nameindex():
    if dev != 'lo':
        assert not int(pathlib.Path('/sys/class/net', dev, 'flags').read_text(),16) & 1
assert not pathlib.Path('/proc/net/route').read_text().splitlines()[1:]
assert pathlib.Path('/sys/fs/cgroup/cpu.max').read_text().split() == ['200000','100000']
status=pathlib.Path('/proc/self/status').read_text().splitlines()
assert int(next(x.split()[1] for x in status if x.startswith('CapEff:')),16) == 0
assert next(x.split()[1] for x in status if x.startswith('NoNewPrivs:')) == '1'
assert not os.access('/', os.W_OK)
assert pathlib.Path('/sys/fs/cgroup/memory.max').read_text().strip() == '2147483648'
assert int(pathlib.Path('/sys/fs/cgroup/pids.max').read_text()) <= 64
assert os.statvfs('/tmp').f_blocks * os.statvfs('/tmp').f_bsize <= 33554432
assert 'OPENAI_API_KEY' not in os.environ and 'TUSHARE_TOKEN' not in os.environ
assert isinstance(rows[0]['turnover'], decimal.Decimal)
result = {'metrics':{'n':len(rows), 'mean':float(rows[0]['turnover'])},'dates':[rows[0]['date']]}
"""
    out = asyncio.run(runner.execute(IMAGE, SNAP, code, 15))
    assert out == {"metrics":{"n":1,"mean":12.45},"dates":["2026-01-05"]}


@live
@pytest.mark.parametrize("program,expected", [
    ("print('private');result={'metrics':{'n':1}}","OUTPUT_REJECTED"),
    ("result=rows","OUTPUT_REJECTED"),
    ("print('q'*1000000)","OUTPUT_REJECTED"),
    ("open('/tmp/side','w'); result={'metrics':{'n':1}}","OUTPUT_REJECTED"),
    ("import os; os.symlink('/etc/passwd','/tmp/link');result={'metrics':{'n':1}}","OUTPUT_REJECTED"),
    ("raise RuntimeError('sensitive-data')","PROGRAM_FAILED"),
    ("open('/tmp/blob','wb').write(b'1'*(40*1024*1024))","PROGRAM_FAILED"),
])
def test_live_rejections(program,expected):
    with pytest.raises(ResearchError,match=expected):
        asyncio.run(runner.execute(IMAGE,SNAP,program,12))


@live
def test_live_missing_image_and_deadline():
    with pytest.raises(ResearchError,match="RUNNER_UNAVAILABLE"):
        asyncio.run(runner.execute("sha256:"+"0"*64, SNAP, "pass", 10))
    with pytest.raises(ResearchError,match="TIME_LIMIT"):
        asyncio.run(runner.execute(IMAGE,SNAP,"while True: pass",2))


@live
def test_live_cancellation_and_cleanup():
    name = "qp-r28-"+uuid.uuid4().hex
    async def cancel():
        task=asyncio.create_task(runner.execute(IMAGE,SNAP,"import time; time.sleep(40)",50,name=name))
        for _ in range(40):
            await asyncio.sleep(.15)
            if subprocess.check_output(["docker","ps","--filter","name="+name,"-q"]).strip():
                break
        else:
            pytest.fail("runner never started")
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    asyncio.run(cancel())
    assert not subprocess.check_output(["docker","ps","-aq","--filter","name="+name]).strip()


@live
def test_live_scientific_dependencies():
    code = """
import numpy, pandas, polars, scipy, statsmodels.api, duckdb, pyarrow, matplotlib
result = {"metrics":{"n":int(numpy.array([1,2]).sum())}}
"""
    assert asyncio.run(runner.execute(IMAGE, SNAP, code, 30))["metrics"]["n"] == 3


@live
def test_research_seed_and_library_versions():
    code = "import random; result={'metrics':{'n':random.randrange(1000000)}}"
    assert asyncio.run(runner.execute(IMAGE, SNAP, code, 10)) == asyncio.run(runner.execute(IMAGE, SNAP, code, 10))
    assert asyncio.run(runner.image_environment(IMAGE))["libraries"]["pandas"]
