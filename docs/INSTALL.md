# Install the English edition on Ubuntu 24.04

[Türkçe kurulum](KURULUM.md) · [Operator guide](GUIDE.md)

## Before you start

Use a machine where you administer both Ubuntu and TeamSpeak. You need SSH with sudo, a running TS3 virtual server, its **voice port** (usually UDP 9987), and its **local RAW ServerQuery port** (usually TCP 10011). The panel worker connects to Query on loopback. Keep RAW Query local. A hosted voice account without access to the TS3 host is insufficient. For audio, the supplied build targets Linux x86-64.

## Install and sign in

1. On your Ubuntu server, run the commands below. Choose `en` for English or `tr` for Turkish.
2. Enter the Query port, voice port and optional count exclusions when prompted. Enter the administrative Query credentials in the terminal. Setup uses them to create a deployment-specific runtime account, its group and six information channels.
3. Choose a panel port and a new password of at least 12 characters. The password prompt hides what you type.
4. On your computer, open the SSH tunnel shown below and visit `http://127.0.0.1:8098`. If you chose another port, use it in the tunnel and browser.

```bash
sudo apt-get update
sudo apt-get install -y git
git clone https://github.com/KemalATAY/teamspeak3-server-panel.git
cd teamspeak3-server-panel
sudo bash install.sh en
```

```bash
ssh -N -L 8098:127.0.0.1:8098 your-user@your-server
```

You may instead download the English release ZIP and extract it into an empty directory. Run `sudo bash kur.sh` from that directory. The contents are already built in English. The community installer checks for an existing independent panel before making a release switch.

## Add music, radio and speech

Install the .NET 10 SDK to build the bundled audio source. The audio installer installs FFmpeg, Opus and its Python media tools. In a Git checkout run the following from the project root. For a release ZIP use `sudo bash muzik-kur.sh` instead of the last line.

```bash
sudo apt-get update
sudo apt-get install -y dotnet-sdk-10.0
sudo bash install.sh en audio
```

The SDK needs NuGet access on the first build. The panel and audio virtual environments use PyPI. For streaming sources that require an external JavaScript runtime, install Deno for yt-dlp in the audio service’s PATH. Package availability varies with your Ubuntu repositories. [Microsoft’s Ubuntu installation guide](https://learn.microsoft.com/en-us/dotnet/core/install/linux-ubuntu-install) · [yt-dlp runtime documentation](https://github.com/yt-dlp/yt-dlp/wiki/EJS)

Open **Bot connection**, enter your own voice hostname, UDP port and server password if required. Save. In **Music bots** add a nickname, home channel and the UIDs or groups allowed to control it. Enable the module. Confirm the bot is connected in both the dashboard and the TeamSpeak channel before testing a station. Each visible voice bot needs one TS3 slot. If the dedicated voice group cannot be assigned automatically, an administrator can assign it to the verified voice identity displayed in TeamSpeak.

## Enable privileged channel and banner operations

Run `sudo bash install.sh en permissions` once from the checkout. In a release ZIP run `sudo python3 -B ozellik-yetkileri.py`. Read the requested grant list in [feature_permissions.json](../feature_permissions.json). These optional operations include editing channel permissions, managing clan tags and setting the server banner. They give the dedicated runtime account substantial TS3 powers. Use a private panel login and grant them only on a server you administer. Ordinary room users do not need Query credentials.

## Make banners visible to your members

Use a public hostname and HTTPS reverse proxy. The panel can remain bound to loopback. For example, the following Caddy site forwards requests to the panel. Substitute your own DNS name and configured panel port.

```caddyfile
panel.example.org {
    @private path /internal/* /health
    respond @private 404
    reverse_proxy 127.0.0.1:8098
}
```

Open the panel at its **public HTTPS name** before uploading the main image. TeamSpeak clients load the resulting image URL from their own network. A banner uploaded from a loopback or SSH-tunnel address will only have a local URL. Use the **Server banner** screen to replace it after switching to the public name. The management pages require the owner login. The image endpoints are intentionally public. For HTTPS-only use, set `secure_cookie` to `true` in the root-owned config and restart the panel.

## Check services, update and recover

```bash
systemctl status ts3-panel ts3-panel-updater --no-pager
systemctl status ts3-audio --no-pager
journalctl -u ts3-panel -n 60 --no-pager
journalctl -u ts3-audio -n 60 --no-pager
curl -fsS http://127.0.0.1:8098/health
```

The audio unit exists after audio installation. The health response reports Query and native voice status separately. From the checkout, update using `git pull --ff-only` then `sudo bash install.sh en update`. Use `sudo bash install.sh en repair` to recheck permissions, or `sudo bash install.sh en rollback` to restore the previous panel release. Keep the same installation language across upgrades. Existing message templates and user-created channel names belong to the operator.

| Location | Contents |
| --- | --- |
| `/opt/ts3-panel/current` | Active versioned release |
| `/etc/ts3-panel/config.json` | Local credentials, settings and password hash |
| `/var/lib/ts3-panel/panel.db` | Module settings, cached identities, activity and queues |
| `/var/lib/ts3-audio` | Voice identities and playlists |
| `/var/backups/ts3-panel` | Recovery copies made before release switches |
| `/etc/ts3-panel/update-public.pem` | Optional Ed25519 public key trusted for web uploads |

For verified web uploads, an operator can install their own Ed25519 **public** key at the path above. Sign the exact bytes of `manifest.json` offline with Ed25519 and place the detached 64-byte signature in the flat ZIP as `manifest.sig`. Prepare panel-only payloads with `python3 tools/build.py --lang en --panel-only --directory empty-directory`. The download ZIPs are for installation from a terminal. Keep private signing keys off the server.

See the [operator guide](GUIDE.md) for the difference between a panel settings export and a TeamSpeak data backup.
