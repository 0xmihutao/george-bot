# Telegram plugin patch: location support

The official Telegram channel plugin (claude-plugins-official/telegram) drops location messages.
`telegram_location.patch` adds:
- `message:location`: saves the point and notifies the session ("live location sharing started ...").
- `edited_message:location`: live-location updates, saved silently (no session notifications).

Only allowlisted senders in private chats are recorded. Files (mode 600):
- `~/.claude/channels/telegram/location/latest.json`: latest position `{ts, lat, lon, accuracy_m, heading, live, live_period_s, user_id}`
- `~/.claude/channels/telegram/location/history.jsonl`: one JSON object per update

Applied to plugin version 0.0.7 on 2026-12-07. A plugin update replaces the cache dir and drops the patch. To re-apply:
    cd ~/.claude/plugins/cache/claude-plugins-official/telegram/<version>
    patch -p1 < <repo>/tools/patches/telegram_location.patch
Then restart the Claude session that runs the channel (or reconnect the telegram MCP server via /mcp).

## Also in the patch: Cursor guard (2026-12-07)
Cursor auto-loads Claude Code plugins as MCP servers (seen in another project). Its copy of this server took over the bot's long-poll and disconnected the George session, twice. The patch makes server.ts exit immediately when its parent process is Cursor.
