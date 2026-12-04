# Operator guide

[Türkçe](KILAVUZ.md) · [Installation](INSTALL.md) · [Feature list](../README.md)

## Your first session

1. Open **Overview**. Confirm the Query connection is active. The six information channels belong to this installation. The clock avoids editing a channel whose ownership marker changed.
2. Open **Bot connection**. Enter the actual voice host and UDP port your clients use. Choose whether to keep, change or clear the voice password. Save and wait for a confirmed bot identity.
3. Configure home channels and allowed groups or UIDs before switching a module on. The audio engine, a reachable destination and a free TS3 slot are needed for audible bots.
4. In **Settings and backups**, export your module settings once the routes, exclusions and text templates look right. See **Activity log** for delivery and permission errors.

## Menu reference

| Open | Choose | Observe |
| --- | --- | --- |
| Clock and counters | Four clock rows, date, online counter, excluded bot UIDs | Current Istanbul time and online count in the channel tree |
| Clan routing | Local group, destination, priority and fallback | A matching member moves on connection. Lower priority numbers win |
| AFK and return | Away or muted speakers, delay, AFK channel, return channel and exceptions | An active member returns to the previous channel when possible |
| Personal rooms | Creation lobby, parent, capacity, allowed groups and cleanup delay | A member obtains a room and can edit it by private message |
| Guest room timer | Guest channels, duration, exempt rooms/groups, optional message/poke | After the timeout the panel looks for an available game room under that clan |
| One clan tag | Which groups belong to clans, optional poke on a second assignment | The extra tag is removed. Check the audit log to see who gave it when TS3 provides that information |
| Support queue | Waiting and interview channels, staff groups, opening hours and notification interval | Staff call the next waiting member from Overview |
| Visible helper and calling bots | Home room, nickname, permissions, following a support session | The bot appears as a TS3 client and can return to its home room |
| Announcements | Interval or daily schedule, message and target group | Successful deliveries and errors appear in the activity log |
| Welcome message | Template fields for visit history, groups and room | Only the arriving member receives the private message |
| Music bots | One or more native profiles, home rooms, control groups/UIDs and maximum volume | Track queue, station picker, playback and connection state |
| Text to speech | Listener UID, voice, speed, volume and access | The selected bot joins the listener, reads and returns |
| Voice welcome by UID | Person, bot, text and cooldown | The bot greets a new connection. Regular channel moves do not trigger it |
| Channel management | Local templates, clan tag template, placement and parent | A normal channel can be created on its own. A clan section uses the six selected channel templates and local tag |
| Server banner | Main artwork, selected member, personal image, seconds, voice and poke recipients | Reconnecting triggers the entrance rule. The primary banner returns after the timer |
| TeamSpeak backups / Updates | Backup timer, manual backup, upload/restore or signed panel update | Progress, archive validation, version and rollback status |
| Community statistics | Release download counts and voluntary registration | Registry data is visible only to an installation with the reader credential |

## Commands inside TeamSpeak

Send commands in a **private message** to the relevant bot. Both editions accept English and Turkish commands. Use `!help`, `!room`, `!room name Study Room`, `!room password secret`, `!support`, `!radio`, `!queue`, `!come`, `!home` and `!say` as English aliases. Control groups affect music and bot calls separately from permission to create personal rooms.

| Message | Result |
| --- | --- |
| `!yardim` or `!yardım` | List the helper commands |
| `!oda` | Create or enter your personal room |
| `!oda ad Study Room`, `!oda sifre mypassword`, `!oda sifre -`, `!oda limit 8` | Rename, set/clear password or change capacity of your own room |
| `!destek` | Join the support queue |
| `!play song title` or `!play https://stream.example.org/live.mp3` | Search YouTube by title or play a stream directly |
| `!add song title`, `!sira`, `!next`, `!pause`, `!stop` | Queue, list, skip, toggle pause and stop |
| `!radyo` followed by a number from 1 to 12 | Select a station from the bot’s current list |
| `!ses 6` | Adjust playback volume on the 1–10 chat scale |
| `!gel` / `!git` | Call an authorized bot or send it home |
| `!seslendir Welcome to the channel` | Read text where the requester is currently connected |

## Entry banners and speech

Save the main artwork from a public HTTPS panel URL first. Under **Server banner → Personal entry banners**, choose **Add person**. Search for a nickname or enter a TeamSpeak UID. Choose an image and display time, then optionally select an announcement voice, type its text and pick the poke recipients. Save, disconnect the selected test identity from TS3 and reconnect. Moving channels is a different event.

A 921 × 236 canvas preserves the source proportions. Client-side settings determine whether an individual client displays server graphics. For multiple arrivals, the current overlay and its timer determine when the main banner returns. Entry speech uses connected **panel-managed** bots in their current rooms. General TTS has its own controls. Music recovery depends on the media source. Live streams resume live and some tracks may restart.

## Backups and troubleshooting

**Settings export** contains module choices, routes and templates. **TeamSpeak backup** reads the server SQLite data and included file store. Automated backups run every seven days and retain the two newest completed archives. The updater detects the service working directory on a standard installation. If you use another SQLite layout, set `ts3_data_root` in the root-owned configuration and run the repair command to update the service’s permitted path. Restoring TS3 data briefly stops `ts3server.service`. The restore process checks the server identity and takes a recovery copy. Voice identities and playlists are separately held under `/var/lib/ts3-audio`.

| Symptom | First check |
| --- | --- |
| Query is online but voice bots are missing | Check the **voice** address, UDP port, server password, slots, client security level and channel existence. Read the most recent audio report. |
| Bot is present but silent | Check playback, station availability, mute state and the channel’s required talk power. Try a known direct audio stream. A radio website URL may not be an audio URL. |
| Speech does not visit a listener | Verify the saved UID is online on the same virtual server, the bot is connected, speech is enabled and access is allowed. |
| Banner changes only on the owner’s computer | Check that the image URL uses a public hostname and is reachable from a member’s machine. Client banner display must be enabled. |
| A move or clan operation fails | Review the activity log and optional feature grant list. Check protected groups and channel templates before changing any permissions. |
| Update upload rejected | Check the trusted public key, package version, signature and manifest. Terminal release archives and signed web-update packages serve different installation paths. |

## Offline demo

Download `demo-en.html` or `demo-tr.html` from [Releases](https://github.com/KemalATAY/teamspeak3-server-panel/releases) and open it in a browser. It uses fictitious data and requires no TeamSpeak connection or administrator login. You can also render it locally with Python dependencies installed.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python tools/demo.py --lang en --out demo-en.html
```

