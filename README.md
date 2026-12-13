# Social Connector

**A self-hosted MCP server that lets Claude use your Facebook, Instagram, X, LinkedIn and Reddit accounts through a cloud browser.**

No official APIs, no developer apps, no API keys. The browser runs on *your* server with *your* saved logins, so Claude can read, search and post for you, including from the **Claude mobile app**, where browser extensions don't exist.

```
Claude (web, desktop or phone)  ──HTTPS──▶  Social Connector (your server)  ──▶  Headless Chrome  ──▶  FB · IG · X · LinkedIn · Reddit
```

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![MCP](https://img.shields.io/badge/protocol-MCP-purple)

---

## Why

- **Works from your phone.** Claude's Chrome extension only runs on a desktop. This connector runs on a server, so it works wherever Claude does.
- **No API approval.** Meta, X and LinkedIn APIs need app reviews, paid tiers or partner status. This uses your normal logged-in session instead.
- **Yours.** Self-hosted, a few hundred lines of Python, MIT licensed. Your cookies never leave your server.

## Tools Claude gets

| Tool | What it does |
|---|---|
| `list_platforms` | Shows which platforms have a saved login |
| `open_page` | Opens the home feed, a profile, or any `http(s)` URL |
| `search` | Searches posts, people, pages, groups, communities or jobs |
| `snapshot` | Lists the page's buttons and inputs, each with a `[ref]` number |
| `read_page` | Returns the page's visible text (posts, comments, DMs, profiles) |
| `click` / `type_text` / `press_key` / `scroll` | Browser control, with human-like pauses and typing speed |
| `upload_image` | Attaches an image from a URL to a post (needed for Instagram) |
| `page_facts` | Extracts contact details, social links and chat widgets from a business website |
| `screenshot` | Shows Claude what the page looks like |
| `logout_session` | Deletes a platform's saved login |

Search kinds per platform:

| Platform | `kind` values |
|---|---|
| Facebook | `posts`, `people`, `pages`, `groups` |
| Instagram | `posts`, `people`, `hashtag` |
| X | `posts` (latest), `top`, `people` |
| LinkedIn | `posts` (latest), `people`, `companies`, `jobs` |
| Reddit | `posts` (new), `top` (this week), `communities`, `people` |

---

## Setup (about 30 minutes, once)

### Requirements
- A Linux VPS with **2 GB RAM or more** (Hetzner, DigitalOcean, Contabo, Hostinger…), Ubuntu 24.04 recommended
- Docker with the Compose plugin, and Nginx
- A domain or subdomain you control
- Python 3.11+ on your own computer (for the one-time login step)

### 1. Point a subdomain at your server
Create a DNS **A record**, for example `mcp.example.com` → your server's IP address.

### 2. Install on the server
```bash
git clone https://github.com/Adamcharwa/social-connector.git
cd social-connector

# The secret becomes part of the connector URL, so it acts as the password.
echo "CONNECTOR_SECRET=$(openssl rand -hex 24)" > .env && chmod 600 .env
docker compose up -d --build
```
The container listens only on `127.0.0.1:8090`. It is reachable from outside only through Nginx over HTTPS.

### 3. Put Nginx and HTTPS in front
```bash
sed 's/mcp.example.com/YOUR.SUBDOMAIN/g' deploy/nginx-mcp.conf | sudo tee /etc/nginx/sites-available/social-connector
sudo ln -s /etc/nginx/sites-available/social-connector /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d YOUR.SUBDOMAIN
```

### 4. Log in to your accounts (on your own computer, once per platform)
```bash
pip install playwright && playwright install chromium
python login.py linkedin    # a browser opens; log in (OTP/2FA included); it saves and closes by itself
python login.py x
python login.py reddit
python login.py facebook
python login.py instagram
```
Then copy the saved sessions to the server:
```bash
scp sessions/*.json user@YOUR_SERVER:~/social-connector/sessions/
```
Logging in from your own computer means the platform sees a normal login from a familiar device and IP, which avoids most security checkpoints.

### 5. Add the connector to Claude
On claude.ai: **Settings → Connectors → Add custom connector**
- **Name:** `Social Connector`
- **URL:** `https://YOUR.SUBDOMAIN/<CONNECTOR_SECRET>/mcp`

Once added, it is also available in the Claude mobile app.

### 6. Try it
- *"Post this on LinkedIn: …"*
- *"Read the top 5 posts in r/smallbusiness this week and summarize them."*
- *"Show me the replies to my latest post on X."*
- *"Post this image on Instagram with the caption: …"*

---

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `CONNECTOR_SECRET` | *(required, 24+ chars)* | Secret path segment; whoever has the URL controls the connector |
| `SESSIONS_DIR` | `sessions` (`/app/sessions` in Docker) | Where login sessions are stored |
| `PORT` | `8000` | Port inside the container |
| `CHROME_PATH` | Playwright's Chromium | Use a different Chrome/Chromium binary |
| `USER_AGENT` | Recent desktop Chrome | Override the browser's user agent |

## Security

- **The connector URL is the password.** Don't share it, and don't post it in issues or screenshots. If it leaks, change `CONNECTOR_SECRET` in `.env` and run `docker compose up -d`.
- **`sessions/*.json` files are your logged-in cookies.** Anyone with them is logged in as you. They are git-ignored and docker-ignored; keep them that way.
- Only `http://` and `https://` URLs can be opened or downloaded, so the browser can't be pointed at files on the server.
- The server never prints the full secret in its logs, and the Nginx config keeps the secret path out of access logs.

Found a vulnerability? See [SECURITY.md](SECURITY.md).

## Responsible use

This tool automates *your own* accounts. Platform terms of service apply to you, and Meta (Facebook/Instagram) and LinkedIn are strict about automation:

- Keep volume human: a few posts a day, few automated replies, no mass messaging or scraping.
- Expect sessions to expire sometimes. When `list_platforms` says `NOT logged in`, or a page shows a login screen, run step 4 again for that platform.
- Don't use it for spam, harassment, or collecting other people's data.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `NOT logged in` / login screen appears | Session expired: redo step 4 for that platform and re-upload the file |
| Claude says the connector can't be reached | `docker compose ps`, `docker compose logs -f`, and check `sudo nginx -t` |
| Pages load slowly or time out | Give the server more RAM; `shm_size: 1gb` in `docker-compose.yml` is required for Chrome |
| A `[ref]` clicks the wrong thing | Refs are only valid for the latest `snapshot`; take a new one after the page changes |

## Contributing

Issues and pull requests are welcome, especially new platforms, better selectors, and search kinds. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE) © 2026 Muhammad Nouman Haider ([Nuvxor](https://nuvxor.com))
