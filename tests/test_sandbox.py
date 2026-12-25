import base64
import subprocess
import sys
import tempfile
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest

from api import runlang, runner
from sandbox import server

PY = sys.executable


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.setattr(server, "TOKEN", "t0ken")
    monkeypatch.setattr(server, "WORK", str(work))
    monkeypatch.setattr(server, "slots", threading.BoundedSemaphore(2))
    monkeypatch.setattr(server, "queue_wait", 0.3)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}"
    monkeypatch.setenv("SANDBOX_URL", url)
    monkeypatch.setenv("SANDBOX_TOKEN", "t0ken")
    yield url
    httpd.shutdown()
    assert list(work.iterdir()) == []  # every run cleaned up after itself


def post(url, body, token="t0ken"):
    return httpx.post(url + "/run", json=body, headers={"X-Sandbox-Token": token}, timeout=20)


def test_a_command_runs_in_the_sandbox_and_its_output_comes_back(sandbox, tmp_path):
    status, out = runner._exec([PY, "-c", "print('hello from the sandbox')"], str(tmp_path), 10)
    assert status == 0 and out.strip() == "hello from the sandbox"


def test_files_go_in_and_what_the_command_makes_comes_back_with_its_executable_bit(sandbox, tmp_path):
    d = tmp_path / "job"
    d.mkdir()
    (d / "in.txt").write_text("42")
    code = "import os; n=int(open('in.txt').read())+1; open('run','w').write('#!/bin/sh\\necho got '+str(n)+'\\n'); os.chmod('run',0o755)"
    runner._exec([PY, "-c", code], str(d), 10)
    assert (d / "run").exists() and (d / "run").stat().st_mode & 0o100
    assert (d / "in.txt").read_text() == "42"
    status, out = runner._exec(["./run"], str(d), 10)  # a second call, as a compile step followed by a run is
    assert out.strip() == "got 43"


def test_a_request_without_the_token_or_with_a_wrong_one_is_refused(sandbox):
    body = {"cmd": [PY, "-c", "print(1)"], "timeout": 5, "files": {}}
    assert httpx.post(sandbox + "/run", json=body).status_code == 401
    assert post(sandbox, body, token="nope").status_code == 401
    assert post(sandbox, body).status_code == 200


def test_the_service_will_not_start_without_a_token(monkeypatch):
    monkeypatch.setattr(server, "TOKEN", "")
    with pytest.raises(SystemExit):
        server.serve()


@pytest.mark.parametrize("name", ["../escape.txt", "/etc/escape.txt", "a/../../escape.txt", ""])
def test_file_names_that_leave_the_run_folder_are_refused(sandbox, name):
    r = post(sandbox, {"cmd": ["true"], "timeout": 5, "files": {name: {"data": base64.b64encode(b"x").decode()}}})
    assert r.status_code == 400


def test_malformed_requests_get_a_400_not_a_crash(sandbox):
    for body in ({"cmd": "ls"}, {"cmd": []}, {"cmd": ["true"], "files": []}, {"cmd": ["true"], "files": {"a": {"data": "%%%"}}}):
        assert post(sandbox, body).status_code == 400
    raw = httpx.post(sandbox + "/run", content=b"not json", headers={"X-Sandbox-Token": "t0ken"})
    assert raw.status_code == 400


def test_the_commands_environment_holds_nothing_from_the_caller_or_the_server(sandbox, monkeypatch, tmp_path):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-should-not-leak")
    monkeypatch.setenv("SANDBOX_TOKEN", "t0ken")
    _, out = runner._exec([PY, "-c", "import os; print(sorted(os.environ))"], str(tmp_path), 10)
    assert "OPENAI_API_KEY" not in out and "SANDBOX_TOKEN" not in out


def test_a_runaway_command_is_stopped_at_its_timeout(sandbox, tmp_path):
    status, out = runner._exec([PY, "-c", "import time; time.sleep(30)"], str(tmp_path), 1)
    assert status == -1 and "Stopped after 1s" in out


def test_endless_output_is_cut_off(sandbox, tmp_path):
    _, out = runner._exec([PY, "-c", "print('x' * 5_000_000)"], str(tmp_path), 20)
    assert len(out) <= server.MAX_OUTPUT + 100
    status, out = runner._exec([PY, "-c", "while True: print('y' * 9999)"], str(tmp_path), 1)  # never written to disk, so nothing fills up
    assert status == -1 and out.startswith("yyy") and "Stopped after 1s" in out


def test_links_made_by_the_code_are_not_followed_back_to_the_app(sandbox, tmp_path):
    runner._exec([PY, "-c", "import os; os.symlink('/etc/passwd', 'passwd-link'); open('plain.txt','w').write('ok')"], str(tmp_path), 10)
    assert (tmp_path / "plain.txt").read_text() == "ok"
    assert not (tmp_path / "passwd-link").exists()


def test_the_app_ignores_file_names_in_a_reply_that_point_outside_its_folder(monkeypatch, tmp_path):
    monkeypatch.setenv("SANDBOX_URL", "http://sandbox.invalid")
    good = {"data": base64.b64encode(b"fine").decode(), "exec": False}
    evil = {"data": base64.b64encode(b"owned").decode(), "exec": False}
    reply = httpx.Response(200, json={"status": 0, "output": "", "files": {"ok.txt": good, "../outside.txt": evil, "/tmp/abs-outside.txt": evil}})
    monkeypatch.setattr(runner.httpx.Client, "post", lambda *a, **k: reply)
    d = tmp_path / "job"
    d.mkdir()
    runner._exec(["true"], str(d), 5)
    assert (d / "ok.txt").read_text() == "fine"
    assert not (tmp_path / "outside.txt").exists() and not Path("/tmp/abs-outside.txt").exists()


def test_when_the_sandbox_is_down_the_user_gets_a_message_not_a_traceback(monkeypatch, tmp_path):
    monkeypatch.setenv("SANDBOX_URL", "http://127.0.0.1:9")  # nothing listens there
    status, out = runner._exec(["true"], str(tmp_path), 5)
    assert status == -1 and "not reachable" in out


def test_a_busy_sandbox_says_so(sandbox, monkeypatch, tmp_path):
    from api import users

    monkeypatch.setattr(server, "slots", threading.BoundedSemaphore(1))

    def slow():
        tok = users.current.set(11)  # one user holds the only slot; the check is a second user's
        runner._exec([PY, "-c", "import time; time.sleep(2)"], str(tmp_path), 10)
        users.current.reset(tok)

    t = threading.Thread(target=slow)
    t.start()
    import time

    time.sleep(0.5)
    tok = users.current.set(12)
    status, out = runner._exec(["true"], str(tmp_path), 5)
    users.current.reset(tok)
    t.join()
    assert status == -1 and "busy" in out


def test_running_code_is_allowed_on_an_exposed_server_only_through_the_sandbox(monkeypatch):
    monkeypatch.setenv("GRADIO_SERVER_NAME", "0.0.0.0")
    monkeypatch.delenv("ALLOW_CODE_RUN", raising=False)
    monkeypatch.delenv("SANDBOX_URL", raising=False)
    assert "off" in runner.unavailable_exposed()
    monkeypatch.setenv("SANDBOX_URL", "http://sandbox:9000")
    assert runner.unavailable_exposed() == ""


def test_one_user_cannot_have_two_runs_going_at_once_but_another_user_can(sandbox, monkeypatch, tmp_path):
    from api import users

    started = threading.Event()
    results = {}

    def slow():
        tok = users.current.set(1)
        started.set()
        results["first"] = runner._exec([PY, "-c", "import time; time.sleep(1.5)"], str(tmp_path), 10)
        users.current.reset(tok)

    t = threading.Thread(target=slow)
    t.start()
    started.wait()
    import time

    time.sleep(0.4)
    tok = users.current.set(1)
    status, out = runner._exec(["true"], str(tmp_path), 5)
    users.current.reset(tok)
    assert status == -1 and "still running" in out  # the same user, second run
    tok = users.current.set(2)
    status, _ = runner._exec([PY, "-c", "print(1)"], str(tmp_path), 5)
    users.current.reset(tok)
    assert status == 0  # someone else is not held up by it
    t.join()
    assert results["first"][0] == 0
    tok = users.current.set(1)
    assert runner._exec([PY, "-c", "print(1)"], str(tmp_path), 5)[0] == 0  # the slot is free again once the first run ends
    users.current.reset(tok)


def test_a_user_is_limited_to_so_many_runs_a_minute(sandbox, monkeypatch, tmp_path):
    from api import users

    monkeypatch.setattr(runner, "RUNS_PER_MINUTE", 3)
    runner._recent.clear()
    tok = users.current.set(5)
    outs = [runner._exec([PY, "-c", "print(1)"], str(tmp_path), 5) for _ in range(4)]
    users.current.reset(tok)
    assert [o[0] for o in outs[:3]] == [0, 0, 0]
    assert outs[3][0] == -1 and "too often" in outs[3][1]


def test_a_failed_run_still_frees_the_users_slot(monkeypatch, tmp_path):
    from api import users

    monkeypatch.setenv("SANDBOX_URL", "http://127.0.0.1:9")
    runner._running.clear()
    tok = users.current.set(9)
    assert "not reachable" in runner._exec(["true"], str(tmp_path), 5)[1]
    assert "not reachable" in runner._exec(["true"], str(tmp_path), 5)[1]  # not "still running"
    users.current.reset(tok)


def test_the_sandbox_can_be_reached_through_a_socket_file_instead_of_a_network(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "TOKEN", "t0ken")
    monkeypatch.setattr(server, "WORK", str(tmp_path))
    monkeypatch.setenv("SANDBOX_TOKEN", "t0ken")
    with tempfile.TemporaryDirectory(dir="/tmp") as short:  # a socket's path may only be about 100 characters
        path = f"{short}/s.sock"
        Path(path).touch()  # what the previous start left behind
        httpd = server.UnixServer(path, server.Handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        monkeypatch.setenv("SANDBOX_URL", f"unix:{path}")
        job = tmp_path / "job"
        job.mkdir()
        assert runner._exec([PY, "-c", "print('no network needed')"], str(job), 10) == (0, "no network needed\n")
        monkeypatch.setenv("SANDBOX_TOKEN", "wrong")
        assert runner._exec([PY, "-c", "print(1)"], str(job), 10)[0] == -1
        httpd.shutdown()
        httpd.server_close()


def test_the_sandbox_container_has_no_network_and_none_of_the_apps_folders():
    text = (Path(__file__).parent.parent / "docker-compose.yml").read_text()
    box = text[text.index("\n  sandbox:\n"):text.index("\n  caddy:\n")]
    assert "network_mode: none" in box and "read_only: true" in box and "cap_drop: [ALL]" in box
    assert "env_file" not in box and "./data" not in box and ".env:" not in box


@pytest.mark.skipif(sys.platform != "darwin", reason="sandbox-exec is macOS only")
def test_a_compiled_program_cannot_read_the_apps_files_or_signal_other_processes(monkeypatch):
    monkeypatch.delenv("SANDBOX_URL", raising=False)
    victim = subprocess.Popen([PY, "-c", "import time; time.sleep(30)"])
    repo = Path(__file__).resolve().parent.parent
    try:
        out = runlang.run_project("""// File: main.c
#include <stdio.h>
#include <signal.h>
int main(void) {
    const char *p[] = {"%s/.env.example", "%s/app.py", "/private/etc/hosts", "/Library/Keychains/System.keychain"};
    for (int i = 0; i < 4; i++) printf("file %%d %%s\\n", i, fopen(p[i], "r") ? "LEAK" : "denied");
    printf("signal %%s\\n", kill(%d, 0) == 0 ? "LEAK" : "denied");
    return 0;
}
""" % (repo, repo, victim.pid), "c")
    finally:
        victim.kill()
    assert out.count("denied") == 5 and "LEAK" not in out, out


def test_no_code_runs_unprotected_unless_the_owner_says_so(monkeypatch):
    monkeypatch.delenv("SANDBOX_URL", raising=False)
    monkeypatch.delenv("ALLOW_CODE_RUN", raising=False)
    monkeypatch.setenv("GRADIO_SERVER_NAME", "127.0.0.1")
    monkeypatch.setattr(runner.shutil, "which", lambda name: None)  # as on Linux
    assert "no sandbox" in runner.unavailable_exposed()
    monkeypatch.setenv("ALLOW_CODE_RUN", "1")
    assert runner.unavailable_exposed() == ""


def test_a_run_the_system_killed_says_why(sandbox):
    out = runlang.run_tests("class Solution:\n    def f(self):\n        import os, signal\n        os.kill(os.getpid(), signal.SIGKILL)", "f() => 1", "python")
    assert "too much memory" in out and "no output" not in out
