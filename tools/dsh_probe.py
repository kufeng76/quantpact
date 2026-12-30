"""Exercise installed DSH against a loopback scripted provider and synthetic market.

The provider asks for each tool without doing inference. The separate local-model
run evaluates the actual research narrative. No profile in the user's home is used.
"""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import subprocess
import sys
from threading import Thread

import yaml

from quantpact import research_api
from tools.benchmark_research import build_batch, freeze

PREFIX = "mcp__quantpact__"


def exercise_profile(cli: Path, base: Path):
    home = base / "home"
    work = base / "task"
    home.mkdir()
    work.mkdir()
    env = {
        "HOME": str(home),
        "DSH_HOME": str(home / ".dsh"),
        "TMPDIR": str(base),
        "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
        "LANG": "en_US.UTF-8",
        "QP_PROBE": "loopback-only",
    }

    def dsh(*args):
        result = subprocess.run([cli, *args], env=env, cwd=work, timeout=90,
                                text=True, capture_output=True)
        assert result.returncode == 0, result.stderr[-500:]
        return result.stdout

    bundle = base / "QuantPact"
    builder = Path(__file__).with_name("build_dsh_plugin.py")
    subprocess.run([sys.executable, builder, bundle], check=True)
    market = home / ".local/share/quantpact/market"
    market.mkdir(mode=0o700, parents=True)
    batch = build_batch(market)
    freeze(market, batch)
    query = dict(as_of=max(batch["days"]), batch_digest=batch["digest"])
    calls = [("skill", {"name": "daily-review"}), (PREFIX + "get_data_status", {})]
    calls.extend((PREFIX + name, query) for name in research_api.QUERIES)
    catalog = sorted([name for name, _ in calls[1:]] +
                     [PREFIX + name for name in ("read_research_memory", "plan_research", "describe_dataset", "prepare_dataset", "run_research",
                                                  "verify_research", "generate_research_report")])
    seen = []

    class Provider(BaseHTTPRequestHandler):
        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            delta = {"role": "assistant", "content": "OK"}
            finish = "stop"
            if request.get("tools"):
                tools = sorted(t["function"]["name"] for t in request["tools"]
                               if t["function"]["name"].startswith(PREFIX))
                seen.append(tools)
                index = len(seen) - 1
                if tools and index < len(calls):
                    name, args = calls[index]
                    delta = {"role": "assistant", "tool_calls": [{
                        "index": 0, "id": f"call_{index}", "type": "function",
                        "function": {"name": name, "arguments": json.dumps(args)},
                    }]}
                    finish = "tool_calls"
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for part, reason in ((delta, None), ({}, finish)):
                event = dict(id="probe", object="chat.completion.chunk", created=1, model="probe",
                             choices=[dict(index=0, delta=part, finish_reason=reason)])
                self.wfile.write(("data: " + json.dumps(event) + "\n\n").encode())
            self.wfile.write(b"data: [DONE]\n\n")

    with HTTPServer(("127.0.0.1", 0), Provider) as server:
        patch = base / "probe.yml"
        provider = dict(api="openai-completions", apiKeyEnv="QP_PROBE",
                        baseURL=f"http://127.0.0.1:{server.server_port}/v1",
                        models=[dict(id="probe", name="Probe", contextWindow=65536)])
        patch.write_text(yaml.safe_dump([
            dict(id="agent-default-model", config=dict(provider="local-probe", model="probe")),
            dict(id="llm-pi-ai", config=dict(providers={"local-probe": provider})),
        ]))
        disabled = base / "disable.yml"
        disabled.write_text(yaml.safe_dump([dict(id="quantpact-" + n, disabled=True)
                                            for n in ("mcp", "skills")]))

        def check(enabled, *extra):
            seen.clear()
            log = dsh("headless", "--patch", patch, *extra, "--json", "--permission-mode",
                      "read-only", "--approval-policy", "never", "Review the synthetic batch.")
            events = [json.loads(line) for line in log.splitlines()]
            assert events[-1]["type"] == "final" and events[-1]["reason"]["kind"] == "completed"
            assert seen == ([catalog] * (len(calls) + 1) if enabled else [[]])
            if enabled:
                replies = [e for e in events if e["type"] == "tool_result"]
                assert len(replies) == len(calls)
                assert 'skill_content name="daily-review"' in replies[0]["result"]
                for (name, _), reply in zip(calls[1:], replies[1:], strict=True):
                    assert reply["status"] == "completed"
                    body = json.loads(reply["result"])
                    assert body["tool"] == name.removeprefix(PREFIX)
                    assert body["as_of"] == query["as_of"]
                    assert body["batch_digest"] == query["batch_digest"]
                    assert "600000.SH" not in reply["result"]

        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            dsh("plugin", "--profile", "headless", "add", bundle)
            check(True)
            check(False, "--patch", disabled)
            check(True)
            dsh("plugin", "--profile", "headless", "remove", "@local/quantpact")
            check(False)
        finally:
            server.shutdown()
            thread.join()
