"""
One-time login helper. Run it on your own computer (it opens a visible browser):

    python login.py linkedin

Log in normally, including any OTP or 2FA step. The script waits until the
platform's login cookie appears, then saves sessions/<platform>.json and closes
by itself. Upload that file to the server's sessions/ folder.

The saved file contains your login cookies: treat it like a password.
"""

import os
import sys
import time
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

PLATFORMS = {
    "facebook": "https://www.facebook.com/login",
    "instagram": "https://www.instagram.com/accounts/login/",
    "x": "https://x.com/i/flow/login",
    "linkedin": "https://www.linkedin.com/login",
    "reddit": "https://www.reddit.com/login/",
}

# Cookie each platform sets only after a successful login.
LOGIN_COOKIE = {
    "facebook": "c_user",
    "instagram": "sessionid",
    "x": "auth_token",
    "linkedin": "li_at",
    "reddit": "reddit_session",
}

TIMEOUT_SECONDS = 600


def main() -> None:
    if len(sys.argv) != 2 or sys.argv[1].lower() not in PLATFORMS:
        sys.exit(f"Usage: python login.py <{'|'.join(PLATFORMS)}>")

    platform = sys.argv[1].lower()
    out = Path("sessions") / f"{platform}.json"
    out.parent.mkdir(exist_ok=True)

    with sync_playwright() as p:
        # Prefer the regular Google Chrome app (some sites refuse "Chrome for Testing").
        try:
            browser = p.chromium.launch(channel="chrome", headless=False)
        except PlaywrightError:
            browser = p.chromium.launch(headless=False)
        context = browser.new_context(viewport={"width": 1280, "height": 900})
        context.new_page().goto(PLATFORMS[platform])
        print(
            f"Log in to {platform} in the browser window. Waiting (up to 10 minutes)..."
        )

        deadline = time.time() + TIMEOUT_SECONDS
        while time.time() < deadline:
            if any(c["name"] == LOGIN_COOKIE[platform] for c in context.cookies()):
                break
            time.sleep(2)
        else:
            browser.close()
            sys.exit(
                "Login not detected within 10 minutes. Nothing was saved; run it again."
            )

        # Let the site finish setting its remaining cookies.
        time.sleep(5)
        context.storage_state(path=str(out))
        browser.close()

    try:
        os.chmod(out, 0o600)  # owner-only; has no effect on Windows
    except OSError:
        pass
    print(f"Login saved to {out}. Upload it to the server's sessions/ folder.")


if __name__ == "__main__":
    main()
