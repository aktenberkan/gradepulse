# SABIS adapter — read-only pilot

This is a separate, opt-in pilot; demo worker, API and original obs-takip remain unchanged.
The SABIS adapter is not connected to the production monitoring engine yet.
CI uses synthetic HTML and cookies only. No university credentials or requests are used.

## Setup on an authorized private Linux VM or macOS (for a one-time smoke test)

The same VM/profile must be used for both login and probe. The browser needs a graphical
display. On a cloud VM use a private desktop connection over an SSH tunnel, not a
public VNC/CDP port. Do not run as root. On Linux ensure Chromium sandboxing is supported.

```bash
python -m pip install '.[sabis]'
python -m playwright install chromium
# Linux only, if system dependencies are missing:
# python -m playwright install-deps chromium
python -m gradepulse.sabis login
python -m gradepulse.sabis probe
```

During login, verify the SABIS origin and enter credentials yourself in the browser.
Complete any human verification normally. The process waits for two consistent course
snapshots, then closes the browser. Probe reopens the same private profile independently.
No grades, credentials, raw HTML, URLs, or cookies are printed or exported. Neither
command updates the database or sends Telegram messages.

The default profile is ~/.local/state/gradepulse/sabis-profile. It is separate from
your ordinary Chrome profile. A custom path must be inside a private directory (0700)
outside any repository. Never upload or copy the profile to GitHub. The lock prevents
overlapping profile use. Do not run login and probe simultaneously. If probe reports
AuthenticationRequired, the session has not been retained or has expired; no workaround
is attempted. A browser can lose session-only cookies when closed. Persistent profile
support does not guarantee SABIS session lifetime or Cloudflare acceptance.

## Acceptance gates

- Login reaches the actual /Ders page, with a complete stable snapshot.
- A fresh independent launch using the same profile reaches /Ders without credentials.
- A later probe (after at least 15 minutes) succeeds without human interaction.
- Review the real page's selectors and row identity before enabling database writes.
- Add isolated integration test for data store and notification delivery.
- Verify the actual cloud VM and its cost cap before enabling the 15-minute worker.

Duplicate assessments with the same type and weight use their displayed order because
no stable server assessment ID is available in the provided HTML structure. A reorder
of equal-weight duplicate assessments can be ambiguous; a real page review is required.
Missing course cards may still appear as a stable incomplete snapshot on the initial
read, so do not treat two matching reads as definitive evidence of completeness.
No CAPTCHA solver, stealth settings, challenge replay, or automatic credential submission
is included. Use only the account owner's authorized access.
