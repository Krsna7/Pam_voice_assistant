"""The portal page against the API: every address the page calls exists, the page never uses innerHTML, and the fixtures cover the page."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

ROOT = Path(__file__).resolve().parent.parent
PORTAL = ROOT / "portal"


def _routes():
    from backend import portal_api
    out = []
    for r in portal_api.app.routes:
        path = getattr(r, "path", "")
        if path.startswith("/api/v1/"):
            out.append((path, set(getattr(r, "methods", []) or [])))
    return out


def _matches(call: str, routes) -> bool:
    call = call.split("?")[0]
    for path, _ in routes:
        rx = "^" + re.sub(r"\{[^}]+\}", "[^/]+", path) + "$"
        if re.match(rx, call):
            return True
    return False


def test_every_address_in_the_page_is_a_real_route():
    js = (PORTAL / "app.js").read_text()
    routes = _routes()
    found = set(re.findall(r'"(/api/v1/[a-z0-9_/\-]*)', js))
    assert len(found) > 30
    missing = []
    for call in found:
        probe = call.rstrip("/") + ("/x" if call.endswith("/") else "")
        if not _matches(probe, routes):
            missing.append(call)
    assert not missing, missing


def test_page_never_writes_html_from_data():
    for name in ("app.js", "fixtures.js", "index.html"):
        text = (PORTAL / name).read_text()
        assert "innerHTML" not in text and "document.write" not in text and "eval(" not in text, name


def test_page_has_basic_accessibility_hooks():
    html = (PORTAL / "index.html").read_text()
    for needle in ('class="skip"', 'aria-live="polite"', 'lang="en"', '<main id="main"', 'aria-label="Main"', 'name="viewport"'):
        assert needle in html
    css = (PORTAL / "styles.css").read_text()
    assert ":focus-visible" in css and "prefers-reduced-motion" in css and "prefers-color-scheme" in css
    js = (PORTAL / "app.js").read_text()
    assert "es:" in js and "aria-current" in js


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_scripts_parse_and_fixtures_answer_each_call():
    for f in ("app.js", "fixtures.js"):
        subprocess.run(["node", "--check", str(PORTAL / f)], check=True)
    js = (PORTAL / "app.js").read_text()
    paths = sorted(p for p in set(re.findall(r'"(/api/v1/[a-z0-9_/\-?=&.]*)"', js)) if not p.endswith("/"))
    probe = ";".join(f"try{{FIXTURES.handle('GET','{p}',{{}})}}catch(e){{if(e.message.indexOf('demo has no data')>-1)bad.push('{p}')}}" for p in paths)
    code = f"global.window={{}};require('{PORTAL / 'fixtures.js'}');const FIXTURES=window.FIXTURES;const bad=[];{probe};console.log(JSON.stringify(bad))"
    out = subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout.strip()
    assert out == "[]", out


def test_static_files_are_served():
    from fastapi.testclient import TestClient
    from backend import portal_api
    c = TestClient(portal_api.app)
    assert c.get("/").status_code == 200 and "Voice Assistant" in c.get("/").text
    assert c.get("/app.js").status_code == 200
    assert c.get("/api/v1/health").json() == {"ok": True}
