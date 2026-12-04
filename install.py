#!/usr/bin/env python3
"""Versioned, non-destructive Linux install/update. No shell-built commands, no data reset."""
import argparse
import datetime as dt
import getpass
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
try:
    import pwd
except ImportError:  # Allows package verification tests on Windows; installation is Linux-only.
    pwd = None
import re
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.request

ROOT = Path('/opt/ts3-panel')
CONFIG = Path('/etc/ts3-panel/config.json')
DATA = Path('/var/lib/ts3-panel')
BACKUPS = Path('/var/backups/ts3-panel')
UNIT = Path('/etc/systemd/system/ts3-panel.service')
SOURCE = Path(__file__).resolve().parent
LEGACY_PATHS = {'code': Path('/opt/ts3-saat-botu'),
                'settings': Path('/etc/ts3-saat-botu'),
                'service': Path('/etc/systemd/system/ts3-saat-botu.service')}


def run(*args, cwd=None):
    subprocess.run([str(a) for a in args], check=True, cwd=cwd)


def service(action, name='ts3-panel.service', required=True):
    result = subprocess.run(['systemctl', action, name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if required and result.returncode:
        raise RuntimeError(f'{name}: {action} tamamlanamadı.')
    return result.returncode == 0


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def atomic(path, value, mode=0o600):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.new')
    with open(temp, 'w', encoding='utf-8') as stream:
        os.chmod(temp, mode)
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


def verify_release(source):
    source = Path(source).resolve()
    manifest = read(source / 'manifest.json')
    version = (source / 'VERSION').read_text().strip()
    if manifest.get('schema') != 1 or manifest.get('version') != version or not re.fullmatch(r'\d+\.\d+\.\d+', version):
        raise RuntimeError('Sürüm bildirimi geçersiz.')
    files = manifest.get('files', {})
    required = {'app.py', 'install.py', 'requirements.txt', 'permissions.json', 'VERSION', 'ts3-panel.service'}
    if not required <= files.keys():
        raise RuntimeError('Paketin gerekli dosyaları eksik.')
    for name, digest in files.items():
        relative = PurePosixPath(name)
        if relative.is_absolute() or '..' in relative.parts or '\\' in name or ':' in name:
            raise RuntimeError('Paket yolu geçersiz.')
        target = source.joinpath(*relative.parts)
        if target.is_symlink() or source not in target.resolve().parents or not target.is_file():
            raise RuntimeError('Paket dosyası geçersiz: ' + name)
        if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
            raise RuntimeError('Dosya kontrolü başarısız: ' + name)
    return manifest


def stage(source):
    manifest = verify_release(source)
    tag = manifest['version'] + '-' + hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()[:10]
    target = ROOT / 'releases' / tag
    if target.exists():
        if not (target / '.ready').exists():
            if target.is_symlink() or target.resolve().parent!=(ROOT/'releases').resolve():
                raise RuntimeError('Hazırlık klasörü beklenen yerde değil.')
            target.rename(target.with_name('.incomplete-'+tag+'-'+secrets.token_hex(4)))
        else:
            verify_release(target)
            return target
    target.mkdir(parents=True)
    for name in manifest['files']:
        dest = target / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(Path(source) / name, dest)
        os.chmod(dest, 0o644)
    shutil.copyfile(Path(source) / 'manifest.json', target / 'manifest.json')
    os.chmod(target / 'manifest.json', 0o644)
    run(sys.executable, '-m', 'venv', target / '.venv')
    run(target / '.venv/bin/python', '-m', 'pip', '--isolated', 'install', '--disable-pip-version-check', '--no-cache-dir',
        '--index-url', 'https://pypi.org/simple', '-r', target / 'requirements.txt')
    run(target / '.venv/bin/python', '-B', '-c',
        'from ts3panel.registry import load_modules; from ts3panel.web import create_app; '
        'from ts3panel import VERSION; assert load_modules(); print("Sürüm hazır:", VERSION)',
        cwd=target)
    (target / '.ready').write_text(manifest['version'], encoding='ascii')
    return target


def link_release(release):
    release = Path(release).resolve()
    if release.parent != (ROOT / 'releases').resolve():
        raise RuntimeError('Sürüm klasörü beklenen yerde değil.')
    temp = ROOT / 'current.new'
    if temp.is_symlink():
        temp.unlink()
    elif temp.exists():
        raise RuntimeError('Geçici sürüm bağlantısı başka bir dosya tarafından kullanılıyor.')
    temp.symlink_to(release, target_is_directory=True)
    os.replace(temp, ROOT / 'current')


def account():
    try:
        return pwd.getpwnam('ts3panel')
    except KeyError:
        run('useradd', '--system', '--home-dir', str(DATA), '--no-create-home', '--shell', '/usr/sbin/nologin', 'ts3panel')
        return pwd.getpwnam('ts3panel')


def ownership():
    user = account()
    DATA.mkdir(parents=True, exist_ok=True)
    os.chown(DATA, user.pw_uid, user.pw_gid)
    os.chmod(DATA, 0o750)
    os.chown(CONFIG.parent, 0, user.pw_gid)
    os.chmod(CONFIG.parent, 0o750)
    os.chown(CONFIG, 0, user.pw_gid)
    os.chmod(CONFIG, 0o640)
    for path in DATA.iterdir():
        if path.is_file():
            os.chown(path, user.pw_uid, user.pw_gid)
            os.chmod(path, 0o600)


def expand_permissions(config, release, force=False, non_interactive=False):
    from ts3panel.query import Query
    from ts3panel.legacy_clock import select_server
    from ts3panel.access import required_powers, empty_ok, set_group_permissions,channel_scope,verify_grant_limits,grant_budget
    wanted = read(release / 'permissions.json')
    installed=config.get('installed_permissions',{})
    missing = {k:v for k,v in wanted.items() if (installed.get(k)!=-1 if v==-1 else installed.get(k,-1)<v)}
    if not missing and not force and config.get('voice_group'):
        return
    if non_interactive:
        raise RuntimeError('Bu güncelleme yeni TeamSpeak yetkileri gerektiriyor. Yönetici doğrulaması için onar.sh kullanılmalı.')
    print('Bot için gereken yeni yetkiler hazırlanacak. Yönetici Query şifresi yalnızca bu işlemde kullanılır.')
    username = input('Yönetici Query hesabı [serveradmin]: ').strip() or 'serveradmin'
    password = getpass.getpass('Query şifresi (görünmez, kaydedilmez): ')
    try:
        with Query(config['clock']['query_port']) as query:
            query.login(username, password)
            select_server(query, config['clock'])
            # Validate every permission name before changing anything.
            permission_rows = query.execute('permissionlist')
            available = {row['permname'] for row in permission_rows}
            absent = wanted.keys() - available
            if absent:
                raise RuntimeError('Bu TS3 sürümünde izin bulunamadı: ' + ', '.join(sorted(absent)))
            from ts3panel.db import Store
            database=Store(DATA/'panel.db')
            states=database.modules()
            scope=channel_scope(config,states,{'clock_active':database.get('clock_active',{}),'rooms':database.get('rooms',{})})
            budget=grant_budget(query)
            notices=[]
            powers = required_powers(query, permission_rows,scope,budget=budget,notices=notices)
            for name in wanted:
                if name in powers:
                    wanted[name] = max(wanted[name], powers[name])
            voice = {name:value for name,value in wanted.items() if name in (
                'b_channel_join_permanent','b_channel_join_semi_permanent','b_channel_join_temporary',
                'b_channel_join_ignore_password','b_client_ignore_sticky','i_channel_join_power','i_client_private_textmessage_power')}
            voice.update(b_group_is_permanent=1,i_group_needed_member_add_power=100,i_group_needed_member_remove_power=100,
                         i_group_needed_modify_power=100,i_client_talk_power=powers['i_client_talk_power'],
                         i_channel_subscribe_power=powers['i_channel_subscribe_power'],i_client_max_channel_subscriptions=-1,
                         b_client_modify_own_description=1,b_virtualserver_client_list=1,b_client_info_view=1,
                         b_client_ignore_antiflood=1)
            if voice.keys()-available:
                raise RuntimeError('Ses botu için gerekli izinler bu sunucuda bulunamadı: '+', '.join(voice.keys()-available))
            verify_grant_limits(query,{**wanted,'i_client_talk_power':powers['i_client_talk_power'],
                                       'i_channel_subscribe_power':powers['i_channel_subscribe_power']},budget=budget)
            for note in notices:
                print('Koruma bilgisi:',note)
            for row in permission_rows:
                if str(row['permid']) in ('139','204'):
                    print('Sunucudaki izin '+str(row['permid'])+': '+row['permname'])
            config['permission_names'] = {str(r['permid']):r['permname'] for r in permission_rows if r['permname'] in wanted}
            set_group_permissions(query,config['clock']['group_id'],wanted,'Yönetim botu')
            members = empty_ok(query,'servergroupclientlist',sgid=config['clock']['group_id'])
            dbid = config['clock']['credentials']['dbid']
            if not any(int(r['cldbid'])==dbid for r in members):
                query.execute('servergroupaddclient',sgid=config['clock']['group_id'],cldbid=dbid)
            if not config.get('voice_group'):
                group_name = 'AKA_BOT_'+config['clock']['deployment'][:8]
                group = next((g for g in query.execute('servergrouplist') if g['name']==group_name and g['type']=='1'),None)
                config['voice_group'] = int(group['sgid']) if group else int(query.execute('servergroupadd',name=group_name,type=1)[0]['sgid'])
            protections={name:value for name,value in voice.items() if name in
                         ('i_group_needed_modify_power','i_group_needed_member_remove_power','i_group_needed_member_add_power')}
            set_group_permissions(query,config['voice_group'],{k:v for k,v in voice.items() if k not in protections},'Ses botları')
            set_group_permissions(query,config['voice_group'],protections,'Ses botu grup koruması')
            database.put('permission_notices',notices)
            for note in notices:database.log('permission_notice',note)
    finally:
        password = None
    config['installed_permissions'] = wanted
    atomic(CONFIG, config)
    ownership()


def first_config(release):
    from ts3panel.legacy_clock import load_config, setup
    old = Path('/etc/ts3-saat-botu/config.json')
    if old.exists():
        raise RuntimeError('A separate clock service already uses this host. Choose a clean installation.')
    if old.exists():
        clock = load_config(old)
        if not clock.get('installed'):
            raise RuntimeError('Saat botunun önceki kurulumu tamamlanmamış.')
        print('Mevcut saat botu bulundu. Aynı 6 oda ve aynı bot hesabı kullanılacak.')
    else:
        print('Mevcut saat botu bulunamadı. Önce 6 bilgi odası ve sınırlı bot hesabı hazırlanacak.')
        journal = DATA / 'clock-setup.json'
        setup(journal)
        clock = load_config(journal)
    port = int(input('Panel portu [8098]: ').strip() or '8098')
    if not 1024 <= port <= 65535:
        raise RuntimeError('Panel portu 1024–65535 arasında olmalı.')
    with socket.socket() as check:
        check.bind(('0.0.0.0', port))
    while True:
        password = getpass.getpass('Yeni panel şifresi (en az 12 karakter): ')
        if len(password) < 12 or len(password) > 200:
            print('12–200 karakter kullanın.')
            continue
        if password == getpass.getpass('Panel şifresini tekrar girin: '):
            break
        print('Şifreler eşleşmedi.')
    # Hash using the new release's environment without passing secrets as argv or env.
    result = subprocess.run([str(release / '.venv/bin/python'), '-c',
                             'import sys; from werkzeug.security import generate_password_hash; '
                             'print(generate_password_hash(sys.stdin.read()))'],
                            input=password, text=True, capture_output=True, check=True)
    password = None
    config = dict(schema=1, community_edition=True, clock=clock, port=port, listen='127.0.0.1', secure_cookie=False,
                  password_hash=result.stdout.strip(), session_secret=secrets.token_urlsafe(48), installed_permissions={})
    root=Path('/opt/teamspeak3-server')
    try:
        result=subprocess.run(['systemctl','show','ts3server.service','-p','WorkingDirectory','--value'],capture_output=True,text=True,check=True)
        candidate=Path(result.stdout.strip())
        if candidate.is_absolute() and len(candidate.parts)>=3 and (candidate/'ts3server.sqlitedb').is_file():
            root=candidate
    except (OSError,subprocess.SubprocessError):
        pass
    config['ts3_data_root']=str(root)
    atomic(CONFIG, config)
    ownership()
    return config


def database_backup(source, destination):
    if not source.exists():
        return False
    a, b = sqlite3.connect(str(source)), sqlite3.connect(str(destination))
    try:
        a.backup(b)
    finally:
        b.close()
        a.close()
    os.chmod(destination, 0o600)
    return True


def backup(previous, old_clock_active):
    BACKUPS.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(BACKUPS, 0o700)
    folder = BACKUPS / (dt.datetime.now().strftime('%Y%m%d-%H%M%S') + '-' + secrets.token_hex(3))
    folder.mkdir(mode=0o700)
    if CONFIG.exists():
        shutil.copyfile(CONFIG, folder / 'config.json')
        os.chmod(folder / 'config.json', 0o600)
    has_db = database_backup(DATA / 'panel.db', folder / 'panel.db')
    if UNIT.exists():
        shutil.copyfile(UNIT, folder / 'ts3-panel.service')
    atomic(folder / 'backup.json', dict(previous=str(previous) if previous else None,
                                      old_clock_active=old_clock_active, has_db=has_db))
    return folder


def health(config, version, timeout=150):
    deadline = time.monotonic() + timeout
    status={}
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{config['port']}/health", timeout=2) as response:
                status = json.load(response)
            if status.get('version') == version and status.get('ready') and status.get('connected') and not status.get('module_errors') and status.get('voice_ready',True):
                return
        except (OSError, ValueError):
            pass
        time.sleep(1)
    raise RuntimeError('Açılış kontrolü tamamlanamadı: '
                       f"Query bağlantısı={bool(status.get('connected'))}, modül hatası={status.get('module_errors','?')}, "
                       f"bağlanan ses botu={status.get('voices_connected','?')}/{status.get('voices_expected','?')}. "
                       'Gerçek bağlantı nedeni için journalctl -u ts3-audio -n 40 --no-pager kaydına bakın.')


def retire_clock(folder):
    """Remove the previous installation into its private rollback backup, preserving its TS3 identity/rooms."""
    present = [(name, path) for name, path in LEGACY_PATHS.items() if path.exists() or path.is_symlink()]
    if not present:
        return
    for name, path in present:
        if path.is_symlink() or path.resolve() != path.absolute():
            raise RuntimeError('Eski saat botunun yolu beklenen yerde değil: ' + str(path))
    service('stop', 'ts3-saat-botu.service', required=False)
    if service('is-active', 'ts3-saat-botu.service', required=False):
        raise RuntimeError('Eski saat botu durdurulamadı; dosyaları korunuyor.')
    service('disable', 'ts3-saat-botu.service', required=False)
    archive = Path(folder) / 'previous-clock'
    archive.mkdir(mode=0o700)
    for name, path in present:
        shutil.move(str(path), str(archive / name))
    run('systemctl', 'daemon-reload')
    print('Eski saat botu durduruldu ve kaldırıldı; geri dönüş yedeği: ' + str(archive))


def restore_clock_files(folder):
    archive = Path(folder) / 'previous-clock'
    for name, path in LEGACY_PATHS.items():
        saved = archive / name
        if saved.exists():
            if path.exists() or path.is_symlink():
                raise RuntimeError('Eski bot geri yükleme hedefi zaten var: ' + str(path))
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(saved), str(path))


def restore(folder):
    folder = Path(folder).resolve()
    if folder.parent != BACKUPS.resolve() or not (folder / 'backup.json').is_file():
        raise RuntimeError('Yedek klasörü geçersiz.')
    info = read(folder / 'backup.json')
    service('stop', required=False)
    restore_clock_files(folder)
    run('systemctl', 'daemon-reload')
    # Preserve failed-release data as well; rollback must never silently erase it.
    database_backup(DATA / 'panel.db', folder / 'failed-release.db')
    if info['has_db']:
        for suffix in ('-wal', '-shm'):
            sidecar = DATA / ('panel.db' + suffix)
            if sidecar.exists():
                sidecar.unlink()
        shutil.copyfile(folder / 'panel.db', DATA / 'panel.db')
    if (folder / 'config.json').exists():
        shutil.copyfile(folder / 'config.json', CONFIG)
    if (folder / 'ts3-panel.service').exists():
        shutil.copyfile(folder / 'ts3-panel.service', UNIT)
    ownership()
    if info['previous']:
        link_release(Path(info['previous']))
        run('systemctl', 'daemon-reload')
        service('start')
    elif info['old_clock_active']:
        service('disable', required=False)
        if (ROOT / 'current').is_symlink():
            (ROOT / 'current').unlink()
        service('enable', 'ts3-saat-botu.service')
        service('start', 'ts3-saat-botu.service')
    else:
        service('disable', required=False)
        if (ROOT / 'current').is_symlink():
            (ROOT / 'current').unlink()
    return info


def prepare_modules(config,store,registry,activate=False):
    from ts3panel.query import Query
    from ts3panel.legacy_clock import select_server
    from ts3panel.provision import prepare
    clock = config['clock']
    with Query(clock['query_port']) as query:
        query.login(clock['credentials']['username'],clock['credentials']['password'])
        select_server(query,clock)
        return prepare(query,config,store,registry,audio_ready=Path(config.get('music_secret','/etc/ts3-panel/music.json')).exists(),
                       activate=activate)


def install_updater(release,from_panel=False):
    if not shutil.which('openssl'):
        if from_panel:raise RuntimeError('İmza doğrulayıcı bulunamadı.')
        run('apt-get','update');run('apt-get','install','-y','openssl')
    target=ROOT/'updater';target.mkdir(parents=True,exist_ok=True,mode=0o755)
    for src,name in [('update_agent.py','update_agent.py'),('install.py','trusted_install.py'),('ts3panel/update_package.py','package_verify.py'),
                     ('ts3panel/server_backups.py','server_backups.py')]:
        shutil.copyfile(release/src,target/name);os.chmod(target/name,0o644);os.chown(target/name,0,0)
    private=Path('/var/lib/ts3-panel-updater');private.mkdir(exist_ok=True,mode=0o700);os.chmod(private,0o700);os.chown(private,0,0)
    user=account()
    for folder in (DATA/'updates',DATA/'updates/uploads'):
        folder.mkdir(exist_ok=True,mode=0o700);os.chown(folder,user.pw_uid,user.pw_gid);os.chmod(folder,0o700)
    unit=Path('/etc/systemd/system/ts3-panel-updater.service')
    shutil.copyfile(release/'ts3-panel-updater.service',unit);os.chmod(unit,0o644)
    data_path=read(CONFIG).get('ts3_data_root','/opt/teamspeak3-server')
    if not re.fullmatch(r'/(?:[a-zA-Z0-9._-]+/)+[a-zA-Z0-9._-]+',data_path) or '..' in Path(data_path).parts:
        raise RuntimeError('Invalid TeamSpeak data directory.')
    override=Path(str(unit)+'.d')
    if not from_panel:
        override.mkdir(exist_ok=True)
        (override/'community-backups.conf').write_text('[Service]\nReadWritePaths=-'+data_path+'\n',encoding='ascii')
    run('systemctl','daemon-reload')
    if not from_panel:
        service('enable','ts3-panel-updater.service')
        service('restart','ts3-panel-updater.service')
        deadline=time.monotonic()+30
        while time.monotonic()<deadline:
            try:
                with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as client:
                    client.settimeout(3);client.connect('/run/ts3-panel-updater/control.sock')
                    client.sendall(b'{"action":"status"}\n')
                    response=json.loads(client.makefile('rb').readline(65537))
                    if response.get('ok') and response['result'].get('available'):break
            except (OSError,ValueError,KeyError):pass
            time.sleep(0.5)
        else:raise RuntimeError('Panelden güncelleme servisi açılış kontrolünü geçemedi.')


def install(update=False, repair=False, non_interactive=False, from_panel=False):
    existing = CONFIG.exists()
    if existing and read(CONFIG).get('community_edition') is not True:
        raise RuntimeError('A separate panel already uses this location. Install the community edition on a clean host.')
    if update and not existing:
        raise RuntimeError('Önce bash kur.sh ile ilk kurulumu tamamlayın.')
    release = stage(SOURCE)
    previous = (ROOT / 'current').resolve() if (ROOT / 'current').is_symlink() else None
    if previous == release and not repair:
        print('Aynı sürüm zaten kurulu. Ayarlar ve odalar değiştirilmedi.')
        return
    config = read(CONFIG) if existing else first_config(release)
    old_active = service('is-active', 'ts3-saat-botu.service', required=False)
    panel_active = service('is-active', required=False)
    # Stop the only writer before the consistent data/config backup and schema migration.
    if panel_active:
        service('stop')
    saved = backup(previous, old_active)
    try:
        expand_permissions(config, release, force=repair,non_interactive=non_interactive)
        run(release / '.venv/bin/python', '-B', release / 'app.py', 'check', '--config', CONFIG)
        from ts3panel.db import Store
        from ts3panel.registry import load_modules
        store = Store(DATA / 'panel.db')
        registry = load_modules()
        store.seed(registry)
        if not store.get('initial_setup'):
            store.put('general', dict(ignore_uids=[], ignore_groups=[]))
            clock_state = store.modules()['clock']
            clock_state['config']['ignore_uids'] = config['clock'].get('exclude_uids', [])
            store.save_module('clock', True, clock_state['config'])
            store.put('initial_setup', True)
        if repair or store.get('setup_revision',0)<2:
            prepare_modules(config,store,registry,activate=True)
        ownership()
        if old_active:
            service('stop', 'ts3-saat-botu.service')
        shutil.copyfile(release / 'ts3-panel.service', UNIT)
        link_release(release)
        run('systemctl', 'daemon-reload')
        if not from_panel:service('enable')
        service('start')
        health(config, (release / 'VERSION').read_text().strip())
        # Archive/remove the predecessor only after the replacement is healthy.
        retire_clock(saved)
        install_updater(release,from_panel=from_panel)
        store.log('update', 'Panel sürümü etkinleştirildi.', version=(release / 'VERSION').read_text().strip())
        print('\nHazır. Tarayıcıda http://127.0.0.1:' + str(config['port']) + ' adresini açın.')
        print('Ayarlar ve mevcut saat odaları korundu. Yeni özellikleri panelden yapılandırıp açabilirsiniz.')
        print('Güncelleme öncesi tam yedek: ' + str(saved))
        print('Ulaşamıyorsanız güvenlik duvarında yalnızca panel portuna TCP erişimini kontrol edin.')
        print('IP üzerinden HTTP erişimi şifrelenmez; panel portunu kendi IP’nizle sınırlandırmanız önerilir.')
    except BaseException:
        print('Açılış tamamlanamadı. Önceki sürüm ve veri yedeği geri getiriliyor…', file=sys.stderr)
        restore(saved)
        raise


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=['install', 'update', 'repair', 'rollback'])
    parser.add_argument('--non-interactive',action='store_true')
    parser.add_argument('--from-panel',action='store_true')
    args = parser.parse_args()
    if os.name != 'posix' or os.geteuid() != 0:
        raise RuntimeError('Bu kurucu Linux üzerinde root/sudo ile çalıştırılmalı.')
    if sys.version_info < (3, 10):
        raise RuntimeError('Python 3.10 veya daha yenisi gerekli. Ubuntu 22.04+ / Debian 12+ kullanabilirsiniz.')
    if CONFIG.exists() and read(CONFIG).get('community_edition') is not True:
        raise RuntimeError('A separate panel already uses this location.')
    os.umask(0o022)
    # Prevent two upgrades from changing current/database concurrently.
    import fcntl
    with open('/run/lock/ts3-panel-install.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.command == 'rollback':
            candidates = sorted(p for p in BACKUPS.glob('*') if (p / 'backup.json').exists())
            if not candidates:
                raise RuntimeError('Geri dönülebilecek bir güncelleme yedeği yok.')
            restore(candidates[-1])
            print('Önceki sürüm ve ayar yedeği geri getirildi: ' + str(candidates[-1]))
        else:
            # install on an existing deployment is an update, never a reset.
            install(args.command in ('update','repair'),repair=args.command=='repair',
                    non_interactive=args.non_interactive,from_panel=args.from_panel)


if __name__ == '__main__':
    try:
        main()
    except (Exception, KeyboardInterrupt) as error:
        print('İşlem tamamlanamadı: ' + str(error), file=sys.stderr)
        sys.exit(1)
