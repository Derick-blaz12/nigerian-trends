import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_login_and_register_pages_use_the_nextwave_brand(client):
    for path, page in (("/login", "login"), ("/register", "register")):
        response = client.get(path)
        assert response.status_code == 200
        html = response.get_data(as_text=True)
        assert f'data-page="{page}"' in html
        assert 'class="brand"' in html and "NextWave" in html
        assert "/static/css/auth.css" in html
        assert "/static/img/nextwave-icon.svg" in html


def test_the_brand_files_are_served(client):
    for path in (
        "/static/css/auth.css",
        "/static/img/nextwave-mark.svg",
        "/static/img/nextwave-icon.svg",
    ):
        assert client.get(path).status_code == 200
    assert "svg" in client.get("/static/img/nextwave-mark.svg").mimetype


def test_auth_css_uses_the_colour_tokens_only():
    css = (ROOT / "app" / "static" / "css" / "auth.css").read_text(encoding="utf-8")
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", css)
    assert not re.search(r"\brgba?\(", css)

def test_the_auth_script_builds_both_screens_without_innerhtml():
    js = (ROOT / "app" / "static" / "js" / "community.js").read_text(encoding="utf-8")
    for needle in ("function authForm", "function authLayout", "function initAuthPage", "auth-submit", "Join NextWave"):
        assert needle in js
    assert not re.search(r"\.innerHTML|insertAdjacentHTML|outerHTML", js)