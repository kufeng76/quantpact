"""Offline contract tests. Only the controller end of a Unix socketpair is simulated."""
import json
import socket
import sqlite3
import sys

import pytest
from quality_support import COMMON, MODEL, dispatch, scripted

LEGACY = "talkweb:DeepSeek-V4.1-Flash-1214-10-std"


def test_explicit_host_entry_required():
    import subprocess
    result = subprocess.run([sys.executable, "evaluations/r29/quality.py", *COMMON],
                            capture_output=True, text=True)
    assert result.returncode == 2 and "--dispatch-fd" in result.stderr


def test_real_trial_and_read_only_score(workspace, capsys):
    from evaluations.r29 import quality

    code, requests = dispatch(scripted, "V1")
    assert code == 0
    assert [r["stage"] for r in requests] == ["copy", "critique"]
    assert len({r["id"] for r in requests}) == 2
    for r in requests:
        assert set(r) == {"id", "stage", "prompt", "model"} and r["model"] == MODEL and r["prompt"]
    folder = workspace/"normal/V1"
    row = json.loads((folder/"result.json").read_text())
    assert row["status"] == "pass" and row["state"] == "ready"
    assert row["engine"]["model"] == MODEL and row["calls"][1]["usage"] == {"input":11,"output":42}
    assert row["budget"]["model_left"] == 1
    assert all(call["model"] == MODEL for call in row["calls"])
    assert "合成演练" in (folder/"preview.html").read_text()
    assert dispatch(scripted, "V1") == (0, [])
    capsys.readouterr()
    assert quality.main([*COMMON, "--score"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert (report["size"], report["successes"], report["missing"]) == (20, 1, 19)
    assert report["p90"] is None and not report["automatic"] and not report["passed"]
    (folder/"preview.html").write_text("合成演练")
    assert quality.main([*COMMON, "--score"]) == 2
    assert dispatch(scripted, "V2") == (2, [])


@pytest.mark.parametrize("change,reason", [
    ({"model":LEGACY}, "route"), ({"model":"other"}, "route"), ({"id":"old"}, "route"),
    ({"error":"unavailable"}, "network"),
    ({"text":"```json\n{}\n```"}, "invalid"), ({"text":"[]"}, "invalid"),
    ({"text":'{"x":NaN}'}, "invalid"), ({"text":'{"x":"'+"😀"*16000+'"}'}, "invalid"),
    ({"usage":{"input":True}}, "invalid"),
])
def test_response_contract_and_retained_failure(workspace, capsys, change, reason):
    def reply(request):
        if "error" in change:
            return change
        return dict(id=request["id"], model=MODEL, text='{"value":"secret synthetic response"}') | change
    code, requests = dispatch(reply, "V1")
    assert code == 1 and len(requests) == 1
    path = workspace/"normal/V1/result.json"
    before = path.read_text()
    row = json.loads(before)
    assert row["status"] == "failed" and row["calls"][0]["failure"] == reason
    assert dispatch(scripted, "V1") == (1, [])
    assert path.read_text() == before
    assert "secret synthetic response" not in before + str(capsys.readouterr())
    path.write_text(json.dumps(row | {"seconds":0}))
    assert dispatch(scripted, "V2") == (2, [])
    assert not (workspace/"normal/V2").exists()


def test_resume_binds_repository_route_and_input(workspace, monkeypatch):
    from evaluations.r29 import quality

    def unavailable(request):
        return {"error":"unavailable"}

    assert dispatch(unavailable, "V1")[0] == 1
    assert dispatch(unavailable, "V2")[0] == 1
    assert dispatch(unavailable, "V3", args=COMMON[:-1]+["other"]) == (2, [])
    with monkeypatch.context() as m:
        m.setattr(quality, "head", lambda: "2"*40)
        assert dispatch(unavailable, "V3") == (2, [])
    with monkeypatch.context() as m:
        m.setitem(quality.run.PLAN["normal"][0], "cash", [888])
        assert dispatch(unavailable, "V3") == (2, [])
    (workspace/"normal/V1/result.json").unlink()
    assert dispatch(unavailable, "V3") == (2, [])


def test_refuse_unisolated_or_untrusted_run(workspace, monkeypatch):
    from evaluations.r29 import quality

    for key, value in [("OPENAI_API_KEY","x"), ("HOME","/"), ("QUANTPACT_DAILY_ROOT","x")]:
        with monkeypatch.context() as m:
            m.setenv(key, value)
            assert dispatch(scripted, "V1") == (2, [])
    assert dispatch(scripted, "V1", args=["--run", "../bad", "--model", MODEL]) == (2, [])
    assert dispatch(scripted, "V1", "V1") == (2, [])
    assert dispatch(scripted, "NO") == (2, [])
    assert quality.main([*COMMON, "--dispatch-fd", "0"]) == 2
    with monkeypatch.context() as m:
        m.chdir(workspace.parents[2])
        assert dispatch(scripted, "V1") == (2, [])
    assert not workspace.exists()


def test_drift_during_trial_cannot_leave_a_passing_record(workspace, monkeypatch):
    from evaluations.r29 import quality

    def changed(request):
        monkeypatch.setattr(quality, "head", lambda: "2"*40)
        return scripted(request)

    code, requests = dispatch(changed, "V1", "V2")
    assert code == 2 and len(requests) == 1
    row = json.loads((workspace/"normal/V1/result.json").read_text())
    assert row["status"] == "failed" and row["critical"]
    assert not (workspace/"normal/V2").exists()


def test_metadata_is_local_scrubbed_and_bound(workspace):
    host = workspace.parents[2]/"q29e/host.json"
    host.write_text(json.dumps(dict(model=MODEL, token="x")))
    assert dispatch(scripted, "V1") == (2, [])
    host.write_text(json.dumps(dict(model=MODEL, version="0.3.0-rc.5")))
    assert dispatch(lambda _: {"error":"unavailable"}, "V1")[0] == 1
    host.write_text(json.dumps(dict(model=MODEL, version="0.3.0-rc.6")))
    assert dispatch(scripted, "V2") == (2, [])
    host.unlink()
    host.symlink_to(workspace/"normal/V1/result.json")
    assert dispatch(scripted, "V2") == (2, [])


def test_interrupted_case_is_never_reopened(workspace, monkeypatch, capsys):
    from evaluations.r29 import quality

    def interrupted(*args, **kwargs):
        raise KeyboardInterrupt

    with monkeypatch.context() as m:
        m.setattr(quality.run, "trial", interrupted)
        with pytest.raises(KeyboardInterrupt):
            dispatch(scripted, "V1")
    assert dispatch(scripted, "V1") == (1, [])
    assert dispatch(lambda _: {"error":"unavailable"}, "V2")[0] == 1
    capsys.readouterr()
    assert quality.main(["--run", "sample", "--score"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["missing"] == 19 and report["successes"] == 0


def test_expired_dispatch_does_not_send():
    from evaluations.r29 import quality

    left, right = socket.socketpair()
    with left, right:
        with pytest.raises(TimeoutError):
            quality.Controller(left, {}).complete(dict(stage="copy", prompt="synthetic", expires_ms=1),
                                                 dict(stage="copy"))
        right.setblocking(False)
        with pytest.raises(BlockingIOError):
            right.recv(1)


def test_wrong_model_blocks_entire_group(workspace, capsys):
    from evaluations.r29 import quality

    def wrong(request):
        return {"id":request["id"], "model":"elsewhere", "text":"{}"}

    assert dispatch(wrong, "V1")[0] == 1
    capsys.readouterr()
    assert quality.main(["--run", "sample", "--score"]) == 1
    assert json.loads(capsys.readouterr().out)["critical"]


def test_duplicate_cli_values_cannot_smuggle_data_into_ledger(workspace):
    assert dispatch(scripted, "V1", args=["--model", "outside", *COMMON]) == (2, [])
    assert not workspace.exists()


@pytest.mark.parametrize("fault,reason", [
    ("model", "route"), ("id", "route"), ("disconnect", "network"), ("partial", "network"), ("late", "timeout"),
])
def test_lost_channel_stops_before_next_reservation(workspace, monkeypatch, fault, reason):
    if fault == "late":
        # Leave the first response queued, as if received just after the timeout.
        recv = socket.socket.recv

        def timed_out(sock, size):
            recv(sock, size, socket.MSG_PEEK)
            monkeypatch.setattr(socket.socket, "recv", recv)
            raise TimeoutError

        monkeypatch.setattr(socket.socket, "recv", timed_out)

    def reply(request):
        if fault == "disconnect":
            return b""
        if fault == "partial":
            return b'{"id":'
        if fault == "late":
            return dict(id=request["id"], model=MODEL, text="{}")
        return dict(id=request["id"], model=MODEL, text="{}") | {fault:"mismatch"}

    status, requests = dispatch(reply, "V1", "V2")
    assert status == 1 and len(requests) == 1
    first = workspace/"normal/V1/result.json"
    before = first.read_bytes()
    row = json.loads(before)
    assert row["status"] == "failed" and row["calls"][0]["failure"] == reason
    assert not (workspace/"normal/V2").exists()
    status, requests = dispatch(lambda _: {"error":"unavailable"}, "V2", "V3")
    assert status == 1 and len(requests) == 2
    assert first.read_bytes() == before
    assert (workspace/"normal/V2/result.json").is_file()


def redraft_result(workspace, prior):
    revised = "两边都列出的名字有哪些？"
    reviews = []

    def reply(request):
        stage = request["stage"]
        if stage == "repair":
            payload = dict(changes=dict(title="成交额能说明什么"))
        else:
            payload = json.loads(scripted(request)["text"])
        if stage == "copy" and prior:
            payload["title"] = "有3次"
        if stage == "critique":
            reviews.append(payload["copy_digest"])
            if len(reviews) == 1:
                payload.update(objections=[dict(block_id="observation", sentence=1, code="unsupported")],
                               edits=[dict(slot="lead", quote="把名单摊开，图里的数字是怎么算出来的？", replacement=revised)])
        return dict(id=request["id"], model=MODEL, text=json.dumps(payload))

    code, requests = dispatch(reply, "V1")
    assert code == 0
    assert [r["stage"] for r in requests] == ["copy"] + ["repair"]*prior + ["critique", "critique"]
    assert revised in requests[-1]["prompt"] and len(set(reviews)) == 2
    folder = workspace/"normal/V1"
    data = (folder/"result.json").read_text()
    assert revised not in data and "把名单摊开" not in data
    return folder, json.loads(data), reviews


def test_replay_keeps_the_first_review_layout_through_both_repairs(workspace, monkeypatch, capsys):
    from evaluations.r29 import quality
    from quantpact import daily_composition as writing

    with monkeypatch.context() as earlier:
        earlier.setattr(writing, "_panels", lambda e, source=None: writing._original_panels(e))
        folder, row, _ = redraft_result(workspace, prior=1)
        capsys.readouterr()
        assert quality.main([*COMMON, "--score"]) == 1
        expected = capsys.readouterr().out
    assert quality.main([*COMMON, "--score"]) == 1
    assert capsys.readouterr().out == expected

    # A valid new-layout article cannot replace the old second review, even
    # when its local checkpoint hash has been recomputed.
    database = folder/".local/share/quantpact/daily/jobs.sqlite3"
    with sqlite3.connect(database) as db:
        def record(stage):
            return json.loads(db.execute("SELECT output FROM steps WHERE request=?", (stage,)).fetchone()[0])
        edit = record("edit")
        evidence = quality.Evidence.model_validate_json(json.dumps(record("research")["evidence"]))
        article = writing.compose(evidence, writing.editorial_outline(evidence), writing.parse_prose(edit["prose"]))
        assert edit["article"] != article.model_dump(mode="json")
        raw = json.dumps(edit | dict(article=article.model_dump(mode="json")))
        db.execute("UPDATE steps SET output=?,output_hash=? WHERE request='edit'",
                   (raw, quality.score.digest(raw.encode())))
    with pytest.raises(ValueError):
        quality.validate_redraft(folder, row)


@pytest.mark.parametrize("prior", [0, 1])
def test_recritique_requires_a_charged_bound_revision(workspace, prior):
    from evaluations.r29 import quality

    folder, row, reviews = redraft_result(workspace, prior)
    assert row["edit_format"] == "sentence"
    assert row["status"] == "pass" and row["revision"] == 2+prior and row["repairs"] == 1+prior
    assert row["budget"]["model_left"] == 0 and row["budget"]["repairs_left"] == 1-prior
    first, last = row["calls"][-2:]
    assert [first["copy_digest"], last["copy_digest"]] == reviews
    assert [first["objections"], last["objections"]] == [1, 0]
    assert [first["revision"], last["revision"]] == [1+prior, 2+prior]
    assert quality.main([*COMMON, "--score"]) == 1
    for key, value in (("copy_digest", first["copy_digest"]), ("objections", 1), ("revision", 1+prior),
                       ("receipt", first["receipt"]), ("id", first["id"])):
        with pytest.raises(ValueError):
            quality.validate_redraft(folder, row | {"calls": [*row["calls"][:-1], last | {key: value}]})
    with pytest.raises(ValueError):
        quality.validate_redraft(folder, row | {"budget": row["budget"] | {"repairs_left": 2}})
    # Keep row and ledger hashes intact. No re-review can be credited without its local job evidence.
    (folder/".local/share/quantpact/daily/jobs.sqlite3").unlink()
    assert quality.main([*COMMON, "--score"]) == 2


@pytest.mark.parametrize("prior,stage,fault", [
    (0, "copy", "model"), (1, "copy", "model"), (1, "repair", "model"),
    (1, "copy", "missing"), (1, "copy", "input_hash"), (1, "copy", "output_hash"),
    (1, "copy", "feedback"), (1, "copy", "unrelated"),
])
def test_recritique_reads_the_entire_authoring_chain(workspace, prior, stage, fault):
    from evaluations.r29 import quality

    folder, _, _ = redraft_result(workspace, prior)
    with sqlite3.connect(folder/".local/share/quantpact/daily/jobs.sqlite3") as db:
        if fault == "missing":
            db.execute("UPDATE steps SET output=NULL,output_hash=NULL WHERE request='copy'")
        elif fault in {"input_hash", "output_hash"}:
            db.execute(f"UPDATE steps SET {fault}='changed' WHERE request='copy'")
        else:
            column = "input" if fault == "model" else "output"
            data = json.loads(db.execute(f"SELECT {column} FROM steps WHERE request=?", (stage,)).fetchone()[0])
            if fault == "model":
                data["model"] = "different:model"
            elif fault == "unrelated":
                data["working"]["title"] = "完整的标题"
            else:
                data["feedback"] = []
            raw = json.dumps(data)
            db.execute(f"UPDATE steps SET {column}=?,{column}_hash=? WHERE request=?",
                       (raw, quality.score.digest(raw.encode()), stage))
    assert quality.main([*COMMON, "--score"]) == 2


@pytest.mark.parametrize("fault", ["objections", "edits", "nested", "final"])
def test_repeated_model_keys_cannot_erase_dissent(workspace, fault):
    reviews = 0

    def reply(request):
        nonlocal reviews
        response = scripted(request)
        if request["stage"] == "critique":
            reviews += 1
            verdict = json.loads(response["text"])
            verdict["objections"] = [dict(block_id="observation", sentence=1, code="unsupported")]
            if fault == "objections" or reviews == 2:
                response["text"] = json.dumps(verdict)[:-1] + r',"object\u0069ons":[]}'
            else:
                verdict["edits"] = [dict(slot="lead", quote="把名单摊开，图里的数字是怎么算出来的？",
                                         replacement="这里有哪些股票？")]
                text = json.dumps(verdict)
                if fault == "nested":
                    text = text.replace('"slot":', r'"sl\u006ft":"other","slot":')
                if fault == "edits":
                    text = text.replace('"edits":', '"edits":null,"edits":')
                response["text"] = text
        return response

    status, _ = dispatch(reply, "V1")
    row = json.loads((workspace/"normal/V1/result.json").read_text())
    assert status == 1 and row["state"] == "private_only"
    assert reviews == row["revision"] == (2 if fault == "final" else 1)
    assert row["calls"][-1]["failure"] == "invalid"


@pytest.mark.parametrize("repairs,fault", [
    (0, "database"), (0, "review"), (1, "model"), (1, "budget"), (2, "receipt"),
    (2, "feedback"), (2, "scope"),
])
def test_single_review_replays_every_paid_step(workspace, repairs, fault):
    from evaluations.r29 import quality

    remaining = repairs

    def reply(request):
        nonlocal remaining
        if request["stage"] == "repair":
            remaining -= 1
            changes = dict(title="共4次" if remaining else "成交额能说明什么")
            return dict(model=MODEL, id=request["id"], text=json.dumps(dict(changes=changes)))
        response = scripted(request)
        if request["stage"] == "copy" and remaining:
            response["text"] = json.dumps(json.loads(response["text"]) | dict(title="有3次"))
        return response

    status, requests = dispatch(reply, "V1")
    assert status == 0
    assert [r["stage"] for r in requests] == ["copy"] + ["repair"]*repairs + ["critique"]
    assert quality.main([*COMMON, "--score"]) == 1
    database = workspace/"normal/V1/.local/share/quantpact/daily/jobs.sqlite3"
    if fault == "database":
        database.unlink()
    else:
        with sqlite3.connect(database) as db:
            if fault == "review":
                db.execute("DELETE FROM steps WHERE request='critique'")
            elif fault == "budget":
                db.execute("UPDATE steps SET seconds=seconds+1 WHERE request='research'")
            else:
                column = "input" if fault == "model" else "output"
                stage = "critique" if fault in {"model", "receipt"} else "repair"
                row = db.execute(f"SELECT rowid,{column} FROM steps WHERE request=? ORDER BY rev", (stage,)).fetchone()
                data = json.loads(row[1])
                if fault == "scope":
                    data["working"]["lead"] = "这次应该看什么？"
                else:
                    data[fault] = [] if fault == "feedback" else "0"*64
                raw = json.dumps(data)
                db.execute(f"UPDATE steps SET {column}=?,{column}_hash=? WHERE rowid=?",
                           (raw, quality.score.digest(raw.encode()), row[0]))
    assert quality.main([*COMMON, "--score"]) == 2
    assert dispatch(scripted, "V2") == (2, [])


def test_failed_repair_can_repeat_a_scoped_value_before_success(workspace):
    from evaluations.r29 import quality
    attempts = iter(("有3次", "成交额能说明什么"))

    def reply(request):
        if request["stage"] == "repair":
            return dict(model=MODEL, id=request["id"], text=json.dumps(dict(changes=dict(title=next(attempts)))))
        response = scripted(request)
        if request["stage"] == "copy":
            response["text"] = json.dumps(json.loads(response["text"]) | dict(title="有3次"))
        return response

    assert dispatch(reply, "V1")[0] == 0
    assert quality.main([*COMMON, "--score"]) == 1


def test_dispatch_requires_only_current_route_and_independent_metadata(workspace):
    old = workspace.parents[2]/"q29/host.json"
    old.parent.mkdir()
    old.write_text(json.dumps(dict(model=LEGACY, version="0.3.0-rc.5")))
    for flags in (COMMON[:2], COMMON[:-1]+[LEGACY], COMMON[:-1]+["other"]):
        assert dispatch(scripted, "V1", args=flags) == (2, [])
    current = workspace.parents[2]/"q29e/host.json"
    current.unlink()
    assert dispatch(scripted, "V1") == (2, [])
    for data in (dict(model=LEGACY, version="old"), dict(model=MODEL), dict(model="other", version="x")):
        current.write_text(json.dumps(data))
        assert dispatch(scripted, "V1") == (2, [])
    current.write_text('{"model":"elsewhere","model":"'+MODEL+'","version":"x"}')
    assert dispatch(scripted, "V1") == (2, [])
    assert not workspace.exists()


def test_metadata_drift_after_send_invalidates_result(workspace):
    def changed(request):
        (workspace.parents[2]/"q29e/host.json").write_text(json.dumps(dict(model=MODEL, version="changed")))
        return scripted(request)

    code, requests = dispatch(changed, "V1", "V2")
    assert code == 2 and len(requests) == 1
    row = json.loads((workspace/"normal/V1/result.json").read_text())
    assert row["critical"] and row["status"] == "failed" and row["calls"][0]["failure"] == "route"
    assert not (workspace/"normal/V2").exists()


def test_score_checks_recorded_model_even_for_failures(workspace):
    from evaluations.r29 import quality

    assert dispatch(lambda _: {"error":"unavailable"}, "V1", args=COMMON[:2]+["--model="+MODEL])[0] == 1
    assert quality.main([*COMMON, "--score"]) == 1
    assert quality.main([*COMMON[:-1], LEGACY, "--score"]) == 2
    path = workspace/"ledger.jsonl"
    original = path.read_text()
    for bad in (LEGACY, "other"):
        path.write_text(original.replace("--model="+MODEL, "--model="+bad))
        assert quality.main([*COMMON, "--score"]) == 2
        assert dispatch(scripted, "V2") == (2, [])
    path.write_text(original)
    replace_step_model(workspace/"normal/V1", "copy", 1, LEGACY)
    assert quality.main([*COMMON, "--score"]) == 2


def replace_step_model(folder, stage, rev, model):
    from evaluations.r29 import score

    with sqlite3.connect(folder/".local/share/quantpact/daily/jobs.sqlite3") as db:
        raw, = db.execute("SELECT input FROM steps WHERE request=? AND rev=?", (stage, rev)).fetchone()
        raw = json.dumps(json.loads(raw) | {"model": model})
        db.execute("UPDATE steps SET input=?,input_hash=? WHERE request=? AND rev=?",
                   (raw, score.digest(raw.encode()), stage, rev))


def replace_grant_model(folder, model):
    path = folder/".local/share/quantpact/daily/operator.json"
    settings = json.loads(path.read_text())
    for grant in settings["grants"]:
        if grant["model"]:
            grant["model"] = model
    path.write_text(json.dumps(settings))


def archive_legacy(workspace, folder, row):
    # Build an old-format offline fixture without allowing legacy dispatch.
    from evaluations.r29 import score

    row["engine"] = {"model": LEGACY}
    del row["edit_format"]
    for call in row["calls"]:
        del call["model"]
        replace_step_model(folder, call["stage"], call["revision"], LEGACY)
        if row["status"] == "failed":
            del call["revision"]
    replace_grant_model(folder, LEGACY)
    path = folder/"result.json"
    path.write_text(json.dumps(row))
    ledger = workspace/"ledger.jsonl"
    events = [json.loads(line) for line in ledger.read_text().splitlines()]
    events[0]["engine"] = row["engine"]
    events[1]["command"][3] = LEGACY
    events[-1]["digest"] = score.digest(path.read_bytes())
    ledger.write_text("".join(json.dumps(event)+"\n" for event in events))


def test_early_failed_trials_have_no_call_revisions_and_cannot_resume(workspace):
    from evaluations.r29 import quality

    assert dispatch(lambda _: {"error":"unavailable"}, "V1")[0] == 1
    folder = workspace/"normal/V1"
    archive_legacy(workspace, folder, json.loads((folder/"result.json").read_text()))
    assert quality.main([*COMMON[:2], "--score"]) == 1
    assert dispatch(scripted, "V2") == (2, [])
    assert dispatch(scripted, "V2", args=COMMON[:-1]+[LEGACY]) == (2, [])
    replace_step_model(folder, "copy", 1, MODEL)
    assert quality.main([*COMMON[:2], "--score"]) == 2


def test_replay_rejects_model_tampering_with_matching_result_digest(workspace):
    from evaluations.r29 import quality

    assert dispatch(lambda _: {"error":"unavailable"}, "V1")[0] == 1
    path = workspace/"normal/V1/result.json"
    original = path.read_bytes()
    ledger = workspace/"ledger.jsonl"
    text = ledger.read_text()
    for fault in ("model", "revision", "edit_format", "version"):
        row = json.loads(original)
        if fault == "edit_format":
            del row[fault]
        elif fault == "version":
            row["engine"][fault] = "changed"
        else:
            row["calls"][0][fault] = LEGACY if fault == "model" else 2
        path.write_text(json.dumps(row))
        ledger.write_text(text.replace(quality.score.digest(original), quality.score.digest(path.read_bytes())))
        assert quality.main([*COMMON[:2], "--score"]) == 2


@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize("double", [False, True])
def test_replay_is_bound_to_archived_identity_and_all_grants(workspace, capsys, legacy, double):
    from evaluations.r29 import quality

    if double:
        folder, row, _ = redraft_result(workspace, 1)
    else:
        assert dispatch(scripted, "V1")[0] == 0
        folder = workspace/"normal/V1"
        row = json.loads((folder/"result.json").read_text())
    (workspace.parents[2]/"q29e/host.json").unlink()
    model, wrong = (LEGACY, MODEL) if legacy else (MODEL, LEGACY)
    if legacy:
        archive_legacy(workspace, folder, row)
    capsys.readouterr()
    assert quality.main([*COMMON[:2], "--score"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["engine"] == row["engine"] and report["successes"] == 1
    assert quality.main([*COMMON[:-1], model, "--score"]) == 1
    assert quality.main([*COMMON[:-1], wrong, "--score"]) == 2
    replace_grant_model(folder, wrong)
    assert quality.main([*COMMON[:2], "--score"]) == 2
    replace_grant_model(folder, model)
    for call in row["calls"]:
        replace_step_model(folder, call["stage"], call["revision"], wrong)
        assert quality.main([*COMMON[:2], "--score"]) == 2
        replace_step_model(folder, call["stage"], call["revision"], model)
    assert quality.main([*COMMON[:2], "--score"]) == 1


def rewrite_failed_record(workspace, **changes):
    from evaluations.r29 import score

    path = workspace/"normal/V1/result.json"
    original = path.read_bytes()
    path.write_text(json.dumps(json.loads(original) | changes))
    ledger = workspace/"ledger.jsonl"
    ledger.write_text(ledger.read_text().replace(score.digest(original), score.digest(path.read_bytes())))


@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize("clear_charge", [False, True])
def test_failed_trial_cannot_hide_paid_calls(workspace, legacy, clear_charge):
    from evaluations.r29 import quality

    assert dispatch(lambda _: {"error":"unavailable"}, "V1")[0] == 1
    folder = workspace/"normal/V1"
    if legacy:
        archive_legacy(workspace, folder, json.loads((folder/"result.json").read_text()))
    assert quality.main([*COMMON[:2], "--score"]) == 1
    rewrite_failed_record(workspace, calls=[])
    if clear_charge:
        with sqlite3.connect(folder/".local/share/quantpact/daily/jobs.sqlite3") as db:
            db.execute("UPDATE steps SET model=NULL WHERE request='copy'")
    assert quality.main([*COMMON[:2], "--score"]) == 2
    assert dispatch(scripted, "V2") == (2, [])


@pytest.mark.parametrize("failure", ["route", "VersionChanged"])
def test_failed_trial_cannot_downgrade_critical_route_error(workspace, monkeypatch, failure):
    from evaluations.r29 import quality

    def reply(request):
        if failure == "route":
            return dict(model=LEGACY, id=request["id"], text="{}")
        monkeypatch.setattr(quality, "head", lambda: "2"*40)
        return {"error": "unavailable"}

    status, _ = dispatch(reply, "V1")
    assert status == (1 if failure == "route" else 2)
    monkeypatch.setattr(quality, "head", lambda: "1"*40)
    row = json.loads((workspace/"normal/V1/result.json").read_text())
    assert row["critical"] and row["status"] == "failed"
    assert (row["calls"][0]["failure"] if failure == "route" else row["error"]) == failure
    assert quality.main([*COMMON, "--score"]) == 1
    rewrite_failed_record(workspace, critical=False)
    assert quality.main([*COMMON, "--score"]) == 2
    assert dispatch(scripted, "V2") == (2, [])


@pytest.mark.parametrize("before", ["install", "reference"])
def test_failure_before_first_paid_step_can_still_be_scored(workspace, monkeypatch, before):
    from evaluations.r29 import quality

    def fail(*args, **kwargs):
        raise ValueError

    monkeypatch.setattr(quality.run, before, fail)
    assert dispatch(scripted, "V1") == (1, [])
    database = workspace/"normal/V1/.local/share/quantpact/daily/jobs.sqlite3"
    assert database.is_file() == (before == "reference")
    assert quality.main([*COMMON, "--score"]) == 1
