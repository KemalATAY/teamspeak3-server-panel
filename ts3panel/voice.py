"""Maintain native voice sessions and move only an authenticated bot to its room."""
import hashlib
import json
from .audio import AudioClient, AudioError
from .query import QueryError
from .voice_connection import NativeLog, RECONNECT, RECONNECT_KEYS, address, diagnosis, report_problem, settings


def connected(bot):
    return bot.get('Id') is not None and bot.get('Status') in (2, 'Connected')


def publish(ctx, cache, key, status, now):
    if status != cache.get('status') or now - cache.get('published_at', 0) >= 5:
        ctx.store.put('voice_state:'+key, dict(status, at=now))
        cache['published_at'] = now
    cache['status'] = status
    return status


def sync(ctx, bot, maximum_volume=80, ensure_talk=False):
    key = bot['id']
    visit = ctx.store.get('bot_calls', {}).get(key, {})
    if visit.get('cid') in ctx.channels:
        bot = dict(bot, channel=visit['cid'])
    now = ctx.now.timestamp()
    override = getattr(ctx.engine, 'voice_overrides', {}).get(key, {})
    if override.get('expires', 0) > now and override.get('cid') in ctx.channels:
        bot = dict(bot, channel=override['cid'])
    cache = ctx.engine.__dict__.setdefault('voice_cache', {}).setdefault(key, {})
    profile = settings(ctx.store, ctx.config)
    stamp = (profile.get('host'), profile['port'], profile.get('password_hash'), ctx.store.get('voice_retry', 0))
    if cache.get('request') != stamp:
        previous_request = cache.get('request')
        cache['force_retry'] = bool(previous_request and previous_request[-1] != stamp[-1])
        cache.update(request=stamp, next_check=0, next_connect=0, attempts=0)
        cache.pop('connecting_since', None)
        cache.pop('active_reason', None)
        cache.pop('ban', None)
    if now < cache.get('next_check', 0):
        if cache.get('error'):
            raise AudioError(cache['error'])
        return cache.get('status', {})
    cache['next_check'] = now + 0.8
    target = address(profile['host'], profile['port']) if profile['host'] else ''
    status = dict(id=key, name=bot['name'], connected=False, status='Bağlanıyor', detail='', address=target)
    previous_connected = cache.get('status', {}).get('connected', False)
    try:
        api = AudioClient(ctx.config.get('music_secret','/etc/ts3-panel/music.json'))
        current = api.call('bot','list') or []
        live = next((b for b in current if b.get('Name') == key), {})
        if not target and live and not cache.get('legacy_address'):
            detected = live.get('Server') or api.call('settings','bot','get',key,'connect.address')
            if isinstance(detected, str):
                cache['legacy_address'] = detected
        status['address'] = target or cache.get('legacy_address') or address('127.0.0.1', profile['port'])
        logs = getattr(ctx.engine, 'voice_diagnostics', None)
        if logs is None:
            logs = ctx.engine.voice_diagnostics = NativeLog()
        logs.read(ctx.config.get('music_data','/var/lib/ts3-audio'), current)
        sequence, detail = logs.notices.get(key, (0,''))
        if sequence > cache.get('diagnostic_sequence',0):
            cache['diagnostic_sequence'] = sequence
            if not connected(live):
                cache['active_reason'] = detail
                report_problem(ctx.store, cache, key, detail, now)
                if 'ban nedeniyle' in detail: cache['ban'] = True
        desired = {'connect.channel':'', 'connect.name':bot['name'], 'run':str(bot['enabled']).lower(),
                   'generate_status_avatar':'false', 'audio.max_user_volume':maximum_volume}
        desired.update({'reconnect.'+k:RECONNECT for k in RECONNECT_KEYS})
        if target:
            desired['connect.address'] = target
        elif not live and 'digest' not in cache:
            desired['connect.address'] = status['address']
        if 'password_hash' in profile:
            desired['connect.server_password.hashed'] = 'true'
            desired['connect.server_password.pw'] = profile['password_hash']
        digest = hashlib.sha256(json.dumps(desired,sort_keys=True).encode()).hexdigest()
        if cache.get('digest') != digest:
            if not live:
                api.call('settings','create',key)
            fingerprint = hashlib.sha256(json.dumps([target,profile.get('password_hash')]).encode()).hexdigest()
            old_fingerprint = ctx.store.get('voice_applied:'+key)
            prior_target = live.get('Server')
            reconnect = bool(live.get('Id') is not None and
                             ((target and prior_target and prior_target != target) or
                              (old_fingerprint != fingerprint and (old_fingerprint or 'password_hash' in profile))))
            for name, value in desired.items():
                api.call('settings','bot','set',key,name,value)
            if reconnect:
                api.call('bot','disconnect',scope=key)
                live = {}
                cache.pop('connecting_since',None)
                cache['next_connect'] = 0
            ctx.store.put('voice_applied:'+key,fingerprint)
            cache['digest'] = digest
        if not bot['enabled']:
            if live.get('Id') is not None:
                api.call('bot','disconnect',scope=key)
            status['status'] = 'Kapalı'
        else:
            if cache.get('force_retry'):
                if live.get('Id') is not None and not connected(live):
                    api.call('bot','disconnect',scope=key)
                    live = {}
                cache['force_retry'] = False
            if previous_connected and not connected(live):
                if not cache.get('active_reason'):
                    report_problem(ctx.store, cache, key, 'Botun TeamSpeak bağlantısı kesildi.', now)
                cache.update(next_connect=0, attempts=0)
            if not connected(live):
                since = cache.setdefault('connecting_since', now)
                if live.get('Id') is not None and now-since >= 90 and not cache.get('ban'):
                    api.call('bot','disconnect',scope=key)
                    live = {}
                    cache.update(connecting_since=now,next_connect=0)
                if live.get('Id') is None and now >= cache.get('next_connect',0) and not cache.get('ban'):
                    attempt=cache.get('attempts',0)
                    cache['attempts']=attempt+1
                    cache['next_connect']=now+(1,2,5,10,30)[min(attempt,4)]
                    live = api.call('bot','connect','template',key) or {}
                if not connected(live):
                    if cache.get('ban'):
                        status['status']='Giriş engellendi'
                    elif live.get('Id') is None:
                        status.update(status='Yeniden denenecek', retry_at=cache.get('next_connect',0))
                    if not cache.get('active_reason') and now-since >= 8:
                        cache['active_reason']='TeamSpeak oturumu doğrulanamadı. Ses motoru kesin bir neden bildirmedi. Sunucu adresi, UDP portu ve giriş parolasını kontrol et.'
                        report_problem(ctx.store,cache,key,cache['active_reason'],now)
                    status['detail']=cache.get('active_reason','')
            if connected(live):
                for name in ('connecting_since','active_reason','ban'):
                    cache.pop(name,None)
                cache.update(attempts=0,next_connect=0)
                status['status'] = 'Sunucu kimliği doğrulanıyor'
                own = api.call('bot','info','client',scope=key) or {}
                uid, clid = own.get('Uid'), own.get('Id')
                if isinstance(uid,dict):
                    uid = uid.get('Value')
                if isinstance(clid,dict):
                    clid = clid.get('Value')
                # Own client ID comes from the authenticated native API, never from a nickname.
                client = next((c for c in ctx.clients.values() if str(c['clid'])==str(clid)
                               and uid and c['uid']==uid),None)
                if client:
                    uid = client['uid']
                    status.update(connected=True,status='Bağlı')
                    cache['verified_uid'] = uid
                    if not previous_connected:
                        ctx.store.log('bot_connected','Botun TeamSpeak bağlantısı doğrulandı.',bot=key)
                    client['is_bot'] = True
                    ctx.store.put('voice_identity:'+key,dict(uid=uid,clid=client['clid']))
                    group = ctx.config.get('voice_group')
                    if group and group not in client['groups']:
                        try:
                            ctx.query.execute('servergroupaddclient',sgid=group,cldbid=client['dbid'])
                            client['groups'].append(group)
                        except QueryError as error:
                            if error.code != 2568:
                                raise
                            status['detail']='Sunucu yöneticisi doğrulanmış ses botuna ses grubunu TeamSpeak üzerinden vermeli.'
                    if bot['channel'] not in ctx.channels:
                        raise AudioError('Botun hedef odası bulunamadı. Panelden oda seçin.')
                    if client['cid'] != bot['channel']:
                        try:
                            ctx.query.execute('clientmove',clid=client['clid'],cid=bot['channel'])
                        except QueryError as error:
                            if error.code!=2568:raise
                            # A bot already in an admin group may be protected against other clients moving it.
                            # Its authenticated voice connection can enter its own target room instead.
                            api.call('bot','move',bot['channel'],scope=key)
                        client['cid'] = bot['channel']
                        cache.pop('talker_grant',None)
                    needed_talk=int(ctx.channels[client['cid']].get('channel_needed_talk_power',0))
                    if ensure_talk and needed_talk>100:
                        grant=(client['clid'],client['cid'],needed_talk)
                        if cache.get('talker_grant')!=grant:
                            # Grant only the verified native identity, after its final channel move.
                            ctx.query.execute('clientedit',clid=client['clid'],client_is_talker=1)
                            cache['talker_grant']=grant
                    if client['name'] != bot['name']:
                        api.call('bot','name',bot['name'],scope=key)
                else:
                    status.update(connected=False, status='Sunucu kimliği doğrulanıyor')
                    since = cache.setdefault('identity_since', now)
                    if now - since >= 8:
                        status['detail'] = 'Ses istemcisi bağlı ancak yönetilen TS3 sunucusunda aynı kimlik doğrulanamadı. Sunucu adresini kontrol et.'
                        report_problem(ctx.store, cache, key, status['detail'], now)
                if client:
                    cache.pop('identity_since', None)
        cache.pop('error',None)
        return publish(ctx,cache,key,status,now)
    except (ValueError,OSError,QueryError) as error:
        raw = 'Ses altyapısına ulaşılamadı.' if isinstance(error,OSError) else str(error)
        detail = diagnosis(raw) or raw
        if status['connected']:
            status.update(status='Bağlı, oda işlemi bekliyor',detail=detail)
        else:
            status.update(status='Bağlantı başarısız',detail=detail)
        if 'ban nedeniyle' in detail:
            cache['ban']=True
        cache.update(next_check=now+10,error=detail,active_reason=detail)
        if not cache.get('ban'):
            status['retry_at']=now+10
        report_problem(ctx.store,cache,key,detail,now)
        publish(ctx,cache,key,status,now)
        raise AudioError(detail) from error
