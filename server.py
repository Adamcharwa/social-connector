"""
Social Connector: a self-hosted remote MCP server that gives Claude a cloud
browser logged into your Facebook, Instagram, X, LinkedIn and Reddit accounts.

Claude drives it like a regular browser (open, read, click, type, screenshot),
but the browser runs on your server, so it also works from the Claude mobile app.
"""

import asyncio
import json
import mimetypes
import os
import random
import urllib.parse
import urllib.request
from pathlib import Path

from mcp.server.fastmcp import FastMCP, Image
from mcp.server.transport_security import TransportSecuritySettings
from playwright.async_api import Browser, BrowserContext, Page, async_playwright
from playwright.async_api import Error as PlaywrightError

SECRET = os.environ.get("CONNECTOR_SECRET", "")
if len(SECRET) < 24:
    raise SystemExit("Set CONNECTOR_SECRET to a random string of 24+ characters.")

SESSIONS_DIR = Path(os.environ.get("SESSIONS_DIR", "sessions"))
SESSIONS_DIR.mkdir(parents=True, exist_ok=True)

PLATFORMS = {
    "facebook": "https://www.facebook.com/",
    "instagram": "https://www.instagram.com/",
    "x": "https://x.com/home",
    "linkedin": "https://www.linkedin.com/feed/",
    "reddit": "https://www.reddit.com/",
}

USER_AGENT = os.environ.get(
    "USER_AGENT",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
)

MAX_CHARS_LIMIT = 50_000
MAX_UPLOAD_BYTES = 25 * 1024 * 1024  # 25 MB
NAV_TIMEOUT_MS = 45_000

mcp = FastMCP(
    "social-connector",
    host="0.0.0.0",
    port=int(os.environ.get("PORT", "8000")),
    # The secret in the URL path is the password for this connector.
    streamable_http_path=f"/{SECRET}/mcp",
    stateless_http=True,
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)

_pw = None
_browser: Browser | None = None
_contexts: dict[str, BrowserContext] = {}
_pages: dict[str, Page] = {}
_lock = asyncio.Lock()


def _check(platform: str) -> str:
    platform = platform.lower().strip()
    if platform not in PLATFORMS:
        raise ValueError(
            f"Unknown platform '{platform}'. Use one of: {', '.join(PLATFORMS)}"
        )
    return platform


def _check_url(url: str) -> str:
    """Allow only http(s) URLs, so file://, chrome:// and similar schemes can never
    be used to read files on the server (such as the saved login sessions)."""
    url = url.strip()
    if urllib.parse.urlsplit(url).scheme.lower() not in ("http", "https"):
        raise ValueError("Only http:// and https:// URLs are allowed.")
    return url


def _clamp_chars(max_chars: int) -> int:
    return max(500, min(int(max_chars), MAX_CHARS_LIMIT))


async def _page(platform: str) -> Page:
    global _pw, _browser
    if _browser is not None and not _browser.is_connected():
        # The browser crashed or was killed: start fresh instead of failing forever.
        _browser = None
        _contexts.clear()
        _pages.clear()
    if _pw is None:
        _pw = await async_playwright().start()
    if _browser is None:
        _browser = await _pw.chromium.launch(
            headless=True,
            executable_path=os.environ.get("CHROME_PATH") or None,
            args=["--disable-blink-features=AutomationControlled"],
        )
    if platform not in _contexts:
        state = SESSIONS_DIR / f"{platform}.json"
        _contexts[platform] = await _browser.new_context(
            storage_state=str(state) if state.exists() else None,
            user_agent=USER_AGENT,
            viewport={"width": 1280, "height": 900},
            locale="en-US",
        )
    if platform not in _pages or _pages[platform].is_closed():
        page = await _contexts[platform].new_page()
        page.set_default_navigation_timeout(NAV_TIMEOUT_MS)
        _pages[platform] = page
    return _pages[platform]


async def _goto(page: Page, url: str) -> None:
    await page.goto(_check_url(url), wait_until="domcontentloaded")
    await _settle(page)


async def _save(platform: str) -> None:
    # Keep refreshed cookies so logins survive restarts. Write to a temp file and
    # rename, so a crash mid-write can never leave a corrupt session file behind.
    final = SESSIONS_DIR / f"{platform}.json"
    tmp = final.with_suffix(".json.tmp")
    await _contexts[platform].storage_state(path=str(tmp))
    os.replace(tmp, final)


async def _human_pause(lo: float = 0.6, hi: float = 1.8) -> None:
    await asyncio.sleep(random.uniform(lo, hi))


async def _settle(page: Page) -> None:
    try:
        await page.wait_for_load_state("networkidle", timeout=6000)
    except PlaywrightError:
        # Busy feeds never go fully idle; the DOM is already loaded, so carry on.
        return


SNAPSHOT_JS = """
(max) => {
  const sel = 'a[href], button, input, textarea, select, [role=button], [role=link],'
            + '[role=textbox], [role=tab], [role=menuitem], [contenteditable=true]';
  const out = [];
  document.querySelectorAll('[data-mcp-ref]').forEach(e => e.removeAttribute('data-mcp-ref'));
  let n = 0;
  for (const el of document.querySelectorAll(sel)) {
    const r = el.getBoundingClientRect();
    const st = getComputedStyle(el);
    if (r.width < 2 || r.height < 2 || st.visibility === 'hidden' || st.display === 'none') continue;
    if (r.bottom < 0 || r.top > innerHeight * 2) continue;
    const label = (el.getAttribute('aria-label') || el.innerText || el.value ||
                   el.getAttribute('placeholder') || el.getAttribute('title') ||
                   el.getAttribute('alt') || '').trim().replace(/\\s+/g, ' ').slice(0, 90);
    const role = el.getAttribute('role') || (el.isContentEditable ? 'editor' : el.tagName.toLowerCase());
    if (!label && !['input', 'textarea', 'editor', 'textbox'].includes(role)) continue;
    n += 1;
    el.setAttribute('data-mcp-ref', String(n));
    out.push(`[${n}] ${role}: ${label}`);
    if (n >= max) break;
  }
  return out.join('\\n');
}
"""


async def _snapshot(page: Page, max_items: int = 150) -> str:
    items = await page.evaluate(SNAPSHOT_JS, max_items)
    return f"URL: {page.url}\nTitle: {await page.title()}\n\nClickable/typeable elements:\n{items}"


@mcp.tool()
async def list_platforms() -> str:
    """Show supported platforms and whether a saved login session exists for each."""
    lines = []
    for p in PLATFORMS:
        saved = (SESSIONS_DIR / f"{p}.json").exists()
        lines.append(f"{p}: {'session saved' if saved else 'NOT logged in'}")
    return "\n".join(lines)


@mcp.tool()
async def open_page(platform: str, url: str = "") -> str:
    """Open a URL (or the platform's home feed if url is empty) in that platform's
    logged-in browser tab. Returns the list of clickable elements with [ref] numbers."""
    platform = _check(platform)
    async with _lock:
        page = await _page(platform)
        await _goto(page, url or PLATFORMS[platform])
        await _save(platform)
        return await _snapshot(page)


SEARCH_URLS = {
    ("facebook", "posts"): "https://www.facebook.com/search/posts/?q={q}",
    ("facebook", "people"): "https://www.facebook.com/search/people/?q={q}",
    ("facebook", "pages"): "https://www.facebook.com/search/pages/?q={q}",
    ("facebook", "groups"): "https://www.facebook.com/search/groups/?q={q}",
    ("instagram", "posts"): "https://www.instagram.com/explore/search/keyword/?q={q}",
    ("instagram", "people"): "https://www.instagram.com/explore/search/keyword/?q={q}",
    ("instagram", "hashtag"): "https://www.instagram.com/explore/tags/{tag}/",
    ("x", "posts"): "https://x.com/search?q={q}&f=live",
    ("x", "top"): "https://x.com/search?q={q}&f=top",
    ("x", "people"): "https://x.com/search?q={q}&f=user",
    (
        "linkedin",
        "posts",
    ): "https://www.linkedin.com/search/results/content/?keywords={q}&sortBy=%22date_posted%22",
    (
        "linkedin",
        "people",
    ): "https://www.linkedin.com/search/results/people/?keywords={q}",
    (
        "linkedin",
        "companies",
    ): "https://www.linkedin.com/search/results/companies/?keywords={q}",
    ("linkedin", "jobs"): "https://www.linkedin.com/jobs/search/?keywords={q}",
    ("reddit", "posts"): "https://www.reddit.com/search/?q={q}&sort=new",
    ("reddit", "top"): "https://www.reddit.com/search/?q={q}&sort=top&t=week",
    ("reddit", "communities"): "https://www.reddit.com/search/?q={q}&type=communities",
    ("reddit", "people"): "https://www.reddit.com/search/?q={q}&type=users",
}


@mcp.tool()
async def search(
    platform: str, query: str, kind: str = "posts", max_chars: int = 8000
) -> str:
    """Search a platform and return the visible results text.
    kind options — facebook: posts, people, pages, groups; instagram: posts, people,
    hashtag; x: posts (latest), top, people; linkedin: posts (latest), people,
    companies, jobs; reddit: posts (new), top (this week), communities, people.
    Use scroll + read_page afterwards for more results."""
    platform = _check(platform)
    if not query.strip():
        raise ValueError("query must not be empty.")
    template = SEARCH_URLS.get((platform, kind.lower().strip()))
    if not template:
        kinds = [k for p, k in SEARCH_URLS if p == platform]
        raise ValueError(f"For {platform}, kind must be one of: {', '.join(kinds)}")
    url = template.format(
        q=urllib.parse.quote(query.strip()),
        tag=urllib.parse.quote(query.strip().lstrip("#").replace(" ", "")),
    )
    async with _lock:
        page = await _page(platform)
        await _goto(page, url)
        await _human_pause(1.5, 3.0)
        await _save(platform)
        text = await page.inner_text("body")
        return f"URL: {page.url}\n\n{text[: _clamp_chars(max_chars)]}"


FACTS_JS = r"""
() => {
  const hrefs = [...document.querySelectorAll('a[href]')].map(a => a.href);
  const uniq = xs => [...new Set(xs)];
  const pick = re => uniq(hrefs.filter(h => re.test(h)));
  const text = document.body ? document.body.innerText : '';
  const scripts = [...document.scripts].map(s => s.src).filter(Boolean)
    .concat([...document.querySelectorAll('iframe[src]')].map(f => f.src));
  const widgetRe = /tawk|tidio|intercom|crisp|zendesk|zopim|freshchat|livechat|hubspot|drift|botpress|voiceflow|chatbase|landbot|manychat|wati|respond\.io|zoko|interakt|gallabox|chatwoot|olark|smartsupp|jivo|kommunicate|ada\.cx|elfsight|getbutton|joinchat|chaty|wa-widget|whatsapp-widget|dialogflow|chatgpt|openai|ai-?assistant|chatbot/i;
  const globals = ['Tawk_API','Intercom','$crisp','tidioChatApi','zE','fcWidget','HubSpotConversations',
    'botpressWebChat','voiceflow','chatbase','Landbot','LiveChatWidget','jivo_api','chatwootSDK','Kommunicate']
    .filter(g => typeof window[g] !== 'undefined');
  return {
    title: document.title,
    emails: uniq((text.match(/[\w.+-]+@[\w-]+\.[\w.-]+/g) || []).concat(pick(/^mailto:/i).map(h => h.slice(7).split('?')[0]))),
    phones: uniq((text.match(/(?:\+?966|00966|0)\s?5\d[\d\s-]{7,9}|9200[\d\s-]{5,7}|8001[\d\s-]{6,8}/g) || [])
      .concat(pick(/^tel:/i).map(h => decodeURIComponent(h.slice(4))))).map(s => s.replace(/\s+/g, ' ').trim()),
    whatsapp: pick(/wa\.me|api\.whatsapp\.com|whatsapp\.com\/send/i),
    instagram: pick(/instagram\.com/i), x: pick(/(twitter|x)\.com\//i), snapchat: pick(/snapchat\.com/i),
    tiktok: pick(/tiktok\.com/i), linkedin: pick(/linkedin\.com/i), facebook: pick(/facebook\.com/i),
    youtube: pick(/youtube\.com|youtu\.be/i), maps: pick(/google\.[a-z.]+\/maps|maps\.app\.goo\.gl|goo\.gl\/maps/i),
    big_images: [...document.images].filter(i => i.naturalWidth >= 300).length,
    chat_widgets: uniq(scripts.filter(s => widgetRe.test(s)).map(s => s.split('?')[0])).concat(globals),
    fal_mentions: uniq((text.match(/(?:رخصة\s*فال|فال|FAL|ترخيص)[^\n]{0,40}/gi) || [])).slice(0, 5),
    branch_mentions: uniq((text.match(/[^\n]{0,30}(?:فرع|فروع|branch|branches)[^\n]{0,40}/gi) || [])).slice(0, 8),
  };
}
"""


@mcp.tool()
async def page_facts(platform: str, url: str) -> str:
    """Open a business website and extract contact facts: emails, phones, WhatsApp links,
    social profiles, Google Maps (branch) links, number of large images, FAL licence and
    branch mentions, and any chat/chatbot widget scripts detected on the page.
    Phone and licence patterns are tuned for Saudi Arabia (+966, 9200, 8001, FAL)."""
    platform = _check(platform)
    async with _lock:
        page = await _page(platform)
        await _goto(page, url)
        # Scroll so lazy footers, images and chat widgets load.
        for _ in range(4):
            await page.mouse.wheel(0, 2500)
            await asyncio.sleep(0.8)
        await asyncio.sleep(3)
        facts = await page.evaluate(FACTS_JS)
        facts["url"] = page.url
        return json.dumps(facts, ensure_ascii=False, indent=1)


@mcp.tool()
async def snapshot(platform: str) -> str:
    """List the current page's clickable/typeable elements with [ref] numbers.
    Call this again after the page changes; refs are only valid for the latest snapshot."""
    platform = _check(platform)
    async with _lock:
        return await _snapshot(await _page(platform))


@mcp.tool()
async def read_page(platform: str, max_chars: int = 8000) -> str:
    """Return the visible text of the current page (posts, comments, DMs, profiles)."""
    platform = _check(platform)
    async with _lock:
        page = await _page(platform)
        text = await page.inner_text("body")
        return f"URL: {page.url}\n\n{text[: _clamp_chars(max_chars)]}"


@mcp.tool()
async def click(platform: str, ref: int) -> str:
    """Click the element with the given [ref] number from the latest snapshot."""
    platform = _check(platform)
    async with _lock:
        page = await _page(platform)
        await _human_pause()
        await page.locator(f'[data-mcp-ref="{ref}"]').first.click(timeout=10000)
        await _settle(page)
        await _save(platform)
        return await _snapshot(page)


@mcp.tool()
async def type_text(
    platform: str, ref: int, text: str, press_enter: bool = False
) -> str:
    """Type text into the input/editor with the given [ref] number, at human speed."""
    platform = _check(platform)
    async with _lock:
        page = await _page(platform)
        el = page.locator(f'[data-mcp-ref="{ref}"]').first
        await el.click(timeout=10000)
        await _human_pause(0.3, 0.8)
        await page.keyboard.type(text, delay=random.randint(25, 70))
        if press_enter:
            await _human_pause(0.3, 0.8)
            await page.keyboard.press("Enter")
            await _settle(page)
        await _save(platform)
        return await _snapshot(page)


@mcp.tool()
async def press_key(platform: str, key: str) -> str:
    """Press a keyboard key, e.g. Enter, Escape, Tab, PageDown, Control+Enter."""
    platform = _check(platform)
    async with _lock:
        page = await _page(platform)
        await page.keyboard.press(key)
        await _settle(page)
        return await _snapshot(page)


@mcp.tool()
async def scroll(platform: str, direction: str = "down", screens: int = 1) -> str:
    """Scroll the page up or down by a number of screens (1-10) to load more posts."""
    platform = _check(platform)
    direction = direction.lower().strip()
    if direction not in ("up", "down"):
        raise ValueError("direction must be 'up' or 'down'.")
    async with _lock:
        page = await _page(platform)
        dy = 850 * max(1, min(screens, 10)) * (-1 if direction == "up" else 1)
        await page.mouse.wheel(0, dy)
        await _human_pause(1.0, 2.0)
        return await _snapshot(page)


def _download(url: str) -> tuple[bytes, str]:
    """Download url into memory with a timeout and a size cap.
    Returns the bytes and the server's content type."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = resp.read(MAX_UPLOAD_BYTES + 1)
        mime = resp.headers.get_content_type()
    if len(data) > MAX_UPLOAD_BYTES:
        raise ValueError(
            f"Image is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB."
        )
    if not data:
        raise ValueError("The image URL returned an empty file.")
    return data, mime


@mcp.tool()
async def upload_image(platform: str, ref: int, image_url: str) -> str:
    """Download an image from image_url and attach it to the file input with [ref]
    (needed for Instagram posts and image posts on other platforms). If the upload
    button is not a file input, click it first and snapshot again to find the input."""
    platform = _check(platform)
    image_url = _check_url(image_url)
    data, mime = await asyncio.to_thread(_download, image_url)
    suffix = (
        Path(urllib.parse.urlsplit(image_url).path).suffix
        or mimetypes.guess_extension(mime)
        or ".jpg"
    )
    if not mime.startswith(("image/", "video/")):
        mime = mimetypes.guess_type(f"x{suffix}")[0] or "image/jpeg"
    # Hand the bytes to the browser directly. (A temp file deleted right after
    # set_input_files can reach the site as an empty upload.)
    payload = {"name": f"upload{suffix}", "mimeType": mime, "buffer": data}
    async with _lock:
        page = await _page(platform)
        el = page.locator(f'[data-mcp-ref="{ref}"]').first
        if await el.evaluate("e => e.tagName === 'INPUT' && e.type === 'file'"):
            await el.set_input_files(payload)
        else:
            async with page.expect_file_chooser(timeout=10000) as fc:
                await el.click()
            await (await fc.value).set_files(payload)
        await _settle(page)
        return await _snapshot(page)


@mcp.tool()
async def screenshot(platform: str) -> Image:
    """Take a screenshot of the current page so you can see it."""
    platform = _check(platform)
    async with _lock:
        page = await _page(platform)
        return Image(data=await page.screenshot(type="jpeg", quality=60), format="jpeg")


@mcp.tool()
async def logout_session(platform: str) -> str:
    """Delete the saved login session for a platform."""
    platform = _check(platform)
    async with _lock:
        if platform in _contexts:
            await _contexts.pop(platform).close()
            _pages.pop(platform, None)
        (SESSIONS_DIR / f"{platform}.json").unlink(missing_ok=True)
        return f"{platform} session deleted."


if __name__ == "__main__":
    # Never print the full secret: container logs are often shared when debugging.
    masked = f"{SECRET[:4]}…{SECRET[-4:]}"
    print(
        json.dumps(
            {"connector_path": f"/{masked}/mcp", "note": "full secret is in .env"}
        )
    )
    mcp.run(transport="streamable-http")
