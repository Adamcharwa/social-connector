# Social Connector (FB · IG · X · LinkedIn · Reddit)

Claude ke liye apna connector. Browser aapke **server** par chalta hai, is liye
Claude **phone app** se aapke accounts chala sakta hai. Na Chrome kholna, na API keys.

```
Phone (Claude app) → Connector (aapka server) → Headless Chrome → FB/IG/X/LinkedIn/Reddit
```

## Claude ko kaun se tools milte hain
| Tool | Kaam |
|---|---|
| `list_platforms` | Kis platform mein login hai |
| `open_page` | Feed, profile ya koi bhi URL kholna |
| `search` | Posts, logon, pages, groups, communities ya jobs search karna |
| `snapshot` | Page ke buttons/boxes ki list, [number] ke saath |
| `read_page` | Page ka text padhna (posts, comments, DMs) |
| `click` / `type_text` / `press_key` / `scroll` | Chrome jaisa control |
| `upload_image` | Image URL se post mein photo lagana (Instagram ke liye zaroori) |
| `screenshot` | Page dekhna |
| `logout_session` | Saved login delete karna |

---

## Setup (ek dafa, ~30 minute)

### Step 1: Server lein
Koi bhi Linux VPS, kam az kam **2 GB RAM** (Hostinger, DigitalOcean, Contabo; ~$5–10/mahina).
Ubuntu 24.04+ chunein. Server par Nginx hona chahiye (Step 3).

### Step 2: Domain set karein
Apne domain ke DNS mein ek **A record** banayein:
`mcp.nuvxor.com` → aapke server ka IP

### Step 3: Server par install karein (Nginx pehle se chal raha ho)
```bash
cd ~/social-connector
echo "CONNECTOR_SECRET=$(openssl rand -hex 24)" > .env && chmod 600 .env
docker compose up -d --build
cp deploy/nginx-mcp.conf /etc/nginx/sites-available/mcp.nuvxor.com
ln -s /etc/nginx/sites-available/mcp.nuvxor.com /etc/nginx/sites-enabled/
nginx -t && systemctl reload nginx
apt install -y certbot python3-certbot-nginx
certbot --nginx -d mcp.nuvxor.com
```
Connector sirf `127.0.0.1:8090` par chalta hai; bahar se sirf Nginx (HTTPS) ke zariye pohanch hoti hai.

### Step 4: Accounts login karein (laptop par, sirf ek dafa)
```bash
pip install playwright && playwright install chromium
python login.py linkedin     # test browser khulega → login + OTP → khud save ho kar band hoga
python login.py x
python login.py reddit
python login.py facebook
python login.py instagram
```
Ab `sessions/` folder ki files server par upload karein:
```bash
scp sessions/*.json root@SERVER_IP:~/social-connector/sessions/
```

### Step 5: Claude mein connector add karein
claude.ai (computer ya phone browser) → **Settings → Connectors → Add custom connector**
- Name: `Social Connector`
- URL: `https://mcp.nuvxor.com/<CONNECTOR_SECRET>/mcp`

Add hone ke baad yeh Claude phone app mein khud aa jayega.

### Step 6: Phone se use karein
- "LinkedIn par yeh post kar do: ..."
- "Reddit par r/smallbusiness ki top 5 posts padh kar batao"
- "X par mere latest tweet ke replies dikhao"
- "Instagram par yeh image post karo, caption: ..."

---

## Zaroori hidayat
- **Secret URL hi password hai.** Kisi ko na dein. Leak ho jaye to `.env` mein secret badlein aur `docker compose up -d` chalayein.
- **Ban se bachein:** din mein thodi posts, auto-replies kam. Meta (FB/IG) aur LinkedIn automation par sakht hain.
- **Session expire ho jaye** (`list_platforms` "NOT logged in" dikhaye, ya page par login screen aaye) to Step 4 dobara us platform ke liye karein.
- `sessions/` folder mein aapke logins hain. Isay git mein commit na karein (`.gitignore` mein pehle se hai).
