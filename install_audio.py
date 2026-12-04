#!/usr/bin/env python3
"""Install the bundled audio engine once; preserve all identities and playlists on updates."""
import getpass
import base64
import hashlib
import json
import os
from pathlib import Path
import platform
import pwd
import secrets
import shutil
import subprocess
import sys
import time
import tempfile
import zipfile
from install import SOURCE, CONFIG, DATA, atomic, read, run, service, verify_release, ownership, prepare_modules

AUDIO = Path('/opt/ts3-panel/audio')
VOICE_DATA = Path('/var/lib/ts3-audio')
SECRET = Path('/etc/ts3-panel/music.json')


def wait_ready(key, port):
    from ts3panel.audio import AudioClient
    api = AudioClient(SECRET)
    for _ in range(45):
        try:
            api.call('bot', 'list')
            return
        except ValueError:
            time.sleep(1)
    raise RuntimeError('Ses motoru açılış kontrolünü geçemedi.')


def main():
    if os.name != 'posix' or os.geteuid() != 0:
        raise RuntimeError('Linux üzerinde sudo bash muzik-kur.sh kullanın.')
    os.umask(0o022)
    if platform.machine().lower() not in ('x86_64', 'amd64'):
        raise RuntimeError('Bu ses paketi Linux x86_64 içindir. Diğer mimariler için ayrı derleme gerekir.')
    if not CONFIG.exists():
        raise RuntimeError('Önce bash kur.sh ile paneli kurun.')
    manifest = verify_release(SOURCE)
    config = read(CONFIG)
    if not config.get('community_edition'):
        raise RuntimeError('This host already has a different panel installation.')
    if not shutil.which('dotnet'):
        raise RuntimeError('Install the .NET 10 SDK before building audio: sudo apt-get install dotnet-sdk-10.0')
    run('apt-get', 'update')
    run('apt-get', 'install', '-y', 'ffmpeg', 'libopus-dev', 'libicu-dev', 'python3-venv', 'ca-certificates')
    try:
        user = pwd.getpwnam('ts3audio')
    except KeyError:
        run('useradd', '--system', '--home-dir', VOICE_DATA, '--no-create-home', '--shell', '/usr/sbin/nologin', 'ts3audio')
        user = pwd.getpwnam('ts3audio')
    run('usermod', '-a', '-G', 'ts3audio', 'ts3panel')
    VOICE_DATA.mkdir(parents=True, exist_ok=True)
    os.chown(VOICE_DATA, user.pw_uid, user.pw_gid)
    os.chmod(VOICE_DATA, 0o2770)
    if not SECRET.exists():
        atomic(SECRET, dict(schema=1, key=secrets.token_hex(32), port=58913))
    credentials = read(SECRET)
    panel_user = pwd.getpwnam('ts3panel')
    os.chown(SECRET, 0, panel_user.pw_gid);os.chmod(SECRET, 0o640)
    env = SECRET.with_name('music.env')
    env.write_text('AKA_MUSIC_KEY=' + credentials['key'] + '\nAKA_PANEL_URL=http://127.0.0.1:' +
                   str(config['port']) + '/internal/voice-message\n', encoding='ascii')
    os.chmod(env, 0o600)
    root_config = VOICE_DATA/'ts3audiobot.toml'
    if not root_config.exists():
        password = getpass.getpass('TS3 sunucu giriş parolası varsa yazın [yoksa Enter]: ')
        password_digest = base64.b64encode(hashlib.sha1(password.encode('utf-8')).digest()).decode('ascii') if password else ''
        root_config.write_text('''[configs]
send_stats = false
bots_path = "bots"
[db]
path = "ts3audiobot.db"
[web]
hosts = ["127.0.0.1"]
port = 58913
[web.api]
enabled = true
[web.interface]
enabled = false
[rights]
path = "rights.toml"
[bot]
generate_status_avatar = false
set_status_description = true
[bot.connect.server_password]
pw = ''' + json.dumps(password_digest) + '''
hashed = true
[tools.youtube-dl]
path = "/opt/ts3-panel/audio/yt-dlp"
[tools.ffmpeg]
path = "/usr/bin/ffmpeg"
''', encoding='utf-8')
        password = None
        os.chown(root_config, user.pw_uid, user.pw_gid);os.chmod(root_config, 0o600)
    rights = VOICE_DATA/'rights.toml'
    if not rights.exists():
        rights.write_text('"+" = []\n[[rule]]\nisapi = true\n[[rule.rule]]\nip = ["127.0.0.1", "::1"]\n"+" = "*"\n', encoding='utf-8')
        os.chown(rights, user.pw_uid, user.pw_gid);os.chmod(rights, 0o660)
    AUDIO.mkdir(parents=True, exist_ok=True)
    if not (AUDIO/'tools/bin/python').exists():
        run(sys.executable, '-m', 'venv', AUDIO/'tools')
    run(AUDIO/'tools/bin/python', '-m', 'pip', '--isolated', 'install', '--disable-pip-version-check',
        '--index-url', 'https://pypi.org/simple', '-r', SOURCE/'audio/requirements.txt')
    wrapper = AUDIO/'yt-dlp'
    wrapper.write_text('#!/bin/sh\nexec /opt/ts3-panel/audio/tools/bin/python -m yt_dlp "$@"\n', encoding='utf-8')
    os.chmod(wrapper, 0o755)
    digest = hashlib.sha256(json.dumps({k:v for k,v in manifest['files'].items() if k.startswith('audio/')},sort_keys=True).encode()).hexdigest()[:16]
    target = AUDIO/'releases'/digest
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target.parent) as work:
            work=Path(work)
            with zipfile.ZipFile(SOURCE/'audio/source.zip') as archive:
                archive.extractall(work)
            run('dotnet','publish',work/'TS3AudioBot/TS3AudioBot/TS3AudioBot.csproj',
                '-c','Release','-f','net10.0','-r','linux-x64','--self-contained','true',
                '-p:PublishSingleFile=true','-o',work/'publish')
            os.chmod(work/'publish/TS3AudioBot',0o755)
            (work/'publish').rename(target)
    previous = (AUDIO/'current').resolve() if (AUDIO/'current').is_symlink() else None
    old_unit = Path('/etc/systemd/system/ts3-audio.service')
    active = service('is-active', 'ts3-audio.service', required=False)
    if active:
        service('stop', 'ts3-audio.service')
    # Store a consistent pre-update copy, including voice identities and playlists, under root-only backups.
    backup = Path('/var/backups/ts3-panel') / ('audio-' + time.strftime('%Y%m%d-%H%M%S') + '-' + secrets.token_hex(3))
    backup.mkdir(parents=True, mode=0o700)
    os.chmod(backup.parent, 0o700)
    shutil.make_archive(str(backup/'voice-data'), 'gztar', VOICE_DATA)
    os.chmod(backup/'voice-data.tar.gz', 0o600)
    if old_unit.exists():shutil.copyfile(old_unit, backup/'ts3-audio.service')
    try:
        temp = AUDIO/'current.new'
        if temp.is_symlink():temp.unlink()
        temp.symlink_to(target, target_is_directory=True)
        os.replace(temp, AUDIO/'current')
        shutil.copyfile(SOURCE/'audio/source.zip', AUDIO/'source.zip')
        shutil.copyfile(SOURCE/'ts3-audio.service', old_unit)
        run('systemctl', 'daemon-reload')
        service('enable', 'ts3-audio.service');service('start', 'ts3-audio.service')
        wait_ready(credentials['key'], credentials['port'])
        config['music_data'] = str(VOICE_DATA)
        config['music_secret'] = str(SECRET)
        atomic(CONFIG, config);ownership()
        from ts3panel.db import Store
        from ts3panel.registry import load_modules
        store = Store(DATA/'panel.db');registry = load_modules();store.seed(registry)
        prepare_modules(config,store,registry,activate=True)
        ownership()
        # Refresh supplementary groups and the helper-bridge configuration in the panel process.
        service('restart')
    except BaseException:
        service('stop', 'ts3-audio.service', required=False)
        if previous:
            temp = AUDIO/'current.new'
            if temp.is_symlink():temp.unlink()
            temp.symlink_to(previous, target_is_directory=True);os.replace(temp, AUDIO/'current')
            if (backup/'ts3-audio.service').exists():shutil.copyfile(backup/'ts3-audio.service', old_unit)
            run('systemctl', 'daemon-reload')
            if active:service('start', 'ts3-audio.service')
        raise
    print('Ses altyapısı hazır. Panelden yardım botunun odasını ve giriş adını seçip etkinleştirin.')
    print('Müzik botları ekranında istediğiniz botları ekleyin; kontrol grupları ve UID’leri seçin.')
    print('SinusBot ve mevcut ses botları değiştirilmedi. Yeni yayını dinleyerek doğruladıktan sonra eski servisi kaldırabilirsiniz.')


if __name__ == '__main__':
    try:main()
    except (Exception, KeyboardInterrupt) as error:
        print('Ses kurulumu tamamlanamadı: ' + str(error), file=sys.stderr);sys.exit(1)
