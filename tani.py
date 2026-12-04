#!/usr/bin/env python3
"""Local diagnostics. Never print passwords, API keys, identities or message bodies."""
import json
from pathlib import Path
import sqlite3
from ts3panel import VERSION
from ts3panel.audio import AudioClient
from ts3panel.query import Query
from ts3panel.legacy_clock import select_server


def main():
    config=json.loads(Path('/etc/ts3-panel/config.json').read_text(encoding='utf-8'))
    db=sqlite3.connect('file:/var/lib/ts3-panel/panel.db?mode=ro',uri=True)
    states={k:json.loads(v) for k,v in db.execute('SELECT key,value FROM state')}
    print('AKA Panel',VERSION)
    for name,enabled in db.execute('SELECT id,enabled FROM modules'):
        print(name,'AKTİF' if enabled else 'KAPALI',states.get('module_error:'+name,{}).get('error',''))
    db.close()
    print('Bekleyen karşılama:',len(states.get('welcome_pending',{})))
    print('Bekleyen klan taşıması:',len(states.get('clan_pending',{})))
    try:
        print('SES BOTLARI:',AudioClient(config.get('music_secret','/etc/ts3-panel/music.json')).call('bot','list'))
    except (ValueError,OSError) as error:
        print('SES HATASI:',error)
    clock=config['clock']
    with Query(clock['query_port']) as query:
        query.login(clock['credentials']['username'],clock['credentials']['password'])
        select_server(query,clock)
        for name in ('i_client_move_power','i_client_private_textmessage_power','b_channel_join_permanent','i_channel_join_power'):
            rows=query.execute('permget',permsid=name)
            print(name,rows[0].get('permvalue') if rows else 'YOK')
    print('Kontrol tamamlandı. Şifreler ve özel mesajlar rapora eklenmedi.')


if __name__=='__main__':
    main()
