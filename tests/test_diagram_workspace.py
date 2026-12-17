import base64
import urllib.parse
import zlib

from api import diagram, workspace

MODEL = """<mxGraphModel><root><mxCell id="0"/><mxCell id="1" parent="0"/>
<mxCell id="a" value="API &lt;b&gt;Gateway&lt;/b&gt;" vertex="1" parent="1"/>
<object id="b" label="Postgres"><mxCell vertex="1" parent="1"/></object>
<mxCell id="e" value="writes" edge="1" source="a" target="b" parent="1"/>
</root></mxGraphModel>"""


def test_describe():
    out = diagram.describe(MODEL)
    assert "- API Gateway" in out and "- Postgres" in out and "- API Gateway -> Postgres  [writes]" in out


def test_describe_compressed_file():
    c = zlib.compressobj(wbits=-15)
    data = base64.b64encode(c.compress(urllib.parse.quote(MODEL).encode()) + c.flush()).decode()
    assert "API Gateway -> Postgres" in diagram.describe(f'<mxfile><diagram id="p">{data}</diagram></mxfile>')


def test_empty_or_broken_diagram_adds_nothing():
    assert diagram.with_diagram("notes", "") == "notes"
    assert diagram.with_diagram("notes", "<not xml") == "notes"
    assert diagram.with_diagram("", '<mxGraphModel><root><mxCell id="0"/></root></mxGraphModel>') == ""


def test_pull_java_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKSPACES_DIR", str(tmp_path))
    ctx = {"problem_id": 1, "attempt_id": 2}
    d = workspace.folder(ctx, "Java")
    for rel, content in workspace.files_for("Java", "## P", "class Solution {}").items():
        (d / rel).parent.mkdir(parents=True, exist_ok=True)
        (d / rel).write_text(content)
    (d / "src/Solution.java").write_text("class Solution { int edited; }")
    assert workspace.pull("Java", "old", ctx)[0] == "class Solution { int edited; }"


def test_pull_express_skips_node_modules(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKSPACES_DIR", str(tmp_path))
    ctx = {"problem_id": 1, "attempt_id": 2}
    d = workspace.folder(ctx, "Express")
    (d / "src").mkdir(parents=True)
    (d / "node_modules").mkdir()
    (d / "src/index.js").write_text("mine()")
    (d / "node_modules/x.js").write_text("theirs()")
    text, _ = workspace.pull("Express", "", ctx)
    assert "mine()" in text and "theirs()" not in text


def test_pull_without_project_keeps_the_editor(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKSPACES_DIR", str(tmp_path))
    assert workspace.pull("Java", "keep me", {"problem_id": 1, "attempt_id": 9})[0] == "keep me"
