import re
from pathlib import Path

import pytest

PAGES = ["/discover", "/radar", "/charts", "/discussions", "/news", "/login"]
MARKER = "/* === TOKENS END === */"
LIGHT_START = ':root[data-theme="light"]'
CORE_TOKENS = [
    "--bg", "--surface", "--surface-2", "--line", "--text", "--text-soft",
    "--accent", "--on-accent", "--accent-2", "--accent-2-soft", "--danger",
]


def _static(app, *parts):
    return Path(app.static_folder).joinpath(*parts)


def _theme(app):
    css = _static(app, "css", "theme.css").read_text(encoding="utf-8")
    tokens, rest = css.split(MARKER)
    dark, light = tokens.split(LIGHT_START)
    return dark, light, rest


def _colours(block):
    return dict(re.findall(r"(--[\w-]+):\s*(#[0-9a-fA-F]{6});", block))


def _luminance(colour):
    channels = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(first, second):
    high, low = sorted([_luminance(first), _luminance(second)], reverse=True)
    return (high + 0.05) / (low + 0.05)


# ---------- the shell ----------

@pytest.mark.parametrize("path", PAGES)
def test_theme_loads_after_the_base_stylesheet(client, path):
    body = client.get(path).get_data(as_text=True)
    assert body.index("css/site.css") < body.index("css/theme.css")


@pytest.mark.parametrize("path", PAGES)
def test_pages_have_a_skip_link_and_main_area(client, path):
    body = client.get(path).get_data(as_text=True)
    assert 'class="skip" href="#content"' in body
    assert 'id="content"' in body


def test_discover_is_marked_as_the_current_page(client):
    body = client.get("/discover").get_data(as_text=True)
    assert 'href="/discover" aria-current="page"' in body


def test_other_pages_do_not_mark_discover(client):
    body = client.get("/radar").get_data(as_text=True)
    assert 'href="/radar" aria-current="page"' in body
    assert 'href="/discover" aria-current' not in body


# ---------- the theme file ----------

def test_theme_file_is_served(client):
    response = client.get("/static/css/theme.css")
    assert response.status_code == 200
    assert "--accent" in response.get_data(as_text=True)


def test_colours_live_only_in_the_token_blocks(app):
    _, _, rest = _theme(app)
    assert re.findall(r"#[0-9a-fA-F]{3,8}\b", rest) == []


def test_both_themes_define_every_core_token(app):
    dark, light, _ = _theme(app)
    for block in (dark, light):
        defined = _colours(block)
        assert [t for t in CORE_TOKENS if t not in defined] == []


def test_text_and_accents_are_readable_in_both_themes(app):
    dark, light, _ = _theme(app)
    pairs = [
        ("--text", "--bg"), ("--text", "--surface"),
        ("--text-soft", "--bg"), ("--text-soft", "--surface"), ("--text-soft", "--surface-2"),
        ("--on-accent", "--accent"), ("--accent", "--bg"), ("--accent", "--surface"),
        ("--accent-2-soft", "--bg"), ("--accent-2-soft", "--surface-2"), ("--danger", "--bg"),
    ]
    for name, block in (("dark", dark), ("light", light)):
        colours = _colours(block)
        for foreground, background in pairs:
            if foreground in colours and background in colours:
                ratio = _contrast(colours[foreground], colours[background])
                assert ratio >= 4.5, f"{name}: {foreground} on {background} is only {ratio:.1f}"


# ---------- the scripts ----------

def test_discover_builds_cards(app):
    script = _static(app, "js", "discover.js").read_text(encoding="utf-8")
    assert "card-link" in script
    assert "cards masonry" in script


def test_no_script_writes_html_into_the_page(app):
    unsafe = re.compile(r"\.(innerHTML|outerHTML)\s*=|insertAdjacentHTML\s*\(")
    offenders = [
        path.name
        for path in _static(app, "js").glob("*.js")
        if unsafe.search(path.read_text(encoding="utf-8"))
    ]
    assert offenders == []

def test_rail_items_keep_their_natural_size(app):
    _, _, rest = _theme(app)
    assert ".site-header > *" in rest
    assert "overflow-x: hidden" in rest