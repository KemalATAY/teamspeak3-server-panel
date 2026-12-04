"""Remove the managed main banner, retaining an ongoing welcome until it expires."""
import json
from .entry_banners import LOCK, RUN, clean_files, show
from .registry import ValidationError


def remove(ctx, expected):
    with LOCK:
        old = ctx.store.get('host_banner', {})
        if not expected or old.get('name') != expected:
            raise ValidationError('Ana banner değişmiş. Sayfayı yenile.')
        run = ctx.store.get(RUN, {})
        blank = dict(url='', mode=2, interval=300)
        if run.get('active'):
            run['active']['base'] = blank
        else:
            show(ctx.query, **blank)
        with ctx.store.connect() as db:
            for key, value in [('host_banner', {}), ('entry_banner_idle', {}), (RUN, run)]:
                db.execute('INSERT OR REPLACE INTO state VALUES(?,?)', (key,json.dumps(value)))
        clean_files(ctx.store, {'file':old['name']})
        return 'Ana banner kaldırıldı.'
