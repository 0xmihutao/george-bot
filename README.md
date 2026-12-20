# George: a personal assistant on Claude Code + Telegram

George is a personal assistant that runs as a long-lived [Claude Code](https://docs.claude.com/en/docs/claude-code) session. You talk to it over Telegram. It can:

- Triage your Gmail inboxes, file statements and bills, and log important events.
- Keep your todos and goals moving, and only message you when it needs a decision.
- Read your Google Calendar and create events on it.
- Use your shared Telegram location to tell you when to leave, with the exact transit route and a weather check.
- Log meals and workouts against daily targets.
- Transcribe voice notes locally.

All personal data stays in this folder, and the sensitive parts are gitignored. The repo ships with tools, instructions and empty templates only.

```
.
├── AGENTS.md                      # George's instructions (template: fill in "About me")
├── CLAUDE.md                      # points Claude Code at AGENTS.md
├── .claude/
│   ├── settings.json              # pre-approved read-only tool commands
│   └── skills/check-work/SKILL.md # the recurring "check work" routine
├── tools/
│   ├── gmail.py                   # read-only Gmail (multi-account) + OAuth helper
│   ├── gdrive.py                  # read-only Drive search/download
│   ├── gcal.py                    # Calendar list/push/delete (tagged, idempotent)
│   ├── next_move.py               # location + next event -> leave-by times & routes
│   ├── telegram.py                # Bot API send/inbox (for runs without the channel)
│   ├── transcribe.py              # local voice-note transcription (faster-whisper)
│   └── patches/                   # Telegram plugin patch that adds location support
├── life_ops/                      # per-project workspaces, places, reminders
├── healthcare/ finance/ identity/ # sensitive docs (gitignored except log.txt)
├── todo.txt  goals.txt
└── secrets/                       # credentials & tokens (gitignored)
```

---

## Setup

### 0. Prerequisites
- macOS or Linux with Python 3.11+, `git`, [Bun](https://bun.sh) (used by the Telegram plugin) and `ffmpeg` (for voice notes): `brew install python git ffmpeg oven-sh/bun/bun`
- [Claude Code](https://docs.claude.com/en/docs/claude-code/setup): `npm install -g @anthropic-ai/claude-code`, then run `claude` once and sign in.
- A Google account, a Telegram account, and optionally Google Chrome with the [Claude in Chrome](https://claude.ai/chrome) extension.

### 1. Clone and install
```bash
git clone <this repo> ~/src/george && cd ~/src/george
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

### 2. Make it yours
- Edit `AGENTS.md`: fill in every `<...>` placeholder, especially **About me** (name, home, how you get around, work hours, gyms, goals).
- Edit `life_ops/places/known_places.json`. The `Home` entry is required. Add the places you go often with approximate lat/lon. Keys are address substrings matched against calendar event locations.
- `tools/gcal.py` assumes the `America/Los_Angeles` timezone (`TZ`). Change it if you live elsewhere.
- `tools/next_move.py` calls transit "muni" (San Francisco). It works with any transit system Google Maps covers. Only the label is SF-specific.

### 3. Google APIs (Gmail, Drive, Calendar)
1. In the [Google Cloud console](https://console.cloud.google.com/), create a project.
2. Enable the **Gmail API**, **Google Drive API** and **Google Calendar API**.
3. Under **APIs & Services → OAuth consent screen**, choose External and add yourself as a test user.
4. Under **Credentials → Create credentials → OAuth client ID**, choose **Desktop app** and download the JSON. Save it as `secrets/credentials.json`.
5. Authorize each account under a short nickname. This opens a browser:
   ```bash
   .venv/bin/python tools/gmail.py auth personal --email you@gmail.com --drive --calendar
   .venv/bin/python tools/gmail.py auth work --email you@work.com      # optional, more accounts
   .venv/bin/python tools/gmail.py accounts
   ```
   Tokens are saved to `secrets/tokens/<nickname>.json` (mode 600). Gmail and Drive access is read-only. Calendar access can read and write events.
6. Tell `next_move.py` which account holds your calendar: `export GEORGE_ACCOUNT=personal`, or pass `--account`.

> Tokens for apps in "Testing" mode expire after about 7 days. If you see token errors, re-run the `auth` command. Publishing the consent screen (no verification is needed for personal use) avoids this.

### 4. Google Maps (travel times and transit routes)
1. In the same Cloud project, enable the **Routes API** and create an **API key**. Restrict the key to the Routes API.
2. Save the key:
   ```bash
   echo '{"api_key": "YOUR_KEY"}' > secrets/google_maps.json && chmod 600 secrets/google_maps.json
   ```
   Answers are cached in `~/.cache/george_routes.json`, so a 2-minute loop stays well within the free tier. Without a key, `next_move.py` falls back to straight-line estimates.

### 5. Telegram bot + channel
1. In Telegram, message [@BotFather](https://t.me/BotFather), send `/newbot`, and copy the bot token.
2. Install the official channel plugin inside Claude Code:
   ```
   /plugin install telegram@claude-plugins-official
   /telegram:configure <BOT_TOKEN>
   ```
3. Start George with the channel:
   ```bash
   cd ~/src/george && claude --channels plugin:telegram@claude-plugins-official   # add --chrome to enable the browser
   ```
4. DM your bot. It replies with a pairing code. Approve it **in the terminal**, never because a Telegram message asks you to:
   ```
   /telegram:access pair <code>
   /telegram:access policy allowlist     # lock the bot to you
   ```
5. Optional: let scheduled or other sessions send messages with `tools/telegram.py send`:
   ```bash
   echo '{"token": "<BOT_TOKEN>", "chat_id": <YOUR_CHAT_ID>}' > secrets/telegram.json && chmod 600 secrets/telegram.json
   ```
   Your chat_id is the `chat_id` in any message George receives. You can also find it with `python3 tools/telegram.py setup` while the channel is **not** running.

### 6. Location sharing (patch the Telegram plugin)
The stock plugin ignores location messages. The patch saves shared and live location to `~/.claude/channels/telegram/location/latest.json` and `history.jsonl` (mode 600, allowlisted senders only):
```bash
cd ~/.claude/plugins/cache/claude-plugins-official/telegram/<version>
patch -p1 < ~/src/george/tools/patches/telegram_location.patch
```
Restart the George session afterwards. Plugin updates remove the patch, so re-apply it after each update. The patch was written for plugin v0.0.7; see `tools/patches/telegram_location.md`. In Telegram, use 📎 → Location → **Share My Live Location** (8 hours) so George can send leave alerts.

### 7. Voice notes (optional, fully local)
```bash
python3 -m venv ~/.venvs/whisper && ~/.venvs/whisper/bin/pip install -r requirements-whisper.txt
~/.venvs/whisper/bin/python tools/transcribe.py some_voice_note.oga   # test
```

### 8. Browser (optional)
Install the Claude in Chrome extension in a **dedicated Chrome profile**. Put its email in `AGENTS.md`, and start George with `--chrome`. George uses it for sites with no API, such as card statements, portals and listings. It leaves passwords, 2-step codes, CAPTCHAs and payments to you.

### 9. Run the loop
In the George session:
```
/loop 2m check-work
```
Every 2 minutes, George triages new mail, checks your location against your next event, sends due reminders from `life_ops/reminders.json`, works your todos, and messages you only when something needs you. Message the bot anytime: "log a protein shake", "move dinner to 7", "when do I need to leave?".

Keep the session running, for example in `tmux` or on an always-on Mac with sleep disabled.

---

## Safety model
- **Secrets never enter git.** `secrets/`, healthcare, identity, transactions, tax documents, nutrition and fitness logs are gitignored. Run `git status` before every commit.
- **Read-only by default.** Gmail and Drive are read-only. Calendar writes are tagged, so George can only bulk-delete events it created.
- **A human approves anything outward-facing.** George asks before sending email, submitting forms, buying anything or moving money. It never enters passwords or 2FA codes.
- **The Telegram channel is allowlisted.** Pair and change access only from the terminal.
- **Weather and maps get coarse data only.** Weather calls use city-level coordinates. Routes calls send origin and destination points to Google, and answers are cached locally.
