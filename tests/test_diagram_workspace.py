import base64
import urllib.parse
import zlib

from api import diagram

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
