"""Every page's scripts share one global scope: a top-level const/let/function declared twice
across them (2026-12-03: run.js's cycle-time `mmss` beside amr.js's) is a SyntaxError that
stops the whole page. Parse each page's scripts together, as the browser does."""

import pathlib
import re
import shutil
import subprocess

import pytest

NODE = shutil.which("node")
PKG = pathlib.Path(__file__).resolve().parent.parent / "amr_web"


def _inline(html: str) -> list[str]:
    # templated inline scripts ({{ }}, {% %}) cannot be parsed as they stand: skipped
    return [s for s in re.findall(r"<script>(.*?)</script>", html, re.S) if "{{" not in s and "{%" not in s]


@pytest.mark.skipif(NODE is None, reason="node not installed")
@pytest.mark.parametrize(
    "page", sorted(p.name for p in (PKG / "templates").glob("*.html") if p.name != "base.html")
)
def test_a_pages_scripts_parse_together(page, tmp_path):
    base = (PKG / "templates" / "base.html").read_text()
    html = (PKG / "templates" / page).read_text()
    srcs = re.findall(r'<script src="/static/([\w./]+)"', base) + re.findall(
        r'<script src="/static/([\w./]+)"', html
    )
    parts = _inline(base) + [(PKG / "static" / s).read_text() for s in srcs] + _inline(html)
    js = tmp_path / "page.js"
    js.write_text("\n;\n".join(parts))
    r = subprocess.run([NODE, "--check", str(js)], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
