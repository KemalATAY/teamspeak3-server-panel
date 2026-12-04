"""Names for the owner’s speech forms. TeamSpeak UIDs remain the identifiers."""
import time
import unicodedata

from .query import QueryError


def remember(store, people):
    rows = [(uid, name) for uid, name in people if isinstance(uid, str) and
            isinstance(name, str) and 0 < len(uid) <= 100 and 0 < len(name) <= 100 and uid != 'ServerQuery']
    if rows:
        with store.connect() as db:
            db.executemany('INSERT INTO voice_people(uid,name) VALUES(?,?) ON CONFLICT(uid) '
                           'DO UPDATE SET name=excluded.name WHERE name<>excluded.name', rows)


def observe(engine, query, clients):
    remember(engine.store, ((c['uid'], c['name']) for c in clients.values()
                            if not c.get('is_bot') and engine.previous.get(c['uid'], {}).get('name') != c['name']))
    now = time.monotonic()
    if now < getattr(engine, 'people_refresh', 0):
        return
    offset = getattr(engine, 'people_offset', 0)
    try:
        page = query.execute('clientdblist', start=offset, duration=100)
    except QueryError:
        engine.people_refresh = now + 3600
        return
    remember(engine.store, ((r.get('client_unique_identifier'), r.get('client_nickname')) for r in page))
    engine.people_offset = offset + len(page) if len(page) == 100 else 0
    engine.people_refresh = now + (3 if engine.people_offset else 3600)


def folded(value):
    return unicodedata.normalize('NFC', value).casefold().replace('i\u0307', 'i')


def fill_names(store, snapshot, fields, settings):
    uid_sets = {}
    for field in fields:
        key = field.get('names_key')
        if key:
            value = settings[field['key']]
            uid_sets[key] = set(value if isinstance(value, list) else [value]) - settings[key].keys()
    wanted = set().union(*uid_sets.values())
    if not wanted:
        return
    with store.connect() as db:
        marks = ','.join('?' for _ in wanted)
        names = dict(db.execute('SELECT uid,name FROM voice_people WHERE uid IN (' + marks + ')', tuple(wanted)))
    if snapshot['connected']:
        names.update((c['uid'], c['name']) for c in snapshot['clients'] if c['uid'] in wanted and not c.get('is_bot'))
    for key, uids in uid_sets.items():
        settings[key].update((uid, names[uid]) for uid in uids if uid in names)


def lookup(store, snapshot, uid, term):
    online = {c['uid']: c['name'] for c in snapshot['clients'] if snapshot['connected'] and not c.get('is_bot')}
    if uid:
        name = online.get(uid)
        if not name:
            with store.connect() as db:
                row = db.execute('SELECT name FROM voice_people WHERE uid=?', (uid,)).fetchone()
                name = row['name'] if row else ''
        return [dict(uid=uid, name=name, online=uid in online)] if name else []
    needle = folded(term)
    people = {u:n for u,n in online.items() if needle in folded(n)}
    with store.connect() as db:
        db.create_function('fold_name', 1, folded)
        rows = db.execute('SELECT uid,name FROM voice_people WHERE instr(fold_name(name),?)>0 '
                          'ORDER BY fold_name(name)=? DESC,fold_name(name),uid LIMIT 40', (needle, needle))
        for row in rows:
            if row['uid'] not in online:
                people[row['uid']] = row['name']
    ordered = sorted(people, key=lambda u: (folded(people[u]) != needle, u not in online, folded(people[u]), u))
    return [dict(uid=u, name=people[u], online=u in online) for u in ordered[:20]]
