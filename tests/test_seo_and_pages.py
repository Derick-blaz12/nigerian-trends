import pytest

from app.extensions import db
from app.seo import DEFAULT_DESCRIPTION, absolute_url, clean_description, credit_line
from app.services import artist_service, song_service, update_service

BODY = "A long enough announcement body for publishing."
HTML = {"Accept": "text/html"}


def make_artist(name, **extra):
    return artist_service.create_artist({"name": name, **extra})


def make_song(title, credits):
    return song_service.create_song(
        {"title": title, "artists": [{"artist_id": a.id, "role": r} for a, r in credits]}
    )


def publish(artist, title="Big news", **extra):
    update = update_service.create_update(
        {"artist_id": artist.id, "title": title, "body": BODY, **extra}
    )
    return update_service.publish_update(update)


# ---------- helpers ----------

@pytest.mark.parametrize(
    "raw, expected",
    [
        ("  hello \n  world  ", "hello world"),
        (None, DEFAULT_DESCRIPTION),
        ("   ", DEFAULT_DESCRIPTION),
    ],
)
def test_descriptions_are_tidied(raw, expected):
    assert clean_description(raw) == expected


def test_long_descriptions_are_cut_at_a_word():
    result = clean_description("word " * 100)
    assert result.endswith("…")
    assert len(result) <= 160
    assert result[:-1].split(" ")[-1] == "word"


def test_links_are_made_absolute(app):
    site = app.config["SITE_URL"]
    assert absolute_url("/media/a.jpg") == site + "/media/a.jpg"
    assert absolute_url("https://cdn.example/a.jpg") == "https://cdn.example/a.jpg"
    assert absolute_url(None) is None
    assert absolute_url("") is None


def test_the_credit_line_shows_primary_and_featured_artists_only(app):
    tems, asake, rema = make_artist("Tems"), make_artist("Asake"), make_artist("Rema")
    song = song_service.create_song(
        {
            "title": "Free Mind",
            "artists": [
                {"artist_id": tems.id, "role": "primary"},
                {"artist_id": asake.id, "role": "featured"},
                {"artist_id": rema.id, "role": "producer"},
            ],
        }
    )
    assert credit_line(song) == "Tems feat. Asake"


# ---------- link-preview tags ----------

def test_an_artist_page_carries_share_preview_tags(app, client):
    site = app.config["SITE_URL"]
    tems = make_artist("Tems", bio="Singer-songwriter from Lagos.")
    tems.image_url = "/media/artists/1-abc.jpg"
    db.session.commit()

    html = client.get("/artists/tems").get_data(as_text=True)

    assert "<title>Tems | Nigerian Trends</title>" in html
    assert '<meta property="og:title" content="Tems">' in html
    assert '<meta property="og:description" content="Singer-songwriter from Lagos.">' in html
    assert f'<meta property="og:image" content="{site}/media/artists/1-abc.jpg">' in html
    assert f'<link rel="canonical" href="{site}/artists/tems">' in html
    assert '<meta name="twitter:card" content="summary_large_image">' in html
    assert "noindex" not in html


def test_an_artist_without_a_bio_or_photo_gets_sensible_defaults(app, client):
    make_artist("Tems")

    html = client.get("/artists/tems").get_data(as_text=True)

    assert '<meta property="og:description" content="Songs, albums and news from Tems.">' in html
    assert '<meta name="twitter:card" content="summary">' in html
    assert "og:image" not in html


def test_a_song_page_carries_share_preview_tags(app, client):
    tems, asake = make_artist("Tems"), make_artist("Asake")
    song = make_song("Free Mind", [(tems, "primary"), (asake, "featured")])

    html = client.get(f"/songs/{song.id}").get_data(as_text=True)

    assert "<title>Free Mind - Tems feat. Asake | Nigerian Trends</title>" in html
    assert '<meta property="og:type" content="music.song">' in html
    assert "Discover Free Mind by Tems feat. Asake, and join the conversation." in html


def test_a_news_page_carries_article_tags(app, client):
    site = app.config["SITE_URL"]
    tems = make_artist("Tems")
    tems.image_url = "/media/artists/1-abc.jpg"
    db.session.commit()
    with_summary = publish(tems, "New single announced", summary="Out this Friday.")
    without = publish(tems, "Second story")

    html = client.get(f"/news/{with_summary.id}").get_data(as_text=True)
    assert "<title>New single announced | Nigerian Trends</title>" in html
    assert '<meta property="og:type" content="article">' in html
    assert '<meta property="og:description" content="Out this Friday.">' in html
    assert f'<meta property="og:image" content="{site}/media/artists/1-abc.jpg">' in html

    fallback = client.get(f"/news/{without.id}").get_data(as_text=True)
    assert f'<meta property="og:description" content="{BODY}">' in fallback


@pytest.mark.parametrize(
    "path",
    ["/login", "/register", "/following", "/notifications", "/settings", "/search", "/admin/editorial"],
)
def test_private_and_utility_pages_ask_search_engines_to_skip_them(client, path):
    html = client.get(path).get_data(as_text=True)
    assert '<meta name="robots" content="noindex, nofollow">' in html


@pytest.mark.parametrize("path", ["/radar", "/charts", "/discussions", "/news"])
def test_public_pages_can_be_indexed(app, client, path):
    html = client.get(path).get_data(as_text=True)
    assert "noindex" not in html
    assert f'<link rel="canonical" href="{app.config["SITE_URL"]}{path}">' in html


# ---------- 404 and error pages ----------

@pytest.mark.parametrize("path", ["/artists/nobody", "/songs/999999", "/news/999999", "/nope"])
def test_unknown_pages_are_real_404s(client, path):
    page = client.get(path, headers=HTML)
    assert page.status_code == 404
    assert page.mimetype == "text/html"
    html = page.get_data(as_text=True)
    assert "Page not found" in html
    assert 'href="/"' in html

    tool = client.get(path)
    assert tool.status_code == 404
    assert tool.get_json()["error"]["code"] == "not_found"


def test_hidden_things_are_not_pages(app, client):
    gone, tems = make_artist("Gone Act"), make_artist("Tems")
    hidden_song = make_song("Hidden", [(tems, "primary")])
    draft = update_service.create_update({"artist_id": tems.id, "title": "Just a draft", "body": BODY})
    artist_service.archive_artist(gone)
    song_service.archive_song(hidden_song)

    assert client.get("/artists/gone-act").status_code == 404
    assert client.get(f"/songs/{hidden_song.id}").status_code == 404
    assert client.get(f"/news/{draft.id}").status_code == 404


def test_api_errors_stay_json_even_for_browsers(client):
    response = client.get("/api/v1/does-not-exist", headers=HTML)
    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "not_found"


def test_a_browser_sees_a_friendly_page_when_something_breaks(app, client):
    @app.get("/boom")
    def boom():
        raise RuntimeError("secret internal detail")

    response = client.get("/boom", headers=HTML)

    assert response.status_code == 500
    assert response.mimetype == "text/html"
    html = response.get_data(as_text=True)
    assert "Something went wrong" in html
    assert "secret internal detail" not in html


# ---------- the homepage ----------

@pytest.mark.parametrize("accept", ["text/html", "*/*"])
def test_the_homepage_is_html_for_browsers_and_link_preview_bots(client, accept):
    response = client.get("/", headers={"Accept": accept})
    assert response.status_code == 200
    assert response.mimetype == "text/html"
    assert b'data-page="home"' in response.data
    assert b"/static/js/home.js" in response.data
    assert "Accept" in response.headers["Vary"]


@pytest.mark.parametrize("headers", [{}, {"Accept": "application/json"}])
def test_the_root_still_answers_tools_with_json(client, headers):
    response = client.get("/", headers=headers)
    assert response.get_json() == {
        "message": "Nigerian Trends & Discovery Platform",
        "status": "running",
    }
    assert "Accept" in response.headers["Vary"]


def test_the_homepage_script_is_served(client):
    assert client.get("/static/js/home.js").status_code == 200