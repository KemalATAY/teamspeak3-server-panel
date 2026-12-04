import json
import threading
import time
import re
import unicodedata
import urllib.parse
import urllib.request
from .audio import AudioError, media_url

_lock = threading.Lock()
FEATURED = [
    ('Banko', ('radyo banko','radyo banko fm')),
    ('Avrasya Türk', ('avrasya turk radyo','radyo avrasya turk')),
    ('PowerTürk', ('powerturk','power turk fm')),
    ('JoyTürk', ('joy turk fm','joyturk fm','joy turk turkey')),
    ('Virgin Radio', ('virgin radio turkiye','virgin')),
    ('Fenomen', ('radyo fenomen','fenomen 256')),
    ('Number1 FM', ('number1 fm','number 1 fm')),
    ('Kral FM', ('kral fm',)), ('Süper FM', ('super fm','super fm 99.9')),
    ('Metro FM', ('metro fm','metro fm turkey')), ('Best FM', ('best fm',)), ('Radyo 7', ('radyo 7',))]


def normalize_name(value):
    value = value.casefold().replace('ı','i')
    value = ''.join(c for c in unicodedata.normalize('NFKD', value) if not unicodedata.combining(c))
    return re.sub(r'[^a-z0-9]', '', value)


class RadioDirectory:
    def __init__(self, store):
        self.store = store

    def stations(self, refresh=False):
        with _lock:
            cached = self.store.get('radio_cache', {})
            if not refresh and cached.get('stations') and time.time() - cached.get('at', 0) < 21600:
                return cached['stations']
            try:
                stations, seen = [], set()
                for offset in range(0, 100000, 1000):
                    params = urllib.parse.urlencode(dict(countrycode='TR', hidebroken='true', order='clickcount',
                                                        reverse='true', limit=1000, offset=offset))
                    url = 'https://de1.api.radio-browser.info/json/stations/search?' + params
                    request = urllib.request.Request(url, headers={'User-Agent':'AKA-Panel/1.0.0', 'Accept':'application/json'})
                    with urllib.request.urlopen(request, timeout=12) as response:
                        raw = response.read(5000001)
                    if len(raw) > 5000000:
                        raise AudioError('Radyo dizini yanıt sınırını aştı.')
                    rows = json.loads(raw)
                    if not isinstance(rows, list):
                        raise AudioError('Radyo dizini geçersiz yanıt verdi.')
                    for row in rows:
                        uid = row.get('stationuuid')
                        url = row.get('url_resolved') or row.get('url')
                        if not uid or uid in seen or row.get('countrycode') != 'TR' or not row.get('lastcheckok'):
                            continue
                        try:
                            url = media_url(url)
                        except ValueError:
                            continue
                        seen.add(uid)
                        stations.append(dict(id=uid, name=str(row.get('name', 'Radyo')).strip()[:140], url=url,
                                             codec=str(row.get('codec', ''))[:20], bitrate=int(row.get('bitrate') or 0)))
                    if len(rows) < 1000:
                        break
                self.store.put('radio_cache', dict(at=time.time(), stations=stations))
                return stations
            except (OSError, ValueError, TypeError):
                if cached.get('stations'):
                    return cached['stations']
                raise AudioError('Radyo dizinine şu anda ulaşılamıyor. Biraz sonra tekrar deneyin.') from None

    def chat_stations(self):
        stations = self.stations()
        result = []
        for label, aliases in FEATURED:
            found = None
            for alias in aliases:
                found = next((s for s in stations if normalize_name(s['name']) == normalize_name(alias)), None)
                if found:
                    break
            if not found and label == 'Number1 FM':
                # Source: Number1's own live-player page, verified 2026-12-01.
                found = dict(id='aka-number1-fm', name=label, codec='HLS', bitrate=0,
                             url='https://number1.radyotvonline.net/hls/play/number1_fm.m3u8')
            if not found:
                found = dict(id='unavailable:'+normalize_name(label), name=label, url='', codec='', bitrate=0)
            result.append(dict(found, name=label))
        return result
