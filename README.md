# GREET: Discord Welcome, Goodbye & Boost Bot

Per-server welcome messages, goodbye messages, boost notifications, welcome DMs and generated banners.
Python 3.11+, discord.py 2.x, Pillow, SQLite.

It deliberately does **not** do role assignment, verification, CAPTCHA, anti-raid or
moderation. Those belong to a separate bot (e.g. Vanguard).

## 1. Create the Discord application

1. Open <https://discord.com/developers/applications> and create a **New Application**.
2. **Bot** tab: copy the token (**Reset Token**), then enable **Server Members Intent**.
3. **OAuth2 → URL Generator**: scopes `bot` and `applications.commands`; permissions
   View Channels, Send Messages, Embed Links, Attach Files.
4. Open the generated URL and add the bot to your server.

## 2. Run it locally

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # Windows: copy .env.example .env
# edit .env and set DISCORD_TOKEN (and DEV_GUILD_ID while testing)
python main.py
```

The database and its tables are created automatically on first start.

## 3. Configure a server

All commands require **Manage Server**.

1. `/welcome setup` — pick the channel, edit the text, open the banner studio.
2. `/welcome test` — private preview (`post: True` sends it to the channel).
3. `/welcome toggle` — turn it on. **Both systems start disabled.**

Repeat with `/goodbye setup`.

| Command | Purpose |
|---|---|
| `/welcome setup` / `channel` / `toggle` / `test` | Basics |
| `/welcome message` / `title` / `description` / `footer` / `color` | Text and embed color |
| `/welcome elements` | Show or hide each part of the message |
| `/welcome banner` | Banner studio; upload `background` or import `design` |
| `/welcome logo` | Upload a banner logo (default: server icon) |
| `/welcome dm` | Welcome DM text, up to 5 link buttons, on/off, test |
| `/welcome settings` | Overview; time zone, date format, ignore bots |
| `/goodbye setup` / `channel` / `message` / `banner` / `test` / `toggle` | Goodbye system |

Goodbye footer, color and elements are edited in `/goodbye setup`, and its logo
defaults to the server icon.

### Server boost notifications

Independent from welcome and goodbye: own channel, design and on/off switch.
**Disabled by default.**

1. `/boost setup` — pick the channel and image layout.
2. `/boost test` — private preview (`post: True` sends it to the channel).
3. `/boost toggle` — turn it on.

| Command | Purpose |
|---|---|
| `/boost setup` | Guided panel: channel, image, message, color, preview, on/off |
| `/boost channel` | Dedicated notification channel |
| `/boost message` | Text above the embed, title, description |
| `/boost color` | Embed color |
| `/boost image` | Avatar, your own uploaded image, both, or none |
| `/boost test` | Preview with your own account |
| `/boost toggle` / `settings` | On/off / current configuration |

The default embed is bilingual (English and Moroccan Arabic). The "Booster" and
"Server Boosts" fields are always included. To ping the booster, put `{user}` in
"Text above the embed" (mentions inside an embed do not notify).

How detection works and what it cannot do:

* A notification is sent when a member goes from not boosting to boosting.
  Role, nickname and profile changes are ignored; duplicates are filtered.
* Stopping a boost is recorded silently.
* Discord does not tell bots how many boosts one member has, so the count shown is
  the **server total**. An extra boost from someone already boosting sends nothing.
* Boosts that happen while the bot is offline are not announced afterwards.
* The bot waits 3 seconds before posting so the server total can update.

### Placeholders

| Placeholder | Value |
|---|---|
| `{user}` | Mention (plain name in titles, footers and images) |
| `{username}` / `{display_name}` | Account name / server name of the member |
| `{server}` | Server name |
| `{member_count}` / `{member_number}` | Member count at the time of the event |
| `{account_age}` / `{account_created}` | e.g. `7 years` / creation date |
| `{user_id}` | Discord ID |
| `{boost_count}` / `{boost_level}` | Server boost total / level |
| `{join_date}` / `{join_time}` | Event date and time in the server's time zone |

To add one, see `welcomebot/utils/placeholders.py`.

### Banner studio

Pick a layer (avatar, logo, heading, subheading, username, server name, member number),
then **Edit layer**, **Show / hide layer** or choose a font.

* The default is the GREET design (1344×756). Its header ("GREET • WELCOME BOT") is part
  of the art, for goodbye banners too. Upload your own background, or press
  **GREET art / gradient**, to drop it.
* The server icon sits inside the server name badge; moving the logo layer detaches it.
* Positions are percentages (`50, 50` is the centre). Sizes are pixels on a 1024×450
  canvas and scale with your image size. The GREET art is made for 16:9.
* The `heading` and `subheading` layers hold your custom welcome text.
* **Canvas & colors**: size (400–1920 × 200–1080), gradient, overlay, frame.
* **Export design** gives a JSON file you can import on another server with
  `/welcome banner design:`. Images are not included.
* More fonts: drop `.ttf`/`.otf` files into `welcomebot/assets/fonts` and restart
  (the menu shows the first 25).

## 4. Deploy (persistent hosting)

The SQLite file holds all settings and uploaded images, so it **must live on a
persistent disk**. Run only one instance per token.

### Bot-Hosting (bot-hosting.net)

1. **New deployment → Application → Python**, source **GitHub**. Click **Connect GitHub**
   (needed for a private repository), pick `discord-greet-bot`, branch `main`.
2. **Environment**: add `DISCORD_TOKEN` and check **Secret**. No `.env` file is needed.
3. **Startup**: entry file `main.py` (the default). Python 3.14 works.
4. Start it, then look for `Logged in as ...` in the console.

Settings are saved in `data/welcome.db` inside the deployment. Pulling new commits keeps
it; do not delete the `data` folder, and download a copy now and then as a backup.

### Railway (or any Docker host with a volume)

1. Push this folder to GitHub (`.env` is ignored by git).
2. Create a Railway project from the repository; the `Dockerfile` is used.
3. Add a **Volume** to the service with mount path `/data`.
4. Variables: `DISCORD_TOKEN`, `DATABASE_PATH=/data/welcome.db`.
5. Deploy and check the logs for `Logged in as ...`. No public port is needed.

Plain Docker:

```bash
docker build -t welcome-bot .
docker run -d --restart unless-stopped --env-file .env \
  -e DATABASE_PATH=/data/welcome.db -v welcome-data:/data welcome-bot
```

### Linux VPS

Put the project in `/opt/welcome-bot`, create the virtualenv and `.env` there, create a
`discordbot` user that owns the folder, then:

```bash
sudo cp deploy/welcomebot.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now welcomebot
journalctl -u welcomebot -f
```

**Backup:** stop the bot and copy the `.db` file (and `-wal`/`-shm` files if present).

## 5. Project layout

```
welcomebot/
  app.py, extension.py   standalone runner / plug-in entry point
  commands/              slash commands and gateway events (welcome, goodbye, boost)
  ui/                    modals, buttons, select menus, permission checks
  handlers/              message building and delivery (welcome, goodbye, DM)
  imaging/               Pillow renderer, fonts, upload validation
  database/              SQLite repository and migrations
  config/                environment variables and per-server settings
  utils/                 placeholders, validation, logging
```

Welcome and goodbye share one code path (`handlers/`), differing only in their settings.

### Merging into a bigger bot

Copy the `welcomebot/` folder, add the requirements, then:

```python
intents.members = True
bot.welcome_database_path = "data/bot.db"   # may be shared: tables start with welcome_
await bot.load_extension("welcomebot.extension")
```

The extension adds the `/welcome`, `/goodbye` and `/boost` groups and three member listeners.

## 6. Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

The tests run offline: a real discord.py command tree with the network replaced.
They do not replace a check on a real server.

## Troubleshooting

| Symptom | Fix |
|---|---|
| "Enable 'Server Members Intent'" at start | Developer Portal → Bot → enable it |
| Slash commands missing | Set `DEV_GUILD_ID`, or wait for global sync and restart Discord |
| Nothing posted on join | `/welcome settings`: enabled? channel set? Check the logs |
| No banner | Give the bot **Attach Files** in that channel |
| No DM | The member has DMs closed (normal) |
| Bot accounts not welcomed | `/welcome settings ignore_bots: False` |

## Limits

* Emoji and symbols that no bundled font supports are left out of banner images
  (they still show in the message text). CJK text needs a CJK font added to the fonts folder.
* Only the joining or leaving member can be pinged; `@everyone` and role mentions never ping.
* `{member_number}` is the member count at join time, not a permanent ID.

Font licences are in `welcomebot/assets/fonts`.
