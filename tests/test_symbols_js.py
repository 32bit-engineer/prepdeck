"""The editor's reading of classes and types (ui/assets/symbols.js) is plain JavaScript, so Node can test it without a browser."""
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")


@pytest.mark.parametrize("name", sorted(p.name for p in (Path(__file__).parent / "js").glob("*.test.js")))
def test_js_unit(name):
    run = subprocess.run(["node", str(Path(__file__).parent / "js" / name)], capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stdout + run.stderr
