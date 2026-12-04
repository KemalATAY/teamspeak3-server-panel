"""Owner controls and the public, session-free TeamSpeak artwork."""
import base64
import time
from urllib.parse import urlsplit

from flask import Response, abort, jsonify, redirect, request, send_file
from . import entry_banners as entries
from .registry import ValidationError
from .uploads import completed


def register(app, owner, engine, store):
    @app.get('/api/banner/entries')
    @owner
    def list_entries():
        live = entries.active(store)
        with store.connect() as db:
            row = db.execute("SELECT result FROM jobs WHERE kind='entry_announcement' AND result IS NOT NULL ORDER BY id DESC LIMIT 1").fetchone()
        return jsonify(entries=list(entries.rules(store).values()),
                       active=live.get('name') or live.get('uid') if live.get('until', 0) > time.time() else '',
                       last_audio=row[0] if row else '')

    @app.route('/api/banner/entries', methods=['POST', 'PUT', 'DELETE'])
    @owner
    def change_entry():
        if engine.demo:
            raise ValidationError('Önizlemede giriş bannerları değişmez.')
        data = request.get_json()
        if not isinstance(data, dict):
            raise ValidationError('Bir giriş bannerı seç.')
        if request.method == 'DELETE':
            entries.remove_rule(store, entries.checked_uid(data.get('uid')), data.get('revision'))
            return jsonify(ok=True)
        old_uid = entries.checked_uid(data.get('old_uid')) if request.method == 'PUT' else None
        source = completed(data['ticket'], 'banner')[0] if data.get('ticket') else None
        origin = urlsplit(store.get('host_banner', {}).get('url', ''))
        base = f'{origin.scheme}://{origin.netloc}' if origin.scheme in ('http', 'https') and origin.netloc else request.host_url
        try:
            saved = entries.save_rule(store, data, source, base, old_uid)
            return jsonify(entry=saved)
        finally:
            if source:
                source.unlink(missing_ok=True)

    @app.get('/assets/entry-banner/<token>/<name>', endpoint='entry_image')
    def image(token, name):
        import re
        if not re.fullmatch('[0-9a-f]{20}', token) or not entries.IMAGE.fullmatch(name):
            abort(404)
        live = entries.active(store)
        if not (live.get('token') == token and live.get('file') == name and time.time() < live['until']):
            main = store.get('host_banner', {})
            name = main.get('name', '')
            if not entries.IMAGE.fullmatch(name):
                url = live.get('base', {}).get('url', '')
                if urlsplit(url).scheme in ('http', 'https') and '/assets/entry-banner/' not in url:
                    return redirect(url, code=302)
                blank = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII='
                return Response(base64.b64decode(blank), mimetype='image/png')
        path = store.path.parent / 'banners' / name
        if path.is_symlink() or not path.is_file():
            abort(404)
        return send_file(path, mimetype='image/gif' if name.endswith('.gif') else 'image/png', conditional=True)
