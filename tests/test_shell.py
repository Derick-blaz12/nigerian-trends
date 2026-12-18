import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_every_page_has_the_rail_and_the_top_bar(client):
    html = client.get("/radar").get_data(as_text=True)
    assert 'class="rail"' in html and 'class="topbar"' in html
    assert "/static/css/shell.css" in html
    for href in ("/discover", "/artists", "/radar", "/charts", "/news", "/discussions", "/submit"):
        assert f'href="{href}"' in html
    assert 'id="account"' in html and 'name="q"' in html


def test_the_menu_marks_the_page_you_are_on(client):
    radar = client.get("/radar").get_data(as_text=True)
    news = client.get("/news").get_data(as_text=True)
    assert re.search(r'<a href="/radar"[^>]*aria-current="page"', radar)
    assert not re.search(r'<a href="/news"[^>]*aria-current="page"', radar)
    assert re.search(r'<a href="/news"[^>]*aria-current="page"', news)

def test_shell_css_uses_the_colour_tokens_only():
    css = (ROOT / "app" / "static" / "css" / "shell.css").read_text(encoding="utf-8")
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", css)
    assert not re.search(r"\brgba?\(", css)