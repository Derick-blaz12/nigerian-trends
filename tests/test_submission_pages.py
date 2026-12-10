from pathlib import Path

JS = Path(__file__).resolve().parent.parent / "app" / "static" / "js"


def test_the_submit_page_is_served_and_kept_out_of_search(client):
    response = client.get("/submit")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert 'data-page="submit"' in html
    assert "noindex" in html
    assert "js/submit.js" in html


def test_the_admin_shell_serves_the_submissions_section(client):
    response = client.get("/admin/submissions")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert "js/admin_submissions.js" in html


def test_the_member_form_script_talks_to_the_right_endpoints():
    source = (JS / "submit.js").read_text(encoding="utf-8")

    assert "/me/submissions" in source
    assert "rights_confirmed" in source
    assert "/withdraw" in source


def test_the_admin_script_registers_and_can_approve_and_reject():
    source = (JS / "admin_submissions.js").read_text(encoding="utf-8")

    assert 'A.register("submissions"' in source
    assert "/approve" in source
    assert "/reject" in source


def test_the_new_scripts_never_write_html_directly():
    for name in ("submit.js", "admin_submissions.js"):
        source = (JS / name).read_text(encoding="utf-8")
        assert "innerHTML" not in source
        assert "document.write" not in source


def test_the_member_form_confirms_photo_rights_before_uploading():
    source = (JS / "submit.js").read_text(encoding="utf-8")

    assert "Tick the box to confirm the photo is yours" in source