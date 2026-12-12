from dataclasses import replace
from unittest.mock import Mock
import pytest
from playwright.sync_api import sync_playwright
from gradepulse.models import SnapshotError
from gradepulse.sabis import (OBS_URL, AuthenticationRequired, SabisProvider,
                              is_course_page, parse_cards, parse_page, wait_for_snapshot)


def card(code="CS101", name="Algorithms", rows=None):
    return dict(code=code, name=name, visible=True,
                tables=[rows if rows is not None else [["40", "Midterm", ""], ["60", "Final", "82"]]])


def test_blank_grade_and_stable_identity():
    a = parse_cards([card()])
    b = parse_cards([card(rows=[["40", "Midterm", "91"], ["60", "Final", "82"]])])
    assert a[0].value is None
    assert b[0].value == "91"
    assert a[0].key == b[0].key


def test_duplicate_assessments_distinguished():
    rows = parse_cards([card(rows=[["20", "Project", "81"], ["20", "Project", "93"]])])
    assert rows[0].key != rows[1].key


@pytest.mark.parametrize("cards", [
    [], [card(), card()], [card(rows=[])], [card(rows=[["40", "Midterm"]])],
    [card(rows=[["40", "", "80"]])], [dict(card(), visible=False)],
    [dict(card(), tables=[])], [dict(card(), code="")],
])
def test_reject_bad_cards(cards):
    with pytest.raises(SnapshotError):
        parse_cards(cards)


@pytest.mark.parametrize("url", [
    "https://giris.sabis.sakarya.edu.tr/realms/sabis",
    "https://obs.sabis.sakarya.edu.tr/signin-oidc",
    "http://obs.sabis.sakarya.edu.tr/Ders",
    "https://obs.sabis.sakarya.edu.tr.example.org/Ders",
])
def test_reject_wrong_origin_or_path(url):
    assert not is_course_page(url)
    page = Mock(url=url)
    with pytest.raises(AuthenticationRequired):
        parse_page(page)


HTML = """<div class="card card-custom card-stretch">
<span class="symbol-label">CS101</span><a class="font-size-h5">Algorithms</a>
<table class="table"><tbody>
<tr><td>40</td><td>Midterm</td><td></td></tr>
<tr><td>30</td><td>Project</td><td>80</td></tr>
<tr><td>30</td><td>Project</td><td>90</td></tr>
</tbody></table></div>"""


def test_browser_fixture_and_stable_read():
    # All requests intercepted; no real SABIS traffic or credentials.
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.route("**/*", lambda r: r.fulfill(body=HTML, content_type="text/html")
                   if r.request.url == OBS_URL else r.abort())
        page.goto(OBS_URL)
        rows = wait_for_snapshot(page, timeout=5, poll=0.05)
        assert len(rows) == 3
        assert sorted(r.value or "" for r in rows) == ["", "80", "90"]
        assert len({r.key for r in rows}) == 3
        browser.close()


def test_browser_login_shell_never_parsed():
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.route("**/*", lambda r: r.fulfill(body='<form id="kc-turnstile-form"></form>', content_type="text/html"))
        page.goto("https://giris.sabis.sakarya.edu.tr/")
        with pytest.raises(AuthenticationRequired):
            wait_for_snapshot(page, timeout=0.1, poll=0.02)
        browser.close()


def test_persistent_browser_cookie_on_synthetic_origin(tmp_path):
    # Prove Chromium profile persistence with an entirely synthetic cookie.
    profile = tmp_path / "profile"
    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(str(profile), headless=True)
        ctx.add_cookies([dict(name="demo", value="synthetic", domain="example.test",
                              path="/", expires=2000000000)])
        ctx.close()
        ctx = pw.chromium.launch_persistent_context(str(profile), headless=True)
        assert any(c["name"] == "demo" for c in ctx.cookies())
        ctx.close()


def test_missing_profile_requires_login(tmp_path):
    tmp_path.chmod(0o700)
    with pytest.raises(AuthenticationRequired):
        SabisProvider(tmp_path / "missing").fetch()
