# AKA TeamSpeak 3 Server Panel

[English](README.md) · [Türkçe — Gelişmiş TS3 Sunucu Paneli](README.tr.md)

A self-hosted control panel for a TeamSpeak 3 community. Give each clan its own rooms, keep radio bots on air, let guests open a personal room and greet returning members by name. The panel combines a web dashboard, a ServerQuery worker and an optional native voice engine. A basic installation can run without the voice engine.

[Install on Ubuntu](docs/INSTALL.md) · [Operator guide](docs/GUIDE.md) · [Usage statistics](docs/STATISTICS.md) · [Download a release](https://github.com/KemalATAY/teamspeak3-server-panel/releases) · [Standalone download counter](https://github.com/KemalATAY/teamspeak3-server-panel/raw/refs/heads/main/docs/downloads.html)

[![English dashboard showing module status, clan routing and the support queue](docs/screenshots/dashboard-en.png)](docs/screenshots/dashboard-en.png)

## What you can run

| Feature | What it does |
| --- | --- |
| Music bot and live radio | Run multiple visible TS3 bot profiles with their own nicknames, home rooms and control lists. Play a title, YouTube link or stream, queue tracks, change volume, pause, skip, repeat and clear the queue. Browse Turkish radio stations or paste an international stream URL. The radio monitor retries interrupted streams. |
| Bot connection and recovery | Set the real voice hostname, UDP port and optional server password. The panel checks the identity of each native bot on the managed server. See disconnects, retry deadlines and the reason the engine reported. Retry a failed connection from the dashboard. |
| Text to speech | Find the listener by nickname or UID, choose a bot and voice, set reading speed and volume, and read in the listener’s current channel. The bot returns afterward. English and Turkish voices are available. |
| Welcome bot | Send a private welcome that can include the member’s previous visit, visit count, groups and clan channel. A separate voice-greeting rule can follow selected members and read a custom message. |
| Banners and entry announcements | Upload PNG, JPG, WebP or animated GIF artwork. Select an identity by name or UID and show their banner on a new connection. Set the duration (default 20 seconds), optionally announce through connected AKA bots and poke selected online members. The main banner returns afterward. |
| Clock bot | Display a four-line clock, date and online counter using six TeamSpeak channels. Exclude bot UIDs and view peak attendance. Schedules use Istanbul time. |
| Clan and guest routing | Route a member at login by server group and route priority. Choose a fallback when a room is full. Timed guest rooms can prompt visitors and move them to an available game room for their clan. |
| Clan tags and channel templates | Detect a second configured clan tag, remove it and notify the assigner when the TS3 audit log identifies them. Select local templates, then create a clan header, Guest, Private, Game Room, Game Room 2, Music, tag and route. Preview deletion of an entire section. |
| Personal rooms | Joining a creation lobby or messaging the helper opens a personal room. Owners can rename it, set or clear its password and change capacity. The panel cleans up empty managed rooms after the delay you set. |
| AFK and return | Use away status, muted speakers or both. Select a delay, exceptions and return channel. Optional private messages and pokes explain why a member moved. |
| Support and visible helper | Put arrivals in a support queue, notify selected staff during opening hours and call the next member. The helper accepts private commands and can accompany a support session. |
| Calling bots | Authorized members can summon a music or helper bot and send it home. A summoned bot can return automatically when the room empties. |
| Announcements and moderation tools | Send scheduled messages at intervals or a daily time. Preview recipients before a bulk poke or clan move. See the result in the activity log. |
| Owner dashboard | Monitor CPU, memory, disk, server load, bot state and recent operations. Switch between light, dark and system themes. Change the owner password and end older sessions. |
| Backups and updates | Export module settings as JSON, take consistent TS3 SQLite and file backups, restore after verification and roll back panel releases. The optional signing workflow lets the operator set the trusted release key. |
| Community statistics | View GitHub release ZIP downloads. Operators may opt into a separate registry and choose whether to share their public voice address. Its private reader shows installations seen in the past seven days. |

## First installation

Use a fresh Ubuntu 24.04 host with your own TS3 virtual server and local RAW ServerQuery. Have its voice port and administrative Query login ready. The installer creates a separate runtime account and prompts for a new panel password.

```bash
git clone https://github.com/KemalATAY/teamspeak3-server-panel.git
cd teamspeak3-server-panel
sudo bash install.sh en
```

The panel listens on loopback by default. On your own computer, open a tunnel with the SSH account and address of **your** Ubuntu server. Keep that terminal open while using the panel.

```bash
ssh -N -L 8098:127.0.0.1:8098 your-user@your-server
```

Open `http://127.0.0.1:8098`. Choose **Bot connection** before enabling native bots. For public banners, publish the image routes through HTTPS at a hostname your TeamSpeak members can reach. The installation guide covers audio, extended permissions, service commands and HTTPS.

## A look inside

[Open all 12 screenshots](docs/GALLERY.md) · [Download the English offline demo](https://github.com/KemalATAY/teamspeak3-server-panel/releases/latest/download/demo-en.html). Click any preview for the full-size image.

| | |
| --- | --- |
| [![English music bot controls](docs/screenshots/thumb-music-en.png)](docs/screenshots/music-en.png) | [![English personal entry banner editor](docs/screenshots/thumb-banner-en.png)](docs/screenshots/banner-en.png) |
| **Music bots** · Set the home room, control groups and queue. | **Server banner** · Manage the permanent artwork and timed greetings. |
| [![Turkish dashboard](docs/screenshots/thumb-dashboard-tr.png)](docs/screenshots/dashboard-tr.png) | [![Turkish bot connection settings](docs/screenshots/thumb-connection-tr.png)](docs/screenshots/connection-tr.png) |
| **Türkçe panel** · The same dashboard in Turkish. | **Bot bağlantısı** · Configure the real voice server separately from Query. |

All gallery images use fictitious data. To produce the same read-only preview from your checkout, see the [demo instructions](docs/GUIDE.md#offline-demo).

## How it works

The browser sends authenticated requests to a Python/Flask service. A worker uses a dedicated local ServerQuery account for TS3 events, routing and channel management. The optional audio service connects as ordinary TeamSpeak voice clients. Its command API listens on loopback and uses a separate per-installation key. SQLite holds the settings and activity log outside the release directory.

The audio service is a modified [TS3AudioBot](https://github.com/Splamy/TS3AudioBot). The corresponding source, upstream revision, modifications and license are in [audio](audio/CHANGES.txt). TeamSpeak server software is installed separately by the operator.

## Support

For setup questions and bug reports, open a [GitHub issue](https://github.com/KemalATAY/teamspeak3-server-panel/issues) or email [kemalatay1@gmail.com](mailto:kemalatay1@gmail.com). Include the panel version, installation language, affected menu and the error you saw. Report security issues privately using [SECURITY.md](SECURITY.md).

