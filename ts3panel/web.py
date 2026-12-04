import functools
import hmac
import json
import re
import secrets
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit
from flask import Flask, abort, jsonify, render_template, request, session, redirect, url_for, send_file
from werkzeug.security import check_password_hash, generate_password_hash
from . import VERSION
from .registry import ValidationError
from .audio import AudioError


def create_app(config, store, registry, engine):
    root = Path(__file__).resolve().parent.parent
    app = Flask(__name__, template_folder=str(root / 'templates'), static_folder=str(root / 'static'))
    app.config.update(SECRET_KEY=config['session_secret'], MAX_CONTENT_LENGTH=200000,
                      SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Strict',
                      SESSION_COOKIE_SECURE=config.get('secure_cookie', False),
                      PERMANENT_SESSION_LIFETIME=28800)
    attempts, guard = {}, threading.Lock()
    active_password = {'hash': store.get('panel_password_hash', config['password_hash'])}
    from .resources import Resources
    resources = Resources(store.path.parent)

    def token():
        if 'csrf' not in session:
            session['csrf'] = secrets.token_urlsafe(32)
        return session['csrf']

    def authorized():
        return session.get('owner') == active_password['hash'][-32:]

    def owner(fn):
        @functools.wraps(fn)
        def wrapped(*args, **kwargs):
            if not authorized():
                abort(401)
            return fn(*args, **kwargs)
        return wrapped

    @app.before_request
    def csrf():
        if request.path == '/internal/voice-message':
            try:
                secret = json.loads(Path(config.get('music_secret', '/etc/ts3-panel/music.json')).read_text(encoding='utf-8'))['key']
            except (OSError, ValueError, KeyError):
                abort(403)
            if request.remote_addr not in ('127.0.0.1', '::1') or not hmac.compare_digest(request.headers.get('X-AKA-Key', ''), secret):
                abort(403)
            return
        if request.method in ('POST', 'PUT', 'DELETE', 'PATCH'):
            supplied = request.headers.get('X-CSRF-Token') or request.form.get('csrf', '')
            expected = session.get('csrf', '')
            if not expected or not hmac.compare_digest(str(supplied), expected):
                abort(403, 'Sayfayı yenileyip tekrar deneyin.')
            origin = request.headers.get('Origin')
            if origin and urlsplit(origin).netloc != request.host:
                abort(403)

    @app.after_request
    def headers(response):
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'same-origin'
        response.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        response.headers['Cache-Control'] = 'public, no-cache' if request.endpoint in ('banner_image','entry_image') else 'no-store'
        return response

    @app.errorhandler(ValidationError)
    @app.errorhandler(AudioError)
    def validation(error):
        return jsonify(error=str(error)), 400

    @app.errorhandler(400)
    @app.errorhandler(401)
    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(413)
    @app.errorhandler(429)
    def http_error(error):
        return jsonify(error=getattr(error, 'description', 'İşlem tamamlanamadı.')), error.code

    @app.get('/health')
    def health():
        states=store.modules()
        failures = sum(bool(store.get('module_error:' + name, {}).get('error'))
                       for name, value in states.items() if value['enabled'])
        expected={bot['id'] for bot in states['music']['config']['bots'] if bot['enabled']} if states['music']['enabled'] else set()
        music_status=store.get('music_status',{})
        cutoff=max(time.time()-35,getattr(engine,'voice_started_at',0))
        live={bot['id'] for bot in music_status.get('bots',[]) if bot.get('connected')} if music_status.get('at',time.time())>=cutoff else set()
        helper_needed=bool(states['helper']['enabled'] and states['helper']['config']['channel'])
        voices_expected=len(expected)+int(helper_needed)
        helper_recent=store.get('voice_state:aka_destek',{}).get('at',time.time())>=cutoff
        query_online=engine.status()['connected']
        voices_connected=(len(expected&live)+int(helper_needed and helper_recent and getattr(engine,'helper_connected',False))) if query_online else 0
        return jsonify(version=VERSION, ready=True, connected=query_online, module_errors=failures,
                       voice_ready=engine.demo or voices_connected==voices_expected,
                       voices_expected=voices_expected,voices_connected=voices_connected)

    @app.route('/login', methods=['GET', 'POST'])
    def login():
        error = ''
        if request.method == 'POST':
            ip, now = request.remote_addr or '?', time.monotonic()
            with guard:
                for old in list(attempts):
                    if now - attempts[old][-1] > 900:
                        del attempts[old]
                history = [stamp for stamp in attempts.get(ip, []) if now - stamp < 900]
                if len(history) >= 10:
                    abort(429, 'Çok fazla deneme. 15 dakika sonra tekrar deneyin.')
                attempts[ip] = history + [now]
            password = request.form.get('password', '')
            if len(password) <= 200 and check_password_hash(active_password['hash'], password):
                session.clear()
                session['owner'] = active_password['hash'][-32:]
                session['csrf'] = secrets.token_urlsafe(32)
                session.permanent = True
                with guard:
                    attempts.pop(ip, None)
                store.log('login', 'Yönetici panele giriş yaptı.')
                return redirect(url_for('index'))
            error = 'Şifre doğru değil.'
        return render_template('login.html', csrf=token(), error=error, demo=engine.demo)

    @app.get('/')
    def index():
        if not authorized():
            return redirect(url_for('login'))
        return render_template('index.html', csrf=token(), version=VERSION, demo=engine.demo)

    @app.post('/api/logout')
    @owner
    def logout():
        session.clear()
        return jsonify(ok=True)

    @app.post('/api/account/password')
    @owner
    def change_password():
        data = request.get_json()
        if not isinstance(data, dict):
            raise ValidationError('Mevcut ve yeni şifrenizi yazın.')
        old, new, confirmation = (data.get(key) for key in ('current', 'password', 'confirmation'))
        if not all(isinstance(value, str) and len(value)<=200 for value in (old,new,confirmation)):
            raise ValidationError('Şifre alanları geçersiz.')
        if not 12<=len(new)<=200 or new!=confirmation:
            raise ValidationError('Yeni şifre en az 12 karakter olmalı ve tekrar alanıyla aynı olmalı.')
        if engine.demo:
            raise ValidationError('Önizlemede panel şifresi değiştirilmez.')
        ip, now = 'password:'+(request.remote_addr or '?'), time.monotonic()
        with guard:
            history = [stamp for stamp in attempts.get(ip,[]) if now-stamp<900]
            if len(history)>=10:
                abort(429, 'Çok fazla deneme. 15 dakika sonra tekrar deneyin.')
            attempts[ip] = history+[now]
            if not check_password_hash(active_password['hash'], old):
                raise ValidationError('Mevcut şifre doğru değil.')
            if old==new:
                raise ValidationError('Yeni şifre mevcut şifreden farklı olmalı.')
            replacement = generate_password_hash(new)
            store.put('panel_password_hash', replacement)
            active_password['hash'] = replacement
            attempts.pop(ip,None)
        session.clear()
        session['owner'] = replacement[-32:]
        session['csrf'] = secrets.token_urlsafe(32)
        session.permanent = True
        store.log('password_changed', 'Panel şifresi değiştirildi; diğer oturumlar kapatıldı.')
        return jsonify(ok=True, csrf=session['csrf'])

    @app.get('/api/state')
    @owner
    def state():
        values = store.modules()
        snapshot = engine.status()
        with store.connect() as db:
            jobs = [dict(r) for r in db.execute('SELECT id,kind,status,result FROM jobs ORDER BY id DESC LIMIT 8')]
        modules = []
        for name, module in registry.items():
            view = module.public(values[name])
            if name == 'clock':
                view['config'] = dict(view['config'])
                for role, cid in config['clock']['channels'].items():
                    view['config'][role] = view['config'].get(role) or cid
            view['error'] = store.get('module_error:' + name, {}).get('error', '')
            modules.append(view)
        return jsonify(version=VERSION, demo=engine.demo, server_name=config['clock'].get('server_name', 'TeamSpeak'),
                       modules=modules, snapshot=snapshot, record=store.get('online_record', {'count': 0}),
                       queue=store.get('support_queue', []), rooms=store.get('rooms', {}),
                       logs=store.logs(), jobs=jobs,
                       music=store.get('music_status', {'ready': False, 'bots': []}),
                       general=store.get('general', {'ignore_uids': [], 'ignore_groups': []}),
                       permission_notices=store.get('permission_notices',[]),
                       resources=resources.snapshot(),
                       channel_templates=store.get('channel_templates',{}),
                       extended_authorized=bool(config.get('feature_permissions_revision')),
                       clan_guard_authorized=config.get('feature_permissions_revision',0)>=2,
                       movement_blocks=list(store.get('movement_blocks',{}).values()))

    def validate_targets(name, enabled, settings):
        if enabled and name in ('speech','voice_welcome'):
            from .bot_calls import bots
            if settings['bot'] not in bots(store.modules()):raise ValidationError('Önce seçili botu etkinleştirin.')
            if name=='voice_welcome' and not store.modules()['speech']['enabled']:
                raise ValidationError('Önce Türkçe seslendirme modülünü açın.')
        if enabled and name=='clan_guard' and config.get('feature_permissions_revision',0)<2:
            raise ValidationError('Tek klan tagı için özellik yetkilendirmesini yeni sürümde bir kez çalıştırın.')
        required = dict(afk=['channel', 'fallback'], rooms=['lobby'], support=['waiting', 'destination'], helper=['channel'])
        if enabled and any(not settings[k] for k in required.get(name, [])):
            raise ValidationError('Etkinleştirmeden önce gerekli odaları seçin.')
        if name == 'afk' and settings['channel'] and settings['channel'] == settings['fallback']:
            raise ValidationError('AFK ve dönüş odası farklı olmalı.')
        if name == 'support' and settings['waiting'] and settings['waiting'] == settings['destination']:
            raise ValidationError('Bekleme ve görüşme odası farklı olmalı.')
        snapshot = engine.status()
        if snapshot['connected']:
            channels = {int(c['cid']) for c in snapshot['channels']}
            forbidden = set(store.get('clock_active', {}).get('channels', config['clock']['channels']).values()) if name != 'clock' else set()
            ids = [settings[f['key']] for f in registry[name].fields if f['type'] == 'channel' and settings[f['key']]]
            ids += [r['channel'] for r in settings.get('routes', [])]
            ids += [b['channel'] for b in settings.get('bots', [])]
            if any(cid not in channels or cid in forbidden for cid in ids):
                raise ValidationError('Seçilen oda artık yok veya saat için ayrılmış. Listeyi yenileyin.')

    @app.put('/api/modules/<name>')
    @owner
    def save_module(name):
        if name not in registry:
            abort(404)
        data = request.get_json()
        if not isinstance(data, dict) or not isinstance(data.get('enabled'), bool):
            raise ValidationError('Açık veya kapalı durumu gerekli.')
        incoming = data.get('config')
        if isinstance(incoming, dict):
            previous = store.modules()[name]['config']
            for field in registry[name].fields:
                label_key = field.get('names_key')
                if label_key and label_key not in incoming:
                    incoming[label_key] = previous.get(label_key, {})
        settings = registry[name].validate(incoming)
        if name in ('speech', 'voice_welcome'):
            from .voice_people import fill_names
            fill_names(store, engine.status(), registry[name].fields, settings)
        validate_targets(name, data['enabled'], settings)
        store.save_module(name, data['enabled'], settings)
        store.log('settings', registry[name].name + ' ayarları kaydedildi.', enabled=data['enabled'])
        return jsonify(ok=True)

    @app.put('/api/general')
    @owner
    def general():
        data = request.get_json()
        # Reuse typed list validation; no server credentials can be changed from this endpoint.
        module = registry['afk']
        values = module.validate(data)
        result = dict(ignore_uids=values['ignore_uids'], ignore_groups=values['ignore_groups'])
        store.put('general', result)
        store.log('settings', 'Genel istisnalar güncellendi.')
        return jsonify(ok=True)

    @app.get('/api/backup')
    @owner
    def backup():
        response = jsonify(format='ts3panel-settings', schema=1, version=VERSION,
                           modules=store.modules(), general=store.get('general', {'ignore_uids': [], 'ignore_groups': []}))
        response.headers['Content-Disposition'] = 'attachment; filename=ts3-panel-ayarlar.json'
        return response

    @app.post('/api/restore')
    @owner
    def restore():
        data = request.get_json()
        if not isinstance(data, dict) or data.get('format') != 'ts3panel-settings' or data.get('schema') != 1:
            raise ValidationError('Geçerli bir panel ayar yedeği seçin.')
        modules = data.get('modules')
        if not isinstance(modules, dict) or len(modules) > 100 or any(not re.fullmatch(r'[a-z][a-z0-9_]{1,40}', k) for k in modules):
            raise ValidationError('Modül listesi geçersiz.')
        validated = {}
        for name, value in modules.items():
            if not isinstance(value, dict) or not isinstance(value.get('enabled'), bool):
                raise ValidationError('Modül yedeği geçersiz.')
            if name not in registry:
                if not isinstance(value.get('config'), dict):
                    raise ValidationError('Eksik modülün ayar yedeği geçersiz.')
                # Keep removed plugins' settings available for a later reinstall, without executing them.
                validated[name] = dict(enabled=False, config=value['config'])
                continue
            settings = registry[name].validate(value.get('config'))
            validate_targets(name, value['enabled'], settings)
            validated[name] = dict(enabled=value['enabled'], config=settings)
        general = registry['afk'].validate(data.get('general', {}))
        # Keep a local settings snapshot before applying the restore in one transaction.
        store.put('before_restore', dict(modules=store.modules(), general=store.get('general', {})))
        store.restore_modules(validated, {k: general[k] for k in ('ignore_uids', 'ignore_groups')})
        store.log('restore', 'Ayar yedeği geri yüklendi.')
        return jsonify(ok=True)

    @app.get('/api/clans/preview')
    @owner
    def preview():
        states = store.modules()
        if not states['clans']['enabled']:
            raise ValidationError('Önce klan modülünü etkinleştirin.')
        snapshot = engine.status()
        if not snapshot['connected']:
            raise ValidationError('TeamSpeak bağlı değil.')
        result = []
        general = store.get('general', {'ignore_uids': [], 'ignore_groups': []})
        for client in snapshot['clients']:
            if client['muted'] or client['uid'] in general['ignore_uids'] or set(client['groups']) & set(general['ignore_groups']):
                continue
            route = registry['clans'].destination(client, states['clans']['config'])
            if route and client['cid'] != route['channel']:
                result.append(dict(uid=client['uid'], name=client['name'], clan=route['name'], cid=route['channel']))
        ticket = secrets.token_urlsafe(24)
        store.put('bulk_preview', dict(ticket=ticket, uids=[r['uid'] for r in result], expires=time.time() + 120))
        session['bulk_preview'] = ticket
        return jsonify(clients=result)

    @app.post('/api/clans/move')
    @owner
    def bulk():
        if engine.demo:
            raise ValidationError('Önizleme sunucuya bağlı değil. Gerçek bir taşıma yapılmaz.')
        ticket = session.pop('bulk_preview', '')
        preview = store.get('bulk_preview', {})
        if not ticket or not hmac.compare_digest(ticket, preview.get('ticket', '')) or time.time() > preview.get('expires', 0):
            raise ValidationError('Önizlemeyi yenileyin. Onay süresi iki dakika.')
        if not preview['uids']:
            raise ValidationError('Taşınacak kişi yok.')
        store.put('bulk_preview', {})
        job_id = store.job('clan_bulk', {'uids': preview['uids']})
        store.log('owner_action', 'Önizlemedeki klan taşıması onaylandı.', count=len(preview['uids']))
        return jsonify(ok=True, job_id=job_id)

    @app.post('/api/support/next')
    @owner
    def next_person():
        if engine.demo:
            raise ValidationError('Önizleme sunucuya bağlı değil. Gerçek bir taşıma yapılmaz.')
        if not engine.status()['connected']:
            raise ValidationError('TeamSpeak bağlı değil.')
        return jsonify(ok=True, job_id=store.job('support_next', {}))

    def poke_targets(data):
        if not isinstance(data, dict) or data.get('mode') not in ('all', 'groups', 'users'):
            raise ValidationError('Herkes, grup veya kişi hedeflerinden birini seçin.')
        message = data.get('message', '').strip()
        if not message or len(message.encode('utf-16-le')) // 2 > 100:
            raise ValidationError('Dürtme mesajı 1–100 karakter olmalı.')
        groups, users = data.get('groups', []), data.get('users', [])
        if not isinstance(groups, list) or not isinstance(users, list) or len(groups) > 500 or len(users) > 1000:
            raise ValidationError('Alıcı listesi geçersiz.')
        try:
            groups = set(int(g) for g in groups)
            users = set(str(u) for u in users)
        except (TypeError, ValueError):
            raise ValidationError('Alıcı listesi geçersiz.')
        snapshot = engine.status()
        if not snapshot['connected']:
            raise ValidationError('TeamSpeak bağlı değil.')
        recipients = [c for c in snapshot['clients'] if not c.get('is_bot') and
                      (data['mode'] == 'all' or (data['mode'] == 'groups' and set(c['groups']) & groups)
                       or (data['mode'] == 'users' and c['uid'] in users))]
        return message, recipients

    @app.post('/api/poke/preview')
    @owner
    def poke_preview():
        message, recipients = poke_targets(request.get_json())
        ticket = secrets.token_urlsafe(24)
        store.put('poke_preview', dict(ticket=ticket, message=message,
                                     recipients=[dict(uid=c['uid'], clid=c['clid']) for c in recipients], expires=time.time() + 120))
        session['poke_preview'] = ticket
        return jsonify(message=message, recipients=[dict(uid=c['uid'], name=c['name']) for c in recipients])

    @app.post('/api/poke/send')
    @owner
    def poke_send():
        if engine.demo:
            raise ValidationError('Önizleme sunucuya bağlı değil. Gerçek bir dürtme gönderilmez.')
        preview = store.get('poke_preview', {})
        ticket = session.pop('poke_preview', '')
        if not ticket or not hmac.compare_digest(ticket, preview.get('ticket', '')) or time.time() > preview.get('expires', 0):
            raise ValidationError('Önce alıcı listesini önizleyin.')
        if not preview['recipients']:
            raise ValidationError('Çevrimiçi alıcı bulunamadı.')
        if time.time() - store.get('poke_last_sent', 0) < 15:
            raise ValidationError('Yeni bir toplu dürtme için 15 saniye bekleyin.')
        store.put('poke_last_sent', time.time())
        store.put('poke_preview', {})
        return jsonify(ok=True, job_id=store.job('poke', {'recipients': preview['recipients'], 'message': preview['message']}))

    @app.post('/api/bots/move')
    @owner
    def bot_move():
        from .bot_calls import bots
        data=request.get_json()
        if engine.demo:raise ValidationError('Önizleme gerçek bot taşımaz.')
        if not isinstance(data,dict) or data.get('bot') not in bots(store.modules()):raise ValidationError('Etkin bir bot seçin.')
        if not store.modules()['bot_calls']['enabled']:raise ValidationError('Bot çağırma özelliği kapalı.')
        home=data.get('home') is True
        cid=data.get('cid')
        if not home and (not isinstance(cid,int) or isinstance(cid,bool) or cid not in {int(c['cid']) for c in engine.status()['channels']}):
            raise ValidationError('Hedef oda seçin.')
        return jsonify(job_id=store.job('bot_move',dict(bot=data['bot'],cid=cid,home=home)))

    @app.post('/api/music/action')
    @owner
    def music_action():
        from .audio import music_input
        data = request.get_json()
        state = store.modules().get('music', {})
        if engine.demo:
            raise ValidationError('Önizleme ses altyapısına bağlı değil. Gerçek bir çalma işlemi yapılmaz.')
        if not isinstance(data, dict) or not state.get('enabled'):
            raise ValidationError('Önce müzik modülünü yapılandırıp açın.')
        bot = next((b for b in state['config']['bots'] if b['id'] == data.get('bot') and b['enabled']), None)
        if not bot:
            raise ValidationError('Etkin müzik botu seçin.')
        action, value = data.get('action'), data.get('value')
        if action in ('play', 'add'):
            value = music_input(value)
        elif action == 'radio_station':
            if not isinstance(value, str) or len(value) > 80:
                raise ValidationError('Radyo kaydı geçersiz.')
        elif action == 'volume':
            try:
                value = int(value)
            except (ValueError, TypeError):
                raise ValidationError('Ses düzeyi geçersiz.')
            if not 0 <= value <= state['config']['maximum_volume']:
                raise ValidationError('Ses düzeyi izin verilen sınırı aşıyor.')
        elif action == 'repeat':
            if value not in ('off', 'one', 'all'):
                raise ValidationError('Tekrar ayarı geçersiz.')
        elif action not in ('pause', 'stop', 'next', 'clear', 'queue'):
            raise ValidationError('Müzik işlemi geçersiz.')
        return jsonify(ok=True, job_id=store.job('music_action', dict(bot=bot['id'], action=action, value=value)))

    @app.get('/music-source.zip')
    def music_source():
        # Source availability for the OSL-3.0 audio engine; contains no runtime data or identities.
        archive = Path('/opt/ts3-panel/audio/source.zip')
        if not archive.is_file():
            abort(404)
        return send_file(archive, as_attachment=True, download_name='AKA-TS3AudioBot-source.zip')

    @app.post('/internal/voice-message')
    def voice_message():
        data = request.get_json()
        if (not isinstance(data, dict) or not isinstance(data.get('uid'), str) or len(data['uid']) > 100
                or not isinstance(data.get('message'), str) or len(data['message']) > 500):
            abort(400)
        try:
            clid = str(int(data['clid']))
        except (KeyError, ValueError, TypeError):
            abort(400)
        # Keep commands, including room passwords, only in memory. Never put them in jobs/audit.
        with engine.lock:
            engine.voice_events.append(dict(invokeruid=data['uid'], invokerid=clid, msg=data['message'], targetmode='1',
                                           bot=str(data.get('bot', 'aka_destek'))[:50]))
        return jsonify(queued=True)

    @app.get('/api/radio/stations')
    @owner
    def radio_stations():
        from .radio import RadioDirectory
        directory = RadioDirectory(store)
        stations = directory.stations(refresh=request.args.get('refresh') == '1')
        featured = directory.chat_stations()
        return jsonify(stations=[{k:s[k] for k in ('id','name','codec','bitrate')} for s in stations],
                         featured=[dict({k:s[k] for k in ('id','name','codec','bitrate')}, available=bool(s['url'])) for s in featured],
                       source='radio-browser.info')

    from .updates import register_updates
    from .voice_connection import register as register_voice_connection
    register_voice_connection(app, owner, engine, store, config)
    register_updates(app,owner,engine,store)
    from .speech_web import register as register_speech
    register_speech(app,owner,engine,store)
    from .uploads import register as register_uploads
    from .banner import register as register_banner
    register_uploads(app,owner,engine,store)
    register_banner(app,owner,engine,store)
    from .backup_web import register as register_backup_web
    from .channel_web import register as register_channel_web
    register_backup_web(app,owner,engine,store)
    register_channel_web(app,owner,engine,store)
    from .usage import register as register_usage
    register_usage(app,owner,store,config,engine.demo)
    return app
