"""On a server the IDE cannot be opened on the user's screen: the project goes to the browser as a zip, and the user's changes come back as one."""
import io
import zipfile

import pytest
from starlette.applications import Starlette
from starlette.testclient import TestClient

from api import users, workspace

CTX = {"problem_id": 7, "attempt_id": 3}


@pytest.fixture(autouse=True)
def where(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKSPACES_DIR", str(tmp_path))
    token = users.current.set(5)
    yield
    users.current.reset(token)


def zipped(files: dict, top: str = "") -> str:
    path = io.BytesIO()
    with zipfile.ZipFile(path, "w") as z:
        for name, text in files.items():
            z.writestr(f"{top}{name}", text)
    return path


def upload(tmp_path, files, top=""):
    f = tmp_path / "up.zip"
    f.write_bytes(zipped(files, top).getvalue())
    return str(f)


def test_a_mac_opens_the_ide_itself_and_a_server_does_not(monkeypatch):
    monkeypatch.setattr(workspace.sys, "platform", "darwin")
    assert workspace.local()
    monkeypatch.setenv("REMOTE_IDE", "1")
    assert not workspace.local()
    monkeypatch.delenv("REMOTE_IDE")
    monkeypatch.setattr(workspace.sys, "platform", "linux")
    assert not workspace.local()
    assert "cannot open an IDE on your computer" in workspace.open_in("VS Code", "Java", "p", "class A {}", CTX)


def test_download_builds_the_project_zip_and_serves_it_to_its_owner(tmp_path):
    message, url = workspace.download("Java", "## Problem", "public class Solution { }", CTX)
    assert url == "/workspace/download/problem-7-attempt-3-java.zip" and "Unzip it" in message
    client = TestClient(Starlette(routes=workspace.routes))
    r = client.get(url)
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip" and "attachment" in r.headers["content-disposition"]
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert "problem-7-attempt-3-java/src/Solution.java" in names and "problem-7-attempt-3-java/README.txt" in names
    assert workspace.download("Java", "p", "c", {})[1] == ""  # no interview, nothing to download


def test_download_refuses_other_names_other_users_and_signed_out_visitors():
    workspace.download("Java", "p", "public class Solution { }", CTX)
    client = TestClient(Starlette(routes=workspace.routes))
    assert client.get("/workspace/download/..%2F..%2Fsecret.zip").status_code == 404
    assert client.get("/workspace/download/other.zip").status_code == 404
    token = users.current.set(6)  # a different account has its own folder, and it has no such file
    assert client.get("/workspace/download/problem-7-attempt-3-java.zip").status_code == 404
    users.current.reset(token)
    token = users.current.set(None)
    assert client.get("/workspace/download/problem-7-attempt-3-java.zip").status_code == 404
    users.current.reset(token)


def test_uploading_the_folder_back_brings_the_solution_files(tmp_path):
    files = {"src/Seat.java": "public class Seat { int edited; }", "src/Main.java": "class Main {}", "src/TreeNode.java": "x", "pom.xml": "<p/>", "notes.txt": "n"}
    code, msg = workspace.pull_zip(upload(tmp_path, files, "problem-7-attempt-3-java/"), "Java", "old", CTX)  # the folder itself was zipped
    assert "int edited" in code and "Main" not in code and "TreeNode" in code and msg == "Pulled 2 files"
    code, _ = workspace.pull_zip(upload(tmp_path, files), "Java", "old", CTX)  # only its content was zipped
    assert "int edited" in code


def test_other_templates_bring_back_every_source_file_with_its_path(tmp_path):
    code, msg = workspace.pull_zip(upload(tmp_path, {"src/index.js": "app()", "node_modules/x/y.js": "no", "README.md": "no"}, "p/"), "Express", "old", CTX)
    assert "// ==== src/index.js\napp()" in code and "node_modules" not in code and msg == "Pulled 1 files"


def test_a_bad_upload_changes_nothing(tmp_path):
    bad = tmp_path / "bad.zip"
    bad.write_bytes(b"not a zip")
    assert workspace.pull_zip(str(bad), "Java", "mine", CTX) == ("mine", "That is not a zip file. Zip the project folder and try again.")
    assert workspace.pull_zip(None, "Java", "mine", CTX)[0] == "mine"
    assert workspace.pull_zip(upload(tmp_path, {"data.csv": "1"}), "Java", "mine", CTX) == ("mine", "No source files found in the zip")
    many = {f"src/F{i}.java": "class F {}" for i in range(workspace.MAX_ENTRIES + 1)}
    assert "too large" in workspace.pull_zip(upload(tmp_path, many), "Java", "mine", CTX)[1]


def test_a_zip_with_paths_that_climb_out_is_only_read_never_unpacked(tmp_path):
    code, _ = workspace.pull_zip(upload(tmp_path, {"../../evil.java": "class Evil {}", "src/Ok.java": "class Ok {}"}), "Java", "old", CTX)
    assert "Ok" in code and "Evil" not in code and not (tmp_path.parent / "evil.java").exists()
