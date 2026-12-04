#!/usr/bin/env python3
import argparse
import json
import signal
import sys
from pathlib import Path
from ts3panel import VERSION
from ts3panel.db import Store
from ts3panel.registry import load_modules
from ts3panel.engine import Engine


def check(config, database=None):
    from ts3panel.query import Query
    from ts3panel.legacy_clock import select_server, verify_channel, ROLES
    clock = dict(config['clock'])
    if database and Path(database).exists():
        active = Store(database).get('clock_active', {})
        clock.update(active)
    with Query(clock['query_port']) as query:
        query.login(clock['credentials']['username'], clock['credentials']['password'])
        select_server(query, clock)
        channels = {int(c['cid']): c for c in query.execute('channellist', '-topic', '-flags', '-limits')}
        for role in ROLES:
            verify_channel(clock, role, channels.get(clock['channels'][role]))
        query.execute('clientlist', '-uid', '-voice', '-groups', '-away', '-times', '-ip')
        query.execute('servergrouplist')
        query.execute('servernotifyregister', event='textprivate')
        from ts3panel.access import verify_effective
        verify_effective(query, config.get('installed_permissions', {}))
    print('Bağlantı, bot hesabı ve mevcut saat odaları doğrulandı.')


def demo_engine(engine):
    import datetime as dt
    from ts3panel.legacy_clock import channel_names, marker, ROLES
    clock = engine.config['clock']
    names = channel_names(clock, dt.datetime(2026, 12, 1, 21, 45), 24)
    channels = [dict(cid=str(clock['channels'][r]), pid='0', channel_name=n,
                     channel_topic=marker(clock, r), channel_flag_permanent='1', channel_maxclients='0')
                for r, n in zip(ROLES, names)]
    channels += [dict(cid=str(i), pid='0', channel_name=n, channel_maxclients='32') for i, n in
                 [(10, 'Giriş Lobisi'), (11, 'Orion · Klan Odası'), (12, 'Nova · Klan Odası'),
                  (13, 'AFK'), (14, 'Kişisel Oda Oluştur'), (15, 'Destek Bekleme'), (16, 'Destek Görüşme')]]
    clients = [dict(uid=f'demo{i}=', name=n, groups=[g], cid=c, clid=i, dbid=i, muted=False)
               for i, (n, g, c) in enumerate([('River', 46, 10), ('Lin', 49, 11), ('Morgan', 50, 12),
                                               ('Alex', 49, 15), ('Sky', 50, 15)], 1)]
    engine.snapshot = dict(connected=True, clients=clients, channels=channels,
                           groups=[dict(id=i, name=n, type=1) for i, n in [(46, 'Kurucu'), (49, 'Orion'), (50, 'Nova')]],
                           error='', updated=dt.datetime.now(dt.timezone.utc).isoformat())
    defaults = engine.store.modules()
    if not engine.store.get('demo_seeded'):
        for name, updates in dict(afk=dict(channel=13, fallback=10), clans=dict(routes=[
                dict(group=49, channel=11, priority=10, name='Orion'), dict(group=50, channel=12, priority=20, name='Nova')]),
                rooms=dict(lobby=14), support=dict(waiting=15, destination=16, staff_groups=[46])).items():
            value = defaults[name]['config']
            value.update(updates)
            engine.store.save_module(name, True, value)
        engine.store.put('general', dict(ignore_uids=['demo1='], ignore_groups=[46]))
        engine.store.put('support_queue', ['demo4=', 'demo5='])
        engine.store.put('online_record', dict(count=38, at='2026-12-01T20:18:00+03:00'))
        engine.store.log('clan', 'Lin → Orion · Klan Odası', source=10, destination=11)
        engine.store.log('afk_return', 'Morgan → Nova · Klan Odası', source=13, destination=12)
        engine.store.log('settings', 'Klan yönlendirmeleri güncellendi.')
        engine.store.put('demo_seeded', True)
    if engine.store.get('demo_revision', 0) < 2:
        registry = engine.registry
        room = engine.store.modules()['rooms']['config']
        room.pop('empty_minutes', None);room['empty_seconds'] = 5
        engine.store.save_module('rooms', True, room)
        engine.store.save_module('welcome', True, registry['welcome'].defaults())
        helper = registry['helper'].defaults();helper.update(channel=16, name='BOT')
        engine.store.save_module('helper', True, helper)
        music = registry['music'].defaults();music.update(control_groups=[49], bots=[
            dict(id='aka_muzik_x',name='Müzik Botu X',channel=11,enabled=True),
            dict(id='aka_muzik_y',name='Müzik Botu Y',channel=12,enabled=True)])
        engine.store.save_module('music', True, music)
        engine.store.put('demo_revision', 2)
    if engine.store.get('demo_revision', 0) < 3:
        welcome = engine.store.modules()['welcome']
        if '{ip_adresi}' not in welcome['config']['message']:
            welcome['config']['message'] += '\n[b]IP adresiniz:[/b] {ip_adresi}'
        engine.store.save_module('welcome', welcome['enabled'], welcome['config'])
        engine.store.put('demo_revision', 3)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=['run', 'check'])
    parser.add_argument('--config', default='/etc/ts3-panel/config.json')
    parser.add_argument('--database', default='/var/lib/ts3-panel/panel.db')
    parser.add_argument('--demo', action='store_true')
    args = parser.parse_args()
    config = json.loads(Path(args.config).read_text(encoding='utf-8'))
    if config.get('schema') != 1:
        raise ValueError('Desteklenmeyen panel ayar sürümü.')
    if args.command == 'check':
        check(config, args.database)
        return
    from ts3panel.web import create_app
    from waitress import serve
    store = Store(args.database)
    registry = load_modules()
    store.seed(registry)
    from ts3panel.migrations import apply
    apply(store, registry)
    engine = Engine(config, store, registry, args.demo)
    if args.demo:
        demo_engine(engine)
    else:
        engine.start()
        from ts3panel.usage import start as start_usage
        start_usage(store,config,engine.stop)
    app = create_app(config, store, registry, engine)
    def shutdown(*_):
        engine.stop.set()
        sys.exit(0)
    signal.signal(signal.SIGTERM, shutdown)
    print(f"TS3 Panel {VERSION} | {config.get('listen', '0.0.0.0')}:{config.get('port', 8098)}", flush=True)
    serve(app, host=config.get('listen', '0.0.0.0'), port=config.get('port', 8098), threads=6,
          clear_untrusted_proxy_headers=True, channel_timeout=30, max_request_body_size=200000,
          max_request_header_size=16000, ident='TS3Panel')


if __name__ == '__main__':
    main()
