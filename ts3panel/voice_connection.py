"""Owner settings and observations for the native TeamSpeak voice connections."""
import base64
import hashlib
import ipaddress
import json
import os
import re
import time
from pathlib import Path

from .registry import ValidationError


RECONNECT = json.dumps(['1s', '2s', '5s', '10s', '30s', 'repeat last'])
RECONNECT_KEYS = ('onkick', 'ontimeout', 'onerror', 'onshutdown')


def address(host, port):
    return f'[{host}]:{port}' if ':' in host else f'{host}:{port}'


def validate_address(host, port):
    if not isinstance(host, str) or not host.strip() or len(host) > 255:
        raise ValidationError('TeamSpeak sunucusunun IP adresini veya alan adını gir.')
    if type(port) not in (str, int) or not re.fullmatch(r'[0-9]{1,5}', str(port)) or not 1 <= int(port) <= 65535:
        raise ValidationError('Ses portu 1 ile 65535 arasında olmalı.')
    host = host.strip()
    if host.startswith('[') and host.endswith(']'):
        host = host[1:-1]
    if '%' in host:
        raise ValidationError('IP adresini ağ arabirimi eki olmadan gir.')
    try:
        host = str(ipaddress.ip_address(host))
    except ValueError:
        try:
            host = host.rstrip('.').encode('idna').decode('ascii').lower()
        except UnicodeError:
            raise ValidationError('Sunucu adı geçersiz.') from None
        if (not host or len(host) > 253 or re.fullmatch(r'[0-9.]+', host)
                or any(not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', s) for s in host.split('.'))):
            raise ValidationError('Sunucu adresini gir. Portu ayrı alana yaz.')
    return host, int(port)


def settings(store, config):
    profile = store.get('voice_connection', {})
    return {'host': config['clock'].get('voice_host', ''), 'port': config['clock'].get('voice_port', 9987), **profile}


def save(store, data):
    if not isinstance(data, dict):
        raise ValidationError('Bağlantı ayarları geçersiz.')
    host, port = validate_address(data.get('host'), data.get('port'))
    mode = data.get('password_mode', 'keep')
    password = data.get('password', '')
    if (mode not in ('keep', 'set', 'clear') or not isinstance(password, str)
            or (mode == 'set' and not 1 <= len(password.encode('utf-8')) <= 256)
            or (mode != 'set' and password)):
        raise ValidationError('Sunucu parolası seçimini kontrol et.')
    # The TS3 protocol accepts its password digest. Plaintext is never persisted or echoed.
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute("SELECT value FROM state WHERE key='voice_connection'").fetchone()
        old = json.loads(row[0]) if row else {}
        value = dict(old, host=host, port=port)
        if mode == 'set':
            value['password_hash'] = base64.b64encode(hashlib.sha1(password.encode('utf-8')).digest()).decode('ascii')
        elif mode == 'clear':
            value['password_hash'] = ''
        changed = old != value
        if changed:
            db.execute('INSERT OR REPLACE INTO state(key,value) VALUES(?,?)', ('voice_connection', json.dumps(value)))
    if changed:
        store.log('voice_settings', 'Ses botlarının bağlantı ayarları kaydedildi.', address=address(host, port))
    return changed


def diagnosis(message):
    """Only known error descriptions go from native logs to the owner interface."""
    text = message.lower().replace('_', ' ')
    if 'wrong password' in text and 'security level' in text:
        return 'Ses motoru adres, parola, kimlik düzeyi veya giriş odası seçeneklerinden hangisinin reddedildiğini bildirmedi.'
    if ('password' in text or 'parola' in text) and any(w in text for w in ('wrong', 'invalid', 'incorrect', 'hatalı')):
        return 'Giriş odasının parolası reddedildi.' if 'channel' in text else 'TeamSpeak sunucu parolası reddedildi.'
    for words, reason in [
        (('is banned', 'failed banned', 'you are banned'), 'TeamSpeak bu botun girişini ban nedeniyle reddetti.'),
        (('security level', 'validate identity'), 'Bot kimliğinin güvenlik seviyesi sunucunun istediği düzeyin altında.'),
        (('same identity', 'too many clones'), 'Aynı bot kimliğinden açık bağlantı var.'),
        (('server is full', 'server full', 'maxclients reached'), 'Sunucudaki boş slotlar dolu.'),
        (('nickname is already', 'nickname in use'), 'Botun giriş adı başka bir bağlantıda kullanılıyor.'),
        (('client version', 'outdated version'), 'Sunucu bu ses istemcisinin sürümünü kabul etmedi.'),
        (('could not resolve', 'could not resolve host', 'name or service not known', 'no such host'), 'Sunucu adı çözümlenemedi.'),
        (('connection refused',), 'Bağlantı reddedildi (Connection refused).'),
        (('timeout', 'timed out', 'no reply', 'no response'), 'TeamSpeak ses sunucusundan süresinde yanıt gelmedi.'),
        (('channel not found', 'channel does not exist', 'invalid channel id'), 'Giriş odası bulunamadı.'),
        (('could not connect', 'failed to connect'), 'Ses motoru TeamSpeak bağlantısını kuramadı. Daha ayrıntılı neden bildirmedi.'),
    ]:
        if any(word in text for word in words):
            return reason
    return ''


class NativeLog:
    """Read only new, bot-attributable connection events from the audio engine."""
    def __init__(self):
        self.file_id = None
        self.offset = 0
        self.owners = {}
        self.checked = 0
        self.sequence = 0
        self.notices = {}
        self.unassigned = {}

    def read(self, directory, bots):
        now = time.monotonic()
        if now < self.checked:
            return
        self.checked = now + 0.8
        current = {str(b['Id']): b['Name'] for b in bots if b.get('Id') is not None and b.get('Name')}
        try:
            files = Path(directory, 'logs').glob('ts3audiobot_*.log')
            path = max(files, key=lambda p: p.stat().st_mtime_ns, default=None)
            if not path:
                return
            with path.open('rb') as src:
                stat = os.fstat(src.fileno())
                ident = (stat.st_dev, stat.st_ino)
                if self.file_id is None:
                    self.offset = stat.st_size
                elif self.file_id != ident or stat.st_size < self.offset:
                    self.offset = 0
                self.file_id = ident
                start = max(self.offset, stat.st_size - 65536)
                clipped = start > self.offset
                # Only advance past complete records; the next poll completes a partial line.
                src.seek(start)
                data = src.read(65536)
                complete = data.rfind(b'\n') + 1
                self.offset = start + complete
            lines = data[:complete].decode('utf-8', 'replace').splitlines()
            if clipped:
                lines = lines[1:]
            for line in lines:
                parts = line.split('|', 3)
                if len(parts) != 4 or parts[1].strip() not in ('WARN','ERROR','DEBUG','INFO'):
                    continue
                slot = parts[2].strip()
                previous_owner = self.owners.get(slot)
                owner = current.get(slot, previous_owner)
                msg = parts[3]
                if not re.search(r'Could not connect|failed to connect|is banned|same identity|security level|Bot disconnected\. Reason:', msg, re.I):
                    continue
                reason = diagnosis(msg)
                if reason:
                    if owner and owner == previous_owner:
                        self.sequence += 1
                        self.notices[owner] = (self.sequence, reason)
                    elif slot in ('Api','') or slot.isdecimal():
                        self.unassigned = dict(detail=reason, at=time.time())
        except OSError:
            pass
        finally:
            self.owners = current


def report_problem(store, cache, key, detail, now):
    old = cache.get('last_problem', {})
    if old.get('detail') != detail or now - old.get('at', 0) >= 300:
        cache['last_problem'] = {'detail': detail, 'at': now}
        store.put('voice_problem:'+key, cache['last_problem'])
        store.log('voice_problem', detail, bot=key)


def departure(engine, row):
    reasons = {'3':'TeamSpeak ses bağlantısı zaman aşımına uğradı.', '5':'Bot TeamSpeak sunucusundan kicklendi.',
               '6':'TeamSpeak bu botun girişini ban nedeniyle reddetti.', '7':'TeamSpeak sunucusu durdu.',
               '11':'TeamSpeak sunucusu kapandı.', '1000':'Ses bağlantısı kesildi.'}
    detail = reasons.get(str(row.get('reasonid')))
    if not detail:
        return
    previous = next((c for c in engine.previous.values() if str(c['clid']) == str(row.get('clid'))), None)
    if not previous:
        return
    for key, cache in getattr(engine, 'voice_cache', {}).items():
        if cache.get('verified_uid') == previous['uid']:
            report_problem(engine.store, cache, key, detail, time.time())
            cache.update(next_connect=0, next_check=0, active_reason=detail)
            if str(row.get('reasonid')) == '6':
                cache['ban'] = True


def public_state(engine, store, config):
    profile = settings(store, config)
    modules = store.modules()
    music = modules['music']
    helper = modules['helper']
    bots = [dict(b, enabled=bool(music['enabled'] and b['enabled'])) for b in music['config']['bots']]
    bots.append({'id':'aka_destek', 'name':helper['config']['name'],
                 'enabled':bool(helper['enabled'] and helper['config']['channel'])})
    with engine.lock:
        query_online = engine.snapshot['connected']
    cutoff = max(time.time()-35, getattr(engine,'voice_started_at',0))
    for i, bot in enumerate(bots):
        key = bot['id']
        state = store.get('voice_state:'+key, {})
        fresh = query_online and state.get('at',0) >= cutoff
        detail = state.get('detail','') if fresh else ''
        status = state.get('status','Bağlantı kontrolü bekleniyor') if fresh else 'Bağlantı kontrolü bekleniyor'
        if not query_online:
            status = 'Panel TeamSpeak yönetim bağlantısını bekliyor'
        bots[i] = {'id':key, 'name':bot['name'], 'enabled':bot['enabled'],
                   'connected':bool(bot['enabled'] and fresh and state.get('connected')),
                   'status':status if bot['enabled'] else 'Kapalı', 'detail':detail if bot['enabled'] else '',
                   'address':state.get('address',''), 'last_problem':store.get('voice_problem:'+key,{}),
                   'retry_at':state.get('retry_at',0) if fresh else 0}
    monitor = getattr(engine,'voice_diagnostics',None)
    notice = monitor.unassigned if monitor else {}
    return {'host':profile['host'],'port':profile['port'],
            'password_status':('profile' if profile.get('password_hash') else 'empty' if 'password_hash' in profile else 'engine'),
            'native_notice':notice if time.time()-notice.get('at',0)<120 else {}, 'bots':bots}


def register(app, owner, engine, store, config):
    from flask import jsonify, request
    @app.get('/api/bot-connection')
    @owner
    def read_voice_connection():
        return jsonify(public_state(engine, store, config))

    @app.post('/api/bot-connection')
    @owner
    def write_voice_connection():
        changed = save(store, request.get_json())
        return jsonify(changed=changed)

    @app.post('/api/bot-connection/retry')
    @owner
    def retry_voice_connection():
        store.put('voice_retry',time.time_ns())
        return jsonify(ok=True)
