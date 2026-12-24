"""Tests of the collector. No simulator, no model, no network."""
import datetime as dt, hashlib, json, sys, time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from etb import models  # noqa: E402
from etb.collect import check, review, schedule, settings, share, tasks, work  # noqa: E402

A = lambda **k: settings.Account(**{"name": "a", "kind": "codex", "model": "m", "reset": "sun 09:00", **k})
at = lambda text: dt.datetime.fromisoformat(text).timestamp()  # 2026-12-20 is a Sunday


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    for m in (settings, share): monkeypatch.setattr(m, "HOME", tmp_path / "etb")
    return tmp_path


# ---------------------------------------------------------------- windows

@pytest.mark.parametrize("now, go", [("2026-12-18T12:00", False), ("2026-12-19T08:59", False), ("2026-12-19T09:00", True), ("2026-12-20T08:59", True), ("2026-12-20T09:00", False)])
def test_window_is_the_day_before_the_reset(now, go): assert schedule.decide(A(), {}, at(now)).go is go


def test_reported_reset_beats_the_settings_and_rolls_over():
    known = {"weekly": {"used": .2, "resets_at": at("2026-12-16T00:00")}}
    assert schedule.next_reset(A(), known, at("2026-12-17T00:00")) == at("2026-12-23T00:00")
    assert schedule.decide(A(), known, at("2026-12-22T12:00")).go


def test_reserve_holds_even_with_now():
    known = {"weekly": {"used": .91, "resets_at": at("2026-12-20T09:00")}}
    d = schedule.decide(A(keep=10), known, at("2026-12-16T00:00"), ignore_window=True)
    assert not d.go and d.again_at == at("2026-12-20T09:00")
    assert schedule.decide(A(keep=5), known, at("2026-12-16T00:00"), ignore_window=True).go


def test_five_hour_limit_waits_and_then_goes_on():
    known = {"weekly": {"used": .1, "resets_at": at("2026-12-20T09:00")}, "five_hour": {"used": .97, "resets_at": at("2026-12-19T15:00")}}
    d = schedule.decide(A(), known, at("2026-12-19T12:00")); assert not d.go and d.again_at == at("2026-12-19T15:00")
    assert schedule.decide(A(), known, at("2026-12-19T15:01")).go


@pytest.mark.parametrize("bad", [{"reset": "someday"}, {"reset": "sun 25:00"}, {"start_before": "soon"}, {"start_before": "8d"}, {"keep": 100}, {"kind": "x"}, {"name": "../a"}])
def test_bad_settings_are_refused(bad):
    with pytest.raises(ValueError): A(**bad)


def test_template_loads(home):
    p = home / "c.toml"; p.write_text(settings.TEMPLATE); cfg = settings.load(p); assert [a.kind for a in cfg.accounts] == ["claude", "codex"]


# ---------------------------------------------------------------- accounts

def test_quota_reports_of_both_clients():
    codex = {"payload": {"rate_limits": {"limit_id": "codex", "primary": {"used_percent": 4.0, "window_minutes": 10080, "resets_at": 5}, "secondary": None}}}
    claude = {"type": "rate_limit_event", "rate_limit_info": {"unifiedWindows": {"five_hour": {"utilization": .02, "resetsAt": 7}, "seven_day": {"utilization": .01, "resetsAt": 9}}}}
    assert models.codex_windows(codex) == {"weekly": {"used": .04, "resets_at": 5}}
    assert models.claude_windows(claude) == {"five_hour": {"used": .02, "resets_at": 7}, "weekly": {"used": .01, "resets_at": 9}}


def test_each_account_gets_only_its_own_sign_in(monkeypatch):
    monkeypatch.setenv("K", "secret")
    assert A(home="/x").env() == {"CODEX_HOME": "/x"}
    assert A(kind="claude", home="/y").env() == {"CLAUDE_CONFIG_DIR": "/y"}
    assert A(kind="claude", home="/y", auth="apikey", key_env="K").env()["ANTHROPIC_API_KEY"] == "secret"
    assert A(kind="chat", key_env="K").env() == {"ETB_CHAT_KEY": "secret"}


def test_errors_of_the_account_are_told_from_errors_of_the_task():
    assert models.account_trouble("m", "You've hit your limit", None).kind == "quota"
    assert models.account_trouble("m", "access token could not be refreshed", None).kind == "login"
    assert models.account_trouble("m", "the gripper is stuck", None) is None


def test_signing_in_again_ends_the_pause(home, monkeypatch):
    from etb.collect import __main__ as cli
    a = A(); work.note(a, blocked_until=time.time() + 999, why="sign in again"); cfg = CFG(home, [a])
    monkeypatch.setattr(cli, "load", lambda: cfg); monkeypatch.setattr(cli.subprocess, "run", lambda *_, **__: type("R", (), {"returncode": 0}))
    with pytest.raises(SystemExit) as e: cli.login(type("N", (), {"account": "a"}))
    assert e.value.code == 0
    with settings.state() as s: assert s["accounts"]["a"]["blocked_until"] == 0


# ---------------------------------------------------------------- tasks

def test_seeds_stay_out_of_test_scenes_and_differ_between_people():
    s = [tasks.seed_for("libero", "e", w, k) for w in ("ann", "bo") for k in range(300)]
    assert all(x % 50 >= 25 and x >= 1000 for x in s); assert len(set(s)) > 590
    assert min(tasks.seed_for("robocasa365", "e", "ann", k) for k in range(300)) >= 1000


CFG = lambda tmp, accounts: settings.Settings({"name": "Ann"}, {"libero": "py"}, accounts, tmp / "runs")


def test_accounts_run_side_by_side_and_never_share_a_task(home, monkeypatch):
    live, peak, got = [0], [0], []
    def fake(cfg, a, task):
        live[0] += 1; peak[0] = max(peak[0], live[0]); time.sleep(.15); live[0] -= 1; got.append((a.name, task["key"]))
        return {"episode": "x", "success": True, "turns": 3, "quota": {"weekly": {"used": .1, "resets_at": time.time() + 9e5}}}
    monkeypatch.setattr(work, "one", fake)
    work.run(CFG(home, [A(name=n) for n in ("c1", "c2", "x1", "x2")]), [], True, 8, None)
    assert len(got) == 8 and len({k for _, k in got}) == 8 and peak[0] == 4 and {n for n, _ in got} == {"c1", "c2", "x1", "x2"}


def test_a_used_up_account_stops_and_its_task_goes_back(home, monkeypatch):
    calls = []
    def fake(cfg, a, task):
        calls.append(a.name)
        if a.name == "empty": return {"stopped": "quota", "reason": "quota used up", "until": time.time() + 999, "quota": {}}
        time.sleep(.05); return {"episode": "x", "success": True, "turns": 1, "quota": {"weekly": {"used": .1, "resets_at": time.time()+9999}}}
    monkeypatch.setattr(work, "one", fake); work.run(CFG(home, [A(name="empty"), A(name="ok")]), [], True, 3, None)
    assert calls.count("empty") == 1 and calls.count("ok") == 3
    with settings.state() as s: assert len(s["done"]) == 3 and not s["claimed"] and s["accounts"]["empty"]["blocked_until"] > time.time()


# ---------------------------------------------------------------- sharing and review

def make(folder: Path, seed=1030, driver="codex", **over) -> Path:
    """A small, valid episode."""
    ep = folder / "libero" / f"task__{seed}"
    for d in ("model", "images", "hidden/tape", "hidden/truth", "hidden/replay", "workspace"): (ep / d).mkdir(parents=True)
    img = b"jpeg"; name = hashlib.sha256(img).hexdigest()[:24]; (ep / f"images/{name}.jpg").write_bytes(img)
    note = {k: "text" for k in check.NOTE}
    turns = [{"turn": 0, "tool": "plan", "args": {}, "is_error": False, "frame_before": 0, "frame_after": 0, "reply": ["ok"]},
             {"turn": 1, "tool": "robot", "args": {"note": note}, "is_error": False, "frame_before": 0, "frame_after": 9, "reply": ["ok"], "images": [{"file": f"images/{name}.jpg"}]}]
    J = {"episode.json": {"platform": "libero", "entry": "task", "seed": seed, "harness": "h", "model": {"driver": driver, "model": "m", "cli_session_id": "s"}}, "outcome.json": {"success": True, "frames": 9}, "labels.json": {"a": 1},
         "replay_check.json": {"exact": True}, "hidden/tape/tape.json": {"a": 1}, "hidden/truth/truth.json": {"a": 1}} | over
    for k, v in J.items(): (ep / k).write_text(json.dumps(v))
    (ep / "turns.jsonl").write_text("".join(json.dumps(t) + "\n" for t in turns)); (ep / "model/prompt.txt").write_text(f"work in {ep}/workspace")
    lines = [{"type": "session_meta", "payload": {"creator_user_id": "user-" + "a" * 24}}, {"type": "response_item", "payload": {"type": "reasoning", "encrypted_content": "zz", "summary": []}}]
    (ep / "model/session.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))
    for f in ("hidden/tape/tape.npz", "hidden/truth/frames.npz", "hidden/replay/steps.npz", "hidden/replay/ckpt_00000.pkl"): (ep / f).write_bytes(f"{f}{seed}".encode())
    return ep


def test_pack_removes_private_data_and_review_accepts_once(home):
    cfg = CFG(home, []); make(cfg.runs); make(cfg.runs, 1031); batch = share.pack(cfg)
    names = {f.name for f in batch.rglob("*")}; text = "".join(f.read_text() for f in batch.rglob("*") if f.is_file() and f.suffix in check.TEXT)
    assert "ckpt_00000.pkl" not in names and "creator_user_id" not in text and "encrypted_content" not in text and str(home) not in text and "cli_session_id" not in text
    book = home / "ledger.jsonl"; r = review.review(batch, book); assert len(r["accepted"]) == 2 and not r["rejected"]
    review.merge(r, book, "x"); again = review.review(batch, book); assert not again["accepted"] and "already in the dataset" in again["rejected"][0]["problems"]
    assert review.rank(book)[0] == {"name": "Ann", "url": None, "merged": 2, "turns": 4}; assert review.counts(book)["libero"] == {"tasks": 1, "episodes": 2, "turns": 4, "frames": 18}
    assert share.pack(cfg) is None  # nothing is shared twice


def test_review_catches_changed_files_and_pickles(home):
    cfg = CFG(home, []); make(cfg.runs); batch = share.pack(cfg); ep = next((batch / "episodes").iterdir())
    (ep / "outcome.json").write_text(json.dumps({"success": True, "frames": 9, "x": 1})); (ep / "x.pkl").write_bytes(b"")
    p = review.review(batch, home / "l")["rejected"][0]["problems"]; assert "files differ from the manifest" in p and "contains a pickle file" in p


@pytest.mark.parametrize("name, value, words", [("replay_check.json", {"exact": False}, "replaying"), ("outcome.json", {"success": True, "frames": 3}, "cover")])
def test_check_finds_broken_episodes(home, name, value, words): assert words in check.episode(make(home, **{name: value}))[0][0]


@pytest.mark.parametrize("text", ["sk-" + "a" * 30, "hf_" + "b" * 30, "me@example.com", "/home/ann/x", "/Users/ann/x", '"refresh_token"'])
def test_private_data_is_found(home, text): (home / "a.json").write_text(text); assert check.private(home)


def test_a_batch_with_private_data_is_not_uploaded(home, monkeypatch):
    b = home / "b"; b.mkdir(); (b / "manifest.json").write_text("{}"); (b / "x.txt").write_text("sk-" + "a" * 30)
    monkeypatch.setitem(sys.modules, "huggingface_hub", type(sys)("huggingface_hub")); sys.modules["huggingface_hub"].HfApi = lambda: pytest.fail("reached the network")
    with pytest.raises(SystemExit): share.upload(CFG(home, []), b, True)


@pytest.mark.parametrize("bad", [{"name": ".."}, {"jobs": 0}, {"jobs": 2}, {"auth": "none"}])
def test_invalid_workers_refused(bad):
    with pytest.raises(ValueError):
        A(**bad)


def test_worker_crash_fails_command_and_returns_claim(home, monkeypatch):
    def broken(*args):
        raise FileNotFoundError("simulator missing")
    monkeypatch.setattr(work, "one", broken)
    with pytest.raises(SystemExit, match="simulator missing"):
        work.run(CFG(home, [A()]), [], True, 1, None)
    with settings.state() as s:
        assert not s["claimed"] and not s["done"]


def test_nothing_recorded_is_an_error(home):
    from etb.collect import __main__ as cli
    with pytest.raises(SystemExit) as e:
        cli.do_check(type("Args", (), {"folder": str(home)}))
    assert e.value.code
    a = A()
    work.note(a, blocked_until=time.time() + 600)
    with pytest.raises(SystemExit, match="0 of 1"):
        work.run(CFG(home, [a]), [], True, 1, None)


def test_reserve_after_first_episode_stops_now_mode(home, monkeypatch):
    calls = []
    def almost_full(*args):
        calls.append(1)
        return {"episode": "ok", "success": False, "turns": 2,
                "quota": {"weekly": {"used": .92, "resets_at": time.time() + 500}}}
    monkeypatch.setattr(work, "one", almost_full)
    with pytest.raises(SystemExit, match="1 of 2"):
        work.run(CFG(home, [A()]), [], True, 2, None)
    assert len(calls) == 1


def test_no_weekly_report_cannot_run_indefinitely(home, monkeypatch):
    monkeypatch.setattr(work, "one", lambda *_: {"episode": "x", "success": True, "turns": 2})
    with pytest.raises(SystemExit, match="1 of 2"):
        work.run(CFG(home, [A()]), [], True, 2, None)


def test_worker_env_filters_custom_keys(home, monkeypatch):
    a = A(name="a", key_env="ALPHA", auth="apikey")
    b = A(name="b", key_env="BETA", auth="apikey")
    for k in ("ALPHA", "BETA", "HF_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN"):
        monkeypatch.setenv(k, "synthetic-" + k)
    env = work.child_env(CFG(home, [a, b]), a)
    assert env["OPENAI_API_KEY"] == "synthetic-ALPHA"
    assert not {"ALPHA", "BETA", "HF_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN"} & env.keys()


def test_quota_nonstandard_windows_and_nulls_are_unknown():
    assert not models.codex_windows({"payload": {"rate_limits": {
        "primary": {"used_percent": 99, "window_minutes": 300},
        "secondary": {"used_percent": 12, "window_minutes": 60, "resets_at": 51}}}})
    assert not models.claude_windows({"type": "rate_limit_event", "rate_limit_info": {
        "unifiedWindows": {"five_hour": None, "seven_day": {"utilization": None}}}})


def test_no_batch_clobber_and_only_known_files(home):
    cfg = CFG(home, [])
    ep = make(cfg.runs)
    (ep / ".env").write_text("unexpected")
    (ep / "notes.log").write_text("private")
    (ep / "workspace/key").symlink_to(ep / ".env")
    batch = share.pack(cfg)
    assert not {".env", "notes.log", "key"} & {p.name for p in batch.rglob("*")}
    assert share.pack(cfg) is None
    with pytest.raises(FileExistsError):
        share.pack(cfg, out=batch)
    assert (batch / "manifest.json").is_file()


def test_upload_checks_visibility_before_sending_files(home, monkeypatch):
    cfg = CFG(home, [])
    make(cfg.runs)
    batch = share.pack(cfg)
    class API:
        def whoami(self): return {"name": "fixture"}
        def create_repo(self, *args, **kwargs): assert kwargs["private"]
        def repo_info(self, **kwargs): return type("Info", (), {"private": False})
        def upload_folder(self, **kwargs): pytest.fail("sent data to a public repo")
    monkeypatch.setitem(sys.modules, "huggingface_hub", type(sys)("huggingface_hub"))
    sys.modules["huggingface_hub"].HfApi = API
    with pytest.raises(SystemExit, match="visibility"):
        share.upload(cfg, batch, False)


def test_upload_rejects_tampering_before_network(home, monkeypatch):
    cfg = CFG(home, [])
    make(cfg.runs)
    batch = share.pack(cfg)
    monkeypatch.setitem(sys.modules, "huggingface_hub", type(sys)("huggingface_hub"))
    sys.modules["huggingface_hub"].HfApi = lambda: pytest.fail("reached network")
    (batch / ".extra").write_bytes(b"private")
    with pytest.raises(SystemExit, match="unexpected"):
        share.upload(cfg, batch, False)
    (batch / ".extra").unlink()
    next(batch.rglob("labels.json")).write_text("{}")
    with pytest.raises(SystemExit, match="failed review"):
        share.upload(cfg, batch, False)


def test_malformed_episode_rejected(home):
    ep = make(home, **{"outcome.json": {}})
    assert check.episode(ep)[0]


def test_partial_quota_status(home, monkeypatch, capsys):
    from etb.collect import __main__ as cli
    monkeypatch.setattr(cli, "load", lambda: CFG(home, [A()]))
    quota = {"weekly": {"used": .91, "resets_at": time.time() + 1800}}
    work.note(A(), quota, reported_at=time.time())
    cli.status(None)
    output = capsys.readouterr().out
    assert "91.0% used" in output and "5h: unknown" in output and "10% kept" in output


def test_last_slot_is_reassigned_after_account_pause():
    import threading
    from concurrent.futures import ThreadPoolExecutor
    budget = work.Budget(1)
    assert budget.take()
    with ThreadPoolExecutor(1) as pool:
        entered = threading.Event()
        def other_worker():
            entered.set()
            return budget.take()
        future = pool.submit(other_worker)
        try:
            assert entered.wait(2) and not future.done()
        finally:
            budget.give_back()
        assert future.result(timeout=2)
        budget.complete()
        assert budget.finished() and not budget.take()
