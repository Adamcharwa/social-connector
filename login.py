"""
One-time login helper. Run on your laptop (it opens a real browser window):

    python login.py linkedin

Log in normally (including OTP/2FA), then press Enter in the terminal.
The session is saved to sessions/<platform>.json — upload that file to the
server's sessions/ folder.
"""

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

PLATFORMS = {
    "facebook": "https://www.facebook.com/login",
    "instagram": "https://www.instagram.com/accounts/login/",
    "x": "https://x.com/i/flow/login",
    "linkedin": "https://www.linkedin.com/login",
    "reddit": "https://www.reddit.com/login/",
}

if len(sys.argv) != 2 or sys.argv[1] not in PLATFORMS:
    sys.exit(f"Usage: python login.py <{'|'.join(PLATFORMS)}>")

platform = sys.argv[1]
out = Path("sessions") / f"{platform}.json"
out.parent.mkdir(exist_ok=True)

with sync_playwright() as p:
    browser = p.chromium.launch(headless=False)
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    context.new_page().goto(PLATFORMS[platform])
    input(f"Log in to {platform} in the browser window, then press Enter here... ")
    context.storage_state(path=str(out))
    browser.close()

print(f"Saved {out}. Upload it to the server's sessions/ folder.")
