"""Opt-in SABIS adapter. Normal browser interaction only; no challenge solving."""
import argparse
from collections import Counter
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import time
import unicodedata
from urllib.parse import urlsplit

from .models import Grade, SnapshotError, validate

OBS_URL = "https://obs.sabis.sakarya.edu.tr/Ders"
CARD = "div.card.card-custom.card-stretch"
DEFAULT_PROFILE = Path.home() / ".local/state/gradepulse/sabis-profile"


class AuthenticationRequired(RuntimeError):
    pass


class BrowserUnavailable(RuntimeError):
    pass


class ProfileBusy(RuntimeError):
    pass


def is_course_page(url):
    u = urlsplit(url)
    return u.scheme == "https" and u.netloc == "obs.sabis.sakarya.edu.tr" and u.path.rstrip("/") == "/Ders"


def clean(value):
    return " ".join(value.split())


def normalized(value):
    return unicodedata.normalize("NFC", clean(value)).casefold()


def parse_cards(cards):
    """Convert a complete set of visible card/table rows into stable grade records."""
    result = []
    seen = set()
    for card in cards:
        code, name = clean(card["code"]), clean(card["name"])
        if not code and not name and not card["tables"]:
            continue
        if not code or not name or not card["visible"] or len(card["tables"]) != 1:
            raise SnapshotError("Incomplete or ambiguous course card")
        if code in seen:
            raise SnapshotError("Duplicate course code")
        seen.add(code)
        occurrences = Counter()
        count = 0
        for cells in card["tables"][0]:
            if not cells:
                continue
            if len(cells) != 3:
                raise SnapshotError("Unexpected grade row shape")
            ratio, assessment, grade = map(clean, cells)
            if not assessment:
                raise SnapshotError("Missing assessment label")
            key = (normalized(assessment), normalized(ratio))
            occurrences[key] += 1
            # Duplicate labels with equal weights have only their DOM order as identity.
            identity = hashlib.sha256(("\0".join(key)).encode()).hexdigest()[:24]
            assessment_id = f"{identity}:{occurrences[key]}"
            label = f"{assessment} ({ratio})" if ratio else assessment
            result.append(Grade(code, name, assessment_id, label, grade or None))
            count += 1
        if not count:
            raise SnapshotError("Course table has no grade rows")
    validate(result)
    return result


def parse_page(page):
    if not is_course_page(page.url):
        raise AuthenticationRequired()
    cards = page.locator(CARD).evaluate_all("""cards => cards.map(card => {
      const visible = e => !!(e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden');
      const codes = card.querySelectorAll('.symbol-label');
      const names = card.querySelectorAll('a.font-size-h5');
      return {
        code: codes.length === 1 ? codes[0].innerText : '',
        name: names.length === 1 ? names[0].innerText : '',
        visible: visible(card),
        tables: Array.from(card.querySelectorAll('table.table')).map(table =>
          Array.from(table.querySelectorAll('tbody tr')).map(row => {
            const cells = Array.from(row.querySelectorAll(':scope > td'));
            if (cells.length && (!visible(row) || cells.some(c => !visible(c)))) return ['INVALID'];
            return cells.map(cell => cell.innerText);
          }))
      };
    })""")
    if not is_course_page(page.url):
        raise AuthenticationRequired()
    return parse_cards(cards)


def wait_for_snapshot(page, timeout=45, poll=3):
    """Require two consecutive matching complete reads, never a login shell."""
    deadline = time.monotonic() + timeout
    previous = None
    while time.monotonic() < deadline:
        if is_course_page(page.url):
            try:
                rows = sorted(parse_page(page), key=lambda row: row.key)
                if rows == previous:
                    return rows
                previous = rows
            except SnapshotError:
                previous = None
        else:
            previous = None
        time.sleep(poll)
    if not is_course_page(page.url):
        raise AuthenticationRequired()
    raise SnapshotError("Stable course snapshot not reached")


@contextmanager
def profile_lock(profile):
    # POSIX only (Linux cloud VM or macOS). Keep this directory private.
    import fcntl
    profile.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if profile.is_symlink() or profile.parent.is_symlink():
        raise BrowserUnavailable("Profile paths must not be symlinks")
    # Never use an existing public/shared directory or Chrome's default profile.
    if profile.parent.stat().st_uid != os.getuid() or profile.parent.stat().st_mode & 0o077:
        raise BrowserUnavailable("Profile parent must be private (0700)")
    with (profile.parent / ".sabis-browser.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ProfileBusy() from None
        yield


class SabisProvider:
    def __init__(self, profile=DEFAULT_PROFILE):
        self.profile = Path(profile).expanduser().absolute()

    def _run(self, login=False):
        from playwright.sync_api import Error, sync_playwright
        with profile_lock(self.profile):
            if not login and not (self.profile / "Local State").is_file():
                raise AuthenticationRequired()
            self.profile.mkdir(mode=0o700, exist_ok=True)
            if self.profile.stat().st_uid != os.getuid() or self.profile.stat().st_mode & 0o077:
                raise BrowserUnavailable("Profile must be private (0700)")
            try:
                with sync_playwright() as pw:
                    ctx = pw.chromium.launch_persistent_context(
                        str(self.profile), headless=False, accept_downloads=False,
                        chromium_sandbox=True)
                    try:
                        page = ctx.pages[0] if ctx.pages else ctx.new_page()
                        page.goto(OBS_URL, wait_until="domcontentloaded", timeout=60000)
                        return wait_for_snapshot(page, timeout=600 if login else 45)
                    finally:
                        ctx.close()
            except Error:
                # Playwright exceptions may contain private URL/session data.
                raise BrowserUnavailable() from None

    def login(self):
        return self._run(login=True)

    def fetch(self):
        return self._run()


def main():
    p = argparse.ArgumentParser(description="GradePulse SABIS read-only pilot")
    p.add_argument("command", choices=["login", "probe"])
    p.add_argument("--profile", type=Path, default=DEFAULT_PROFILE)
    args = p.parse_args()
    os.umask(0o077)
    provider = SabisProvider(args.profile)
    try:
        if args.command == "login":
            print("Sign in normally in the browser. Complete any human verification yourself.", flush=True)
            rows = provider.login()
        else:
            rows = provider.fetch()
        print(f"Verified stable course page: {len(rows)} assessment rows. No grades stored or logged.")
        return 0
    except Exception as exc:
        print(f"SABIS pilot failed: {type(exc).__name__}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
