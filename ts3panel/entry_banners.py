"""Temporary server-wide join banners. Only the Query worker writes live TS3 settings."""
import base64
import binascii
import json
import re
import secrets
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from .query import QueryError
from .registry import ValidationError

LOCK = threading.RLock()
RULES = 'entry_banner_rules'
RUN = 'entry_banner_run'
IMAGE = re.compile(r'[0-9a-f]{40}\.(?:png|gif)')
AUDIO = re.compile(r'[0-9a-f]{48}\.mp3')
VOICES = {'tr-TR-AhmetNeural', 'tr-TR-EmelNeural', 'en-US-GuyNeural', 'en-US-JennyNeural'}
DEFAULT_VOICE = 'tr-TR-AhmetNeural'
DEFAULT_SPEECH = 'Sunucumuza hoş geldiniz!'


DEFAULT_POKE = 'Özel misafirimiz sunucuya katıldı!'
# TS3 accepts zero or at least 60 here. Each immediate switch uses its own image URL.
REFRESH_SECONDS = 60


def validate(data):
    if not isinstance(data, dict):
        raise ValidationError('Kişi ve gösterim süresini gir.')
    uid = checked_uid(data.get('uid'))
    return validate_fields(data, uid)


def checked_uid(uid):
    try:
        uid = uid.strip()
        raw = base64.b64decode(uid, validate=True)
        if len(raw) != 20 or base64.b64encode(raw).decode() != uid:
            raise ValueError()
    except (AttributeError, ValueError, binascii.Error):
        raise ValidationError('Geçerli bir TeamSpeak UID’si gir veya ismini aratıp kişiyi seç.') from None
    return uid


def validate_fields(data, uid):
    seconds = data.get('seconds', 20)
    if type(seconds) is not int or not 1 <= seconds <= 86400:
        raise ValidationError('Gösterim süresini 1–86400 saniye arasında gir.')
    name, text = data.get('name', ''), data.get('text', '')
    enabled, voice = data.get('announce', False), data.get('voice', DEFAULT_VOICE)
    if not isinstance(name, str) or len(name)>100 or any(ord(c)<32 for c in name):
        raise ValidationError('Kişi ismini tek satırda gir.')
    if type(enabled) is not bool or not isinstance(voice,str) or voice not in VOICES:
        raise ValidationError('Anons için bir ses seç.')
    if not isinstance(text,str) or len(text)>300 or (enabled and not text.strip()):
        raise ValidationError('Anons açıkken en fazla 300 karakterlik bir metin gir.')
    poke = data.get('poke', False)
    message = data.get('poke_text', '')
    recipients = data.get('recipients', {})
    if type(poke) is not bool or not isinstance(recipients, dict) or len(recipients) > 256:
        raise ValidationError('En fazla 256 poke alıcısı seçebilirsin.')
    if not isinstance(message, str) or len(message.encode('utf-16-le')) > 200 or any(ord(c)<32 for c in message):
        raise ValidationError('Poke metnini tek satırda, en fazla 100 karakter gir.')
    people = {}
    for identity, label in recipients.items():
        if not isinstance(label, str) or len(label)>100 or any(ord(c)<32 for c in label):
            raise ValidationError('Alıcı ismi geçersiz.')
        people[checked_uid(identity)] = label.strip()
    if poke and (not people or not message.strip()):
        raise ValidationError('Poke açıkken alıcı seç ve mesajı yaz.')
    return dict(uid=uid, name=name.strip(), seconds=seconds, announce=enabled, voice=voice, text=text.strip(),
                poke=poke, poke_text=message.strip(), recipients=people)


def rules(store):
    return store.get(RULES, {})


def active(store):
    return store.get(RUN, {}).get('active', {})


def clean_files(store, rule):
    if not rule:
        return
    kept = [*rules(store).values(), active(store), store.get('host_banner', {})]
    for field, folder, pattern in [('file','banners',IMAGE), ('audio','entry-audio',AUDIO)]:
        filename = rule.get(field, '')
        if not pattern.fullmatch(filename) or any(r.get(field)==filename or r.get('name')==filename for r in kept):
            continue
        path = store.path.parent/folder/filename
        if not path.is_symlink():
            path.unlink(missing_ok=True)


def save_rule(store, data, source, base_url, old_uid=None):
    import asyncio
    from .banner import normalize
    from .speech_worker import synthesize
    item = validate(data)
    base = urlsplit(base_url)
    if base.scheme not in ('http','https') or not base.netloc:
        raise ValidationError('Panelin yayın adresi geçersiz.')
    with LOCK:
        old = rules(store).get(old_uid)
        if old_uid is not None and not old:
            raise ValidationError('Bu kayıt kaldırılmış. Listeyi yenile.')
        if old and data.get('revision') != old.get('revision'):
            raise ValidationError('Bu kayıt değişti. Listeyi yenile.')
        if item['uid'] != old_uid and item['uid'] in rules(store):
            raise ValidationError('Bu kişi zaten ekli. Listedeki Düzenle düğmesini kullan.')
        if not source and not old:
            raise ValidationError('Karşılama görselini seç.')
    fresh = {}
    try:
        if source:
            fresh['file'] = normalize(source,store.path.parent/'banners')['name']
        item['file'] = fresh.get('file') or old['file']
        item['url'] = old['url'] if old and not source else base_url.rstrip('/')+'/assets/banner/'+item['file']
        if item['announce']:
            if old and old.get('audio') and old['text']==item['text'] and old['voice']==item['voice'] and (store.path.parent/'entry-audio'/old['audio']).is_file():
                item['audio'] = old['audio']
            else:
                folder=store.path.parent/'entry-audio'
                folder.mkdir(exist_ok=True,mode=0o700)
                fresh['audio']=secrets.token_hex(24)+'.mp3'
                try:
                    asyncio.run(synthesize(item['text'],folder/fresh['audio'],dict(voice=item['voice'],rate=-10)))
                except Exception as error:
                    raise ValidationError('Anons sesi hazırlanamadı. Tekrar dene veya anonsu kapatarak kaydet.') from error
                item['audio']=fresh['audio']
        item['revision']=secrets.token_hex(8)
        with LOCK:
            entries=rules(store)
            if entries.get(old_uid)!=old or (item['uid']!=old_uid and item['uid'] in entries):
                raise ValidationError('Kayıt bu sırada değişti. Listeyi yenile.')
            if old_uid:entries.pop(old_uid)
            entries[item['uid']]=item
            store.put(RULES,entries)
            clean_files(store,old)
        return item
    except BaseException:
        with LOCK:clean_files(store,fresh)
        raise


def remove_rule(store, uid, revision):
    with LOCK:
        entries=rules(store)
        item=entries.get(uid)
        if not item or item['revision']!=revision:
            raise ValidationError('Kayıt değişmiş veya kaldırılmış. Listeyi yenile.')
        del entries[uid]
        store.put(RULES,entries)
        clean_files(store,item)


def original(ctx):
    try:
        rows=ctx.query.execute('serverinfo')
    except QueryError as error:
        if error.code!=2568:raise
        rows=[]
    info=rows[0] if rows else {}
    if 'virtualserver_hostbanner_gfx_url' in info:
        return dict(url=info['virtualserver_hostbanner_gfx_url'],mode=int(info.get('virtualserver_hostbanner_mode',2)),
                    interval=int(info.get('virtualserver_hostbanner_gfx_interval',300)))
    main=ctx.store.get('host_banner',{})
    if 'url' not in main:
        raise ValidationError('Ana banner okunamadı. Sunucu bannerı bölümünden önce ana görseli kaydet.')
    return dict(url=main['url'],mode=2,interval=300)


def show(query, url, mode, interval):
    query.execute('serveredit',virtualserver_hostbanner_gfx_url=url,
                  virtualserver_hostbanner_mode=mode,virtualserver_hostbanner_gfx_interval=interval)


def save_state(store, run, announcement=None):
    with store.connect() as db:
        db.execute('INSERT OR REPLACE INTO state(key,value) VALUES(?,?)',(RUN,json.dumps(run)))
        if announcement:
            db.execute("INSERT INTO jobs(kind,payload,created) VALUES('entry_announcement',?,strftime('%Y-%m-%dT%H:%M:%fZ','now'))",
                       (json.dumps(announcement),))


def joined(ctx):
    current = {c['clid']: uid for uid, c in ctx.clients.items()}
    events = getattr(ctx.query, 'entry_notifications', None)
    if ctx.first:
        if events is not None:
            events.clear()
        ctx.engine.entry_sessions = current
        return []
    known = getattr(ctx.engine, 'entry_sessions', {v['clid']: uid for uid, v in ctx.previous.items()})
    arrivals, left, entered = [], set(), set()
    while events:
        event, row = events.popleft()
        try:
            clid = int(row['clid'])
        except (KeyError, TypeError, ValueError):
            continue
        if event == 'notifyclientleftview':
            known.pop(clid, None)
            left.add(clid)
            entered.discard(clid)
        elif str(row.get('client_type', '0')) == '0':
            uid = row.get('client_unique_identifier') or current.get(clid)
            if uid:
                if known.get(clid) != uid:
                    arrivals.append(uid)
                known[clid] = uid
                entered.add(clid)
                left.discard(clid)
    for clid, uid in current.items():
        if clid not in left and clid not in entered and known.get(clid) != uid:
            arrivals.append(uid)
            known[clid] = uid
    ctx.engine.entry_sessions = {clid: uid for clid, uid in known.items() if clid in current or clid in entered}
    return arrivals


def enqueue_pokes(ctx, rule):
    if not rule.get('poke'):
        return
    people = rule.get('recipients', {})
    present = [ctx.clients[uid] for uid in people if uid in ctx.clients]
    pending = getattr(ctx.engine, 'entry_pokes', [])
    if present:
        pending.append(dict(uid=rule['uid'], message=rule['poke_text'], sent=0, failed=0,
                            offline=len(people)-len(present),
                            sessions=[(c['uid'], c['clid']) for c in present]))
        ctx.engine.entry_pokes = pending


def send_pokes(ctx):
    queue = getattr(ctx.engine, 'entry_pokes', [])
    # Bound the Query time spent on recipients so the banner's timer stays responsive.
    remaining = 2
    while queue and remaining:
        item = queue[0]
        uid, clid = item['sessions'].pop(0)
        person = ctx.clients.get(uid)
        if person and person['clid'] == clid:
            if ctx.poke(person, item['message']):
                item['sent'] += 1
            else:
                item['failed'] += 1
            remaining -= 1
        else:
            item['offline'] += 1
        if not item['sessions']:
            ctx.store.log('entry_poke', f"{item['sent']} kişiye giriş poke’u gönderildi.",
                          uid=item['uid'], sent=item['sent'], offline=item['offline'], failed=item['failed'])
            queue.pop(0)


def tick(ctx):
    with LOCK:
        started = time.monotonic()
        arrivals = joined(ctx)
        entries=rules(ctx.store)
        run=ctx.store.get(RUN,{})
        ctx.entry_announcers = {uid for uid, rule in entries.items() if rule.get('announce')}
        idle = ctx.store.get('entry_banner_idle', {})
        if not entries and not run and not idle:
            return
        queue=run.setdefault('queue',[])
        live=run.get('active',{})
        now=ctx.now.timestamp()
        for uid in arrivals:
            if uid not in entries:
                continue
            rule = entries[uid]
            if uid == live.get('uid'):
                old = live
                live = dict(rule,token=secrets.token_hex(10),base=old['base'],
                            phase='starting',until=now+rule['seconds'])
                run['active'] = live
            else:
                old = None
                queue.append(uid)
            save_state(ctx.store, run)
            if old:
                clean_files(ctx.store, old)
            enqueue_pokes(ctx, rule)
        if now < getattr(ctx.engine,'entry_banner_retry',0):return
        try:
            if not live:
                main = ctx.store.get('host_banner', {})
                if entries and main.get('url') and idle.get('url') != main['url']:
                    actual = original(ctx)
                    if actual['url'] == main['url']:
                        show(ctx.query, actual['url'], 2, REFRESH_SECONDS)
                        ctx.store.put('entry_banner_idle', actual)
                elif not entries and idle:
                    actual = original(ctx)
                    if actual['url'] == idle['url']:
                        show(ctx.query, **idle)
                    ctx.store.put('entry_banner_idle', {})
            if live and (now>=live['until'] or live['uid'] not in entries):
                restore = dict(live['base'])
                if entries and restore['url'] == ctx.store.get('host_banner', {}).get('url'):
                    restore.update(interval=REFRESH_SECONDS, mode=2)
                show(ctx.query, **restore)
                run.pop('active',None)
                save_state(ctx.store,run if queue else {})
                clean_files(ctx.store,live)
                live={}
            if not live:
                while queue and queue[0] not in entries:queue.pop(0)
                if not queue:
                    if run.get('active') or ctx.store.get(RUN,{}):save_state(ctx.store,{})
                    return
                base=original(ctx)
                chosen=entries[queue.pop(0)]
                token=secrets.token_hex(10)
                live=dict(chosen,token=token,base=base,until=now+chosen['seconds'],phase='starting')
                run['active']=live
                save_state(ctx.store,run)
            if live['phase']=='starting':
                origin=live['url'].rsplit('/assets/banner/',1)[0]
                show(ctx.query,origin+'/assets/entry-banner/'+live['token']+'/'+live['file'], 2, REFRESH_SECONDS)
                live['phase']='showing'
                live['until'] = now + live['seconds'] + int(time.monotonic() - started)
                announce=dict(token=live['token'],audio=live.get('audio'),until=live['until']) if live.get('announce') else None
                save_state(ctx.store,run,announce)
                worker = getattr(ctx.engine, 'speech_worker', None)
                if announce and worker:
                    for bot in ctx.store.get('speech_busy', {}):
                        worker.cancel(bot, reason='entry')
                ctx.store.log('entry_banner', (live['name'] or live['uid'])+' için giriş bannerı gösteriliyor.',seconds=live['seconds'])
        except (QueryError,ValidationError) as error:
            ctx.engine.entry_banner_retry=now+3
            message=str(error)
            if getattr(ctx.engine,'entry_banner_error',None)!=message:
                ctx.engine.entry_banner_error=message
                ctx.store.log('entry_banner_error',message)
        else:
            ctx.engine.entry_banner_error=None
