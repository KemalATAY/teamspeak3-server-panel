#!/usr/bin/env python3
"""One-time, explicit administrator authorization for the new TS3 operations; no reinstall."""
import datetime as dt
import getpass
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from ts3panel.query import Query
from ts3panel.legacy_clock import select_server
from ts3panel.access import set_group_permissions,verify_effective
from install import atomic


def authorize(config,query,wanted,backup_root):
    names={row['permname'] for row in query.execute('permissionlist')}
    missing=set(wanted)-names
    if missing:raise ValueError('Sunucuda bulunmayan izinler: '+', '.join(sorted(missing)))
    old=query.execute('servergrouppermlist','-permsid',sgid=config['clock']['group_id'])
    folder=Path(backup_root)/('features-'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d-%H%M%S')+'-'+secrets.token_hex(4))
    folder.mkdir(parents=True,mode=0o700)
    atomic(folder/'permissions.json',old);atomic(folder/'config.json',config)
    set_group_permissions(query,config['clock']['group_id'],wanted,'Yeni özelliklerin bot izinleri')
    return folder


def main():
    if os.name!='posix' or os.geteuid()!=0:raise ValueError('Bu yetkilendirme sunucuda root/sudo ile çalıştırılır.')
    source=Path(__file__).resolve().parent;path=Path('/etc/ts3-panel/config.json')
    config=json.loads(path.read_text());wanted=json.loads((source/'feature_permissions.json').read_text())
    if config.get('community_edition') is not True:raise ValueError('This host uses a separate panel installation.')
    print('Yeni oda, banner ve klan kontrol işlemleri için mevcut BOT hesabı yetkilendirilecek.')
    print('Yönetici Query şifresi yalnızca bu işlemde kullanılır; kaydedilmez. TS3 yeniden başlatılmaz.')
    username=input('Yönetici Query hesabı [serveradmin]: ').strip() or 'serveradmin'
    password=getpass.getpass('Query şifresi (görünmez): ')
    with Query(config['clock']['query_port']) as query:
        query.login(username,password);select_server(query,config['clock'])
        backup=authorize(config,query,wanted,'/var/backups/ts3-panel')
    password=None
    with Query(config['clock']['query_port']) as query:
        query.login(config['clock']['credentials']['username'],config['clock']['credentials']['password'])
        select_server(query,config['clock']);verify_effective(query,wanted)
    config.setdefault('installed_permissions',{}).update(wanted);config['feature_permissions_revision']=3
    previous=path.stat();atomic(path,config,mode=0o640);os.chown(path,previous.st_uid,previous.st_gid)
    print('Yeni işlemlerin izinleri doğrulandı. Önceki izin yedeği:',backup)
    subprocess.run(['systemctl','restart','ts3-panel.service'],check=True)
    print('Hazır. Paneli yenileyip yeni özellikleri açabilirsiniz. Mevcut ayarlar ve odalar korundu.')


if __name__=='__main__':
    try:main()
    except Exception as error:print('Yetkilendirme tamamlanamadı:',error,file=sys.stderr);sys.exit(1)
