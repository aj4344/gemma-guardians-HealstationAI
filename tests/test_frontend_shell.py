"""What the API says about the files of the built UI (FE-04): the app shell may be kept, the API never."""

import pytest
from fastapi.testclient import TestClient

from healstation.api import app as app_module

PAGE = '<html><head><script type="module" src="/assets/index-AAA.js"></script></head></html>'


@pytest.fixture
def shell(tmp_path, monkeypatch, runtime):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "icons").mkdir()
    (dist / "index.html").write_text(PAGE)
    (dist / "sw.js").write_text("self.addEventListener('fetch', () => {})")
    (dist / "manifest.webmanifest").write_text('{"name": "HealStation AI"}')
    (dist / "assets" / "index-AAA.js").write_text("console.error('x')")
    monkeypatch.setattr(app_module, "FRONTEND_DIST_DIR", dist)
    return TestClient(app_module.create_app())


@pytest.mark.parametrize("path", ["/", "/index.html", "/sw.js", "/manifest.webmanifest"])
def test_the_page_the_worker_and_the_manifest_are_revalidated(shell, path):
    response = shell.get(path)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-cache"


def test_the_worker_and_the_manifest_have_types_a_browser_accepts(shell):
    assert shell.get("/sw.js").headers["content-type"].split(";")[0] in {"text/javascript", "application/javascript"}
    assert shell.get("/manifest.webmanifest").headers["content-type"].split(";")[0] in {
        "application/manifest+json",
        "application/json",
    }


def test_hashed_files_are_not_forced_to_revalidate(shell):
    assert "Cache-Control" not in shell.get("/assets/index-AAA.js").headers


def test_the_api_is_never_kept_by_anything(shell):
    response = shell.get("/api/v2/health/live")
    assert response.headers["Cache-Control"] == "no-store"


def test_a_worker_may_only_be_served_with_the_same_security_headers(shell):
    response = shell.get("/sw.js")
    assert "script-src 'self'" in response.headers["Content-Security-Policy"]
    assert response.headers["X-Content-Type-Options"] == "nosniff"
