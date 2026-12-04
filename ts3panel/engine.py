import copy
import collections
import datetime as dt
import json
import threading
import time
from zoneinfo import ZoneInfo
from .query import Query, QueryError
from .legacy_clock import select_server, FatalError


def chat_command(message):
    words=message.strip().split(None,1)
    if not words:
        return ''
    aliases={'!room':'!oda','!support':'!destek','!help':'!yardim','!come':'!gel',
             '!home':'!git','!say':'!seslendir','!radio':'!radyo','!queue':'!sira'}
    command=aliases.get(words[0].casefold(),words[0])
    if len(words)==1:
        return command
    argument=words[1]
    if command.casefold()=='!oda':
        operation,separator,rest=argument.partition(' ')
        argument={'name':'ad','password':'sifre'}.get(operation.casefold(),operation)+separator+rest
    return command+' '+argument


class Context:
    def __init__(self, engine, query, clients, channels, now, first=False):
        self.engine, self.query, self.store, self.config = engine, query, engine.store, engine.config
        self.clients, self.channels, self.now, self.first = clients, channels, now, first
        self.previous = engine.previous
        self.groups = getattr(engine, 'groups', [])
        self.claimed = set()
        self.general = self.store.get('general', {'ignore_uids': [], 'ignore_groups': []})

    def exempt(self, client, settings):
        return (client.get('is_bot', False) or client['uid'] in self.general['ignore_uids'] + settings.get('ignore_uids', []) or
                bool(set(client['groups']) & set(self.general['ignore_groups'] + settings.get('ignore_groups', []))))

    def available(self, cid):
        channel = self.channels.get(cid)
        info_channels = self.store.get('clock_active', {}).get('channels', self.config['clock']['channels'])
        if not channel or cid in info_channels.values():
            return False
        occupied = sum(c['cid'] == cid for c in self.clients.values())
        if channel.get('channel_flag_maxclients_unlimited') == '1':
            return True
        limit = int(channel.get('channel_maxclients', '-1'))
        return limit < 0 or occupied < limit

    def render(self, template, client, **values):
        data = dict(kullanici=client['name'], oda='', klan='', sira='')
        data.update(values)
        # User names cannot inject TeamSpeak BBCode into a bot template.
        data = {k: str(v).replace('[', '(').replace(']', ')') for k, v in data.items()}
        return template.format_map(data)

    def private(self, client, message):
        if message:
            try:
                remaining = str(message)
                while remaining:
                    part = remaining.encode('utf-8')[:900].decode('utf-8', errors='ignore')
                    if len(part) < len(remaining):
                        boundary = part.rfind('\n')
                        if boundary < len(part)//3:
                            boundary = part.rfind(' ')
                        if boundary > len(part) // 2:
                            part = part[:boundary]
                    delivered = False
                    if getattr(self.engine, 'helper_connected', False):
                        from .audio import AudioClient
                        try:
                            AudioClient(self.config.get('music_secret', '/etc/ts3-panel/music.json')).call(
                                'pm', 'user', client['clid'], part, scope='aka_destek')
                            delivered = True
                        except (OSError, ValueError):
                            self.engine.helper_connected = False
                    if not delivered:
                        self.query.execute('sendtextmessage', targetmode=1, target=client['clid'], msg=part)
                    remaining = remaining[len(part):].lstrip()
                return True
            except (QueryError, ValueError, OSError) as error:
                self.store.log('message_error', 'Özel mesaj gönderilemedi.', code=getattr(error, 'code', 0), uid=client['uid'])
                return False

    def poke(self, client, message):
        if not message:
            return True
        text = str(message).encode('utf-16-le')[:200].decode('utf-16-le', errors='ignore')
        try:
            self.query.execute('clientpoke', clid=client['clid'], msg=text)
            return True
        except QueryError as error:
            self.store.log('poke_error', 'Dürtme gönderilemedi.', uid=client['uid'], code=error.code)
            return False

    def move(self, client, cid, reason, template='', *, poke='', **values):
        if not cid or client['cid'] == cid:
            return False
        if not self.available(cid):
            # Rate limit failures in audit as well as notifications.
            key = f"move_failure:{client['uid']}:{cid}:{reason}"
            if self.now.timestamp() - self.store.get(key, 0) >= 60:
                self.store.put(key, self.now.timestamp())
                self.store.log('move_blocked', 'Hedef oda dolu, silinmiş veya bilgi kanalı.',
                               uid=client['uid'], destination=cid, reason=reason)
            return False
        before = client['cid']
        try:
            self.query.execute('clientmove', clid=client['clid'], cid=cid)
        except QueryError as error:
            if error.code!=2568:raise
            blocks=self.store.get('movement_blocks',{})
            old=blocks.get(client['uid'],{})
            entry=dict(name=client['name'],source=before,destination=cid,reason=reason,
                       permission=error.permission,at=self.now.timestamp())
            if old.get('permission')!=error.permission or self.now.timestamp()-old.get('at',0)>=60:
                self.store.log('move_permission',f"{client['name']} taşınamadı; hedef oda #{cid}, izin #{error.permission or '?'}. Kullanıcı ve oda korumasını kontrol edin.",uid=client['uid'],**entry)
                blocks[client['uid']]=entry
                self.store.put('movement_blocks',blocks)
            return False
        client['cid'] = cid
        blocks=self.store.get('movement_blocks',{})
        if blocks.pop(client['uid'],None):self.store.put('movement_blocks',blocks)
        self.store.log(reason, f"{client['name']} → {self.channels[cid]['channel_name']}",
                       uid=client['uid'], source=before, destination=cid)
        self.private(client, self.render(template, client, oda=self.channels[cid]['channel_name'], **values))
        if poke:
            self.poke(client, self.render(poke, client, oda=self.channels[cid]['channel_name'], **values))
        return True


def normalize(rows):
    clients = {}
    for row in rows:
        if row.get('client_type') != '0' or not row.get('client_unique_identifier'):
            continue
        uid = row['client_unique_identifier']
        clients[uid] = dict(uid=uid, clid=int(row['clid']), dbid=int(row['client_database_id']),
                            cid=int(row['cid']), name=row['client_nickname'],
                            groups=sorted(int(g) for g in row.get('client_servergroups', '').split(',') if g),
                            muted=row.get('client_output_muted') == '1',
                            away=row.get('client_away') == '1',
                            ip=row.get('connection_client_ip', 'Alınamadı'),
                            connected_seconds=int(row.get('client_connected_time', 0)) // 1000)
    return clients


class Engine:
    def __init__(self, config, store, registry, demo=False):
        self.config, self.store, self.registry, self.demo = config, store, registry, demo
        self.previous = {}
        self.stop = threading.Event()
        self.lock = threading.RLock()
        self.media_lock = threading.RLock()
        self.voice_overrides = {bot:dict(cid=entry['origin'],token='recovery',expires=time.time()+45)
                                for bot,entry in store.get('speech_returns',{}).items() if entry.get('origin')}
        self.snapshot = dict(connected=False, clients=[], channels=[], groups=[], error='', updated=None)
        self.thread = None
        self.command_times = {}
        self.voice_events = collections.deque(maxlen=500)

    def status(self):
        with self.lock:
            return copy.deepcopy(self.snapshot)

    def start(self):
        self.voice_started_at = time.time()
        from .music_worker import MusicWorker
        from .speech_worker import SpeechWorker
        self.music_worker = MusicWorker(self)
        self.speech_worker = SpeechWorker(self)
        self.music_worker.start()
        self.thread = threading.Thread(target=self.run, daemon=True, name='ts3-worker')
        self.thread.start()
        self.speech_worker.start()

    def process(self, query, clients, channels, now=None, first=False):
        now = now or dt.datetime.now(ZoneInfo('Europe/Istanbul'))
        ctx = Context(self, query, clients, channels, now, first)
        states = self.store.modules()
        music_names = {b['name'] for b in states.get('music', {}).get('config', {}).get('bots', [])}
        if states.get('helper', {}).get('enabled'):
            music_names.add(states['helper']['config']['name'])
        for client in clients.values():
            client['is_bot'] = client['name'] in music_names
        from .voice_people import observe
        observe(self, query, clients)
        from .entry_banners import tick as entry_tick, send_pokes
        entry_tick(ctx)
        send_pokes(ctx)
        if now.timestamp()>=getattr(self,'access_migration_next',0):
            from .migrations import retire_access
            try:retire_access(ctx)
            except (ValueError,QueryError) as error:
                self.access_migration_next=now.timestamp()+60
                self.store.log('room_migration_error',str(error))
        for name, module in self.registry.items():
            state = states[name]
            if state['enabled']:
                try:
                    module.process(ctx, module.validate(state['config']))
                except (QueryError, ValueError, FatalError) as error:
                    # Isolate a broken feature; the other enabled features keep working.
                    key = 'module_error:' + name
                    text = str(error)
                    old = self.store.get(key, {})
                    if old.get('error') != text or now.timestamp() - old.get('at', 0) > 300:
                        self.store.log('module_error', module.name + ': ' + text, module=name)
                        self.store.put(key, dict(error=text, at=now.timestamp()))
                else:
                    self.store.put('module_error:' + name, {})
            elif hasattr(module, 'disabled'):
                try:
                    module.disabled(ctx)
                except ValueError as error:
                    self.store.log('module_error', module.name + ': ' + str(error), module=name)
        self.handle_commands(ctx, states)
        self.handle_jobs(ctx, states)
        blocks=self.store.get('movement_blocks',{})
        active={uid:entry for uid,entry in blocks.items() if uid in clients and clients[uid]['cid']==entry['source']
                and (entry['reason'] not in ('afk','afk_return') or
                     self.registry['afk'].active(clients[uid],states['afk']['config'])==(entry['reason']=='afk'))}
        if active!=blocks:self.store.put('movement_blocks',active)
        self.previous = copy.deepcopy(clients)
        return ctx

    def handle_commands(self, ctx, states):
        events = getattr(ctx.query, 'events', [])
        with self.lock:
            while self.voice_events:
                events.append(('notifytextmessage', [self.voice_events.popleft()]))
        while events:
            event, rows = events.popleft()
            if event == 'notifyclientleftview':
                from .voice_connection import departure
                for row in rows:
                    departure(self, row)
                continue
            if event != 'notifytextmessage':
                continue
            for row in rows:
                if row.get('targetmode') != '1':
                    continue
                client = next((c for c in ctx.clients.values() if str(c['clid']) == row.get('invokerid')
                               and c['uid'] == row.get('invokeruid')), None)
                text = chat_command(row.get('msg', ''))
                if not client:
                    continue
                uid = client['uid']
                if ctx.now.timestamp() - self.command_times.get(uid, 0) < 1:
                    continue
                self.command_times[uid] = ctx.now.timestamp()
                voice_bot = row.get('bot', 'aka_destek')
                if text.casefold() in ('!gel','!git'):
                    from .bot_calls import request_move
                    try:reply=request_move(ctx,voice_bot,home=text.casefold()=='!git',caller=dict(uid=uid,clid=client['clid']))
                    except (ValueError,QueryError) as error:reply=str(error)
                    try:
                        from .audio import AudioClient
                        self.music_worker.send(AudioClient(self.config.get('music_secret','/etc/ts3-panel/music.json')),voice_bot,client['clid'],reply)
                    except (ValueError,OSError):ctx.private(client,reply)
                    continue
                if text.casefold()=='!seslendir' or text.casefold().startswith('!seslendir '):
                    try:
                        self.speech_worker.enqueue(voice_bot,text.partition(' ')[2],caller=dict(uid=uid,clid=client['clid']))
                    except ValueError as error:
                        ctx.private(client,str(error))
                    continue
                if voice_bot != 'aka_destek':
                    music = states.get('music', {})
                    if music.get('enabled') and any(b['id'] == voice_bot and b['enabled'] for b in music['config']['bots']):
                        self.music_worker.enqueue_chat(client, voice_bot, text, music['config'])
                    continue
                if text.lower() in ('!yardim', '!yardım'):
                    ctx.private(client, 'Komutlar: !oda / !oda ad Yeni Ad / !oda sifre YeniSifre (silmek için -) / !oda limit 8 / !destek')
                elif client['muted']:
                    ctx.private(client, 'Önce hoparlörünüzü açın, sonra komutu tekrar deneyin.')
                elif text.lower() == '!destek' and states['support']['enabled']:
                    settings = states['support']['config']
                    try:
                        ctx.move(client, settings['waiting'], 'support_request', 'Destek bekleme odasına alındınız.')
                    except QueryError as error:
                        self.store.log('support_error',str(error),uid=uid)
                        ctx.private(client,'Destek odasına taşıma yetkisi eksik. Yönetici işlem kaydını kontrol edebilir.')
                elif (text.lower() == '!oda' or text.lower().startswith('!oda ')) and states['rooms']['enabled']:
                    try:
                        self.registry['rooms'].command(ctx, client, states['rooms']['config'], text)
                    except (QueryError, ValueError) as error:
                        self.store.log('room_command_error', str(error), uid=uid)
                        ctx.private(client, 'İşlem tamamlanamadı. Sunucu yöneticisi işlem kaydını kontrol edebilir.')
                else:
                    if text.lower().split(' ',1)[0] == '!oda' and not states['rooms']['enabled']:
                        ctx.private(client,'Kişisel oda özelliği şu anda kapalı. Yönetici panelden etkinleştirebilir.')
                    elif text.lower() == '!destek' and not states['support']['enabled']:
                        ctx.private(client,'Destek özelliği şu anda kapalı.')
                    else:
                        ctx.private(client, states.get('helper', {}).get('config', {}).get('unknown_message',
                                    'Kullanılabilir komutlar: !oda, !destek, !yardım.'))
        self.command_times = {uid: stamp for uid, stamp in self.command_times.items() if uid in ctx.clients}

    def handle_jobs(self, ctx, states):
        for job in self.store.pending(exclude=('music_action','speech_action','entry_announcement')):
            try:
                payload = json.loads(job['payload'])
                if job['kind'] == 'clan_bulk':
                    state = states['clans']
                    if not state['enabled']:
                        raise ValueError('Klan modülü kapalı.')
                    moved = 0
                    for uid in payload['uids']:
                        client = ctx.clients.get(uid)
                        if not client or uid in ctx.claimed or client['muted'] or ctx.exempt(client, state['config']):
                            continue
                        route = self.registry['clans'].destination(client, state['config'])
                        if route:
                            moved += bool(ctx.move(client, route['channel'], 'clan_bulk',
                                                   state['config']['message'] if state['config'].get('send_message', True) else '',
                                                   poke=state['config'].get('poke_message', '') if state['config'].get('send_poke', True) else '',
                                                   klan=route['name']))
                    result = f'{moved} kişi klan odasına taşındı.'
                elif job['kind'] == 'support_next':
                    if not states['support']['enabled']:
                        raise ValueError('Destek modülü kapalı.')
                    settings = states['support']['config']
                    queue = self.store.get('support_queue', [])
                    client = next((ctx.clients[u] for u in queue if u in ctx.clients and
                                   ctx.clients[u]['cid'] == settings['waiting']), None)
                    if not client:
                        raise ValueError('Sırada bekleyen yok.')
                    if not ctx.move(client, settings['destination'], 'support_take', settings['taken_message']):
                        raise ValueError('Görüşme odasına taşınamadı.')
                    self.store.put('support_queue', [u for u in queue if u != client['uid']])
                    sessions=self.store.get('support_sessions',{})
                    sessions[client['uid']]=settings['destination']
                    self.store.put('support_sessions',sessions)
                    result = client['name'] + ' destek odasına alındı.'
                elif job['kind'] in ('channel_create','channel_delete'):
                    from .channel_manager import create,delete
                    value=create(ctx,payload) if job['kind']=='channel_create' else delete(ctx,payload)
                    result=(f"{len(value['created'])} oda hazırlandı." if isinstance(value,dict) else value)
                    fresh={int(row['cid']):row for row in ctx.query.execute('channellist','-topic','-flags','-limits')}
                    ctx.channels.clear();ctx.channels.update(fresh)
                elif job['kind']=='bot_move':
                    from .bot_calls import request_move
                    result=request_move(ctx,payload['bot'],payload.get('cid'),home=payload.get('home',False))
                elif job['kind'] == 'banner_delete':
                    from .main_banner_control import remove
                    result = remove(ctx, payload.get('name'))
                elif job['kind'] == 'banner_update':
                    from .banner import apply_banner
                    result=apply_banner(ctx,payload)
                elif job['kind'] == 'poke':
                    sent, failed = 0, 0
                    for recipient in payload['recipients']:
                        client = ctx.clients.get(recipient['uid'])
                        if not client or client['clid'] != recipient['clid'] or client.get('is_bot'):
                            continue
                        try:
                            ctx.query.execute('clientpoke', clid=client['clid'], msg=payload['message'])
                            sent += 1
                        except QueryError:
                            failed += 1
                    result = f'Dürtme gönderildi: {sent} kişi. Gönderilemeyen: {failed} kişi.'
                elif job['kind'] == 'music_action':
                    from .audio import AudioClient
                    music = states['music']
                    if not music['enabled'] or not any(b['id'] == payload['bot'] and b['enabled'] for b in music['config']['bots']):
                        raise ValueError('Müzik botu artık etkin değil.')
                    AudioClient(self.config.get('music_secret', '/etc/ts3-panel/music.json')).action(
                        payload['bot'], payload['action'], payload.get('value'))
                    result = 'Müzik işlemi uygulandı: ' + payload['bot'] + ' · ' + payload['action']
                else:
                    raise ValueError('İşlem türü desteklenmiyor.')
                self.store.finish(job['id'], result)
                self.store.log('job_done', result, job=job['id'])
            except (ValueError, QueryError) as error:
                self.store.finish(job['id'], str(error), ok=False)
                self.store.log('job_failed', str(error), job=job['id'])

    def run(self):
        delay = 5
        while not self.stop.is_set():
            try:
                clock = self.config['clock']
                with Query(clock['query_port']) as query:
                    query.login(clock['credentials']['username'], clock['credentials']['password'])
                    select_server(query, clock)
                    query.execute('clientupdate', client_nickname='Yönetim Query')
                    query.execute('servernotifyregister', event='textprivate')
                    try:
                        query.execute('servernotifyregister', event='server')
                    except QueryError as error:
                        if error.code != 2568:
                            raise
                        self.store.log('voice_notifications', 'TeamSpeak ayrılma bildirimlerine izin vermedi. Ses motoru izleniyor.')
                    channels, groups, next_refresh = {}, [], 0
                    first = True
                    self.store.log('connection', 'TeamSpeak bağlantısı kuruldu.')
                    while not self.stop.is_set():
                        if time.monotonic() >= next_refresh:
                            channels = {int(c['cid']): c for c in query.execute('channellist', '-topic', '-flags', '-limits')}
                            groups = [dict(id=int(g['sgid']), name=g['name'], type=int(g['type']))
                                      for g in query.execute('servergrouplist') if g.get('type') == '1']
                            self.groups = groups
                            next_refresh = time.monotonic() + 10
                        rows = query.execute('clientlist', '-uid', '-voice', '-groups', '-away', '-times', '-ip')
                        clients = normalize(rows)
                        self.process(query, clients, channels, first=first)
                        first = False
                        with self.lock:
                            self.snapshot = dict(connected=True, clients=list(clients.values()),
                                                 channels=list(channels.values()), groups=groups, error='',
                                                 updated=dt.datetime.now(dt.timezone.utc).isoformat())
                        delay = 5
                        self.stop.wait(0.25)
            except (OSError, ConnectionError, UnicodeError, QueryError, FatalError) as error:
                message = str(error) if isinstance(error, (QueryError, FatalError)) else 'TeamSpeak bağlantısı kurulamadı.'
                with self.lock:
                    self.snapshot.update(connected=False, error=message)
                self.store.log('connection_error', message)
                if isinstance(error, QueryError) and error.code == 524:
                    delay = 610
                self.stop.wait(delay)
                delay = min(delay * 2, 300)
            except Exception as error:
                with self.lock:
                    self.snapshot.update(connected=False, error='Bot işlemi yeniden başlatılıyor. İşlem geçmişini kontrol edin.')
                self.store.log('worker_error', 'Beklenmeyen işlem hatası: ' + type(error).__name__)
                self.stop.wait(10)
