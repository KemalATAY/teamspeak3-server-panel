import json
import math
import threading
import time
from .audio import AudioClient, AudioError, music_input
from .radio import RadioDirectory
from .radio_playback import RadioPlayback

HELP = ('[b]Müzik komutları[/b]\n!play link veya şarkı adı — Çal\n!add link veya şarkı adı — Sıraya ekle\n'
        '!radyo — Seçili 12 radyo\nListeden 1–12 arasında numara yazıp seçebilirsiniz.\n'
        '!ses 1-10 · !pause · !stop · !next · !sira\n!gel · !git · !seslendir metin')


class MusicWorker:
    def __init__(self, engine):
        self.engine, self.store, self.config = engine, engine.store, engine.config
        self.radio = RadioDirectory(self.store)
        self.radio_playback=RadioPlayback(self.store,self.config)

    def start(self):
        threading.Thread(target=self.run, name='music-worker', daemon=True).start()

    @staticmethod
    def allowed(client, settings, bot_id=None):
        groups, uids = [], []
        if bot_id is not None:
            bot = next((b for b in settings['bots'] if b['id'] == bot_id), None)
            if bot is None:
                return False
            groups, uids = bot.get('control_groups', []), bot.get('control_uids', [])
            inherit = bot.get('inherit', True)
        else:
            inherit = True
        if inherit:
            groups = groups + settings['control_groups']
            uids = uids + settings['control_uids']
        return client['uid'] in uids or bool(set(client['groups']) & set(groups))

    def enqueue_chat(self, client, bot, message, settings):
        if not self.allowed(client, settings, bot):
            return self.store.job('music_action', dict(bot=bot, action='denied', caller=dict(uid=client['uid'], clid=client['clid'])))
        parts = message.strip().split(None, 1)
        command = parts[0].casefold() if parts else ''
        value = parts[1] if len(parts) > 1 else ''
        action = {'!play':'play', '!cal':'play', '!çal':'play', '!yt':'play', '!add':'add',
                  '!pause':'pause', '!stop':'stop', '!next':'next', '!ses':'level', '!volume':'level',
                  '!radyo':'radio_list', '!sira':'queue', '!sıra':'queue'}.get(command, 'help')
        if message.strip().isdigit():
            action, value = 'radio_pick', message.strip()
        if action in ('play', 'add'):
            try:
                value = music_input(value)
            except ValueError:
                action, value = 'help', ''
        return self.store.job('music_action', dict(bot=bot, action=action, value=value,
                                                  caller=dict(uid=client['uid'], clid=client['clid'])))

    @staticmethod
    def send(api, bot, clid, message):
        remaining = str(message)
        while remaining:
            part = remaining.encode('utf-8')[:900].decode('utf-8', errors='ignore')
            if len(part) < len(remaining) and part.rfind('\n') > len(part) // 2:
                part = part[:part.rfind('\n')]
            api.call('pm', 'user', clid, part, scope=bot)
            remaining = remaining[len(part):].lstrip()

    def execute(self, payload):
        settings = self.store.modules()['music']
        bot = payload['bot']
        if not settings['enabled'] or not any(b['id'] == bot and b['enabled'] for b in settings['config']['bots']):
            raise AudioError('Müzik botu artık etkin değil.')
        caller = payload.get('caller')
        if caller:
            current = next((c for c in self.engine.status()['clients'] if c['uid'] == caller['uid']
                            and c['clid'] == caller['clid']), None)
            if not current:
                raise AudioError('Komutu gönderen kullanıcı artık bağlı değil.')
            allowed = self.allowed(current, settings['config'], bot)
        else:
            allowed = True  # A signed, authenticated owner-panel action.
        api = AudioClient(self.config.get('music_secret', '/etc/ts3-panel/music.json'))
        action, value = payload['action'], payload.get('value')
        worker=getattr(self.engine,'speech_worker',None)
        if allowed and worker and action in ('play','stop','next','radio_pick','radio_station','clear'):
            worker.cancel(bot,reason='manual')
        reply = ''
        if not allowed:
            reply = 'Bu müzik botunu kontrol etme yetkiniz yok. Sunucu yöneticisi size grup veya Unique ID üzerinden izin verebilir.'
        elif action == 'help':
            reply = HELP
        elif action == 'radio_list':
            stations = self.radio.chat_stations()
            if caller:
                self.store.put('radio_menu:' + bot + ':' + caller['uid'], dict(ids=[s['id'] for s in stations], expires=time.time()+600))
            lines = [f"{i+1}. {s['name']}" + (' (şu an kapalı)' if not s['url'] else '') for i,s in enumerate(stations)]
            reply = '[b]Radyo seçimi[/b]\n' + '\n'.join(lines) + '\nAçmak için 1–12 arasında numara yazın.'
        elif action in ('radio_pick', 'radio_station'):
            stations = self.radio.stations() + self.radio.chat_stations()
            if action == 'radio_pick':
                if not caller:
                    raise AudioError('Radyo seçimi için listeyi açın.')
                menu = self.store.get('radio_menu:' + bot + ':' + caller['uid'], {})
                try:
                    index = int(value) - 1
                    if time.time() > menu.get('expires', 0) or index < 0:
                        raise ValueError()
                    station_id = menu['ids'][index]
                except (ValueError, KeyError, IndexError):
                    raise AudioError('Önce !radyo yazıp güncel listeden numara seçin.')
            else:
                station_id = value
            station = next((s for s in stations if s['id'] == station_id), None)
            if not station:
                raise AudioError('Radyo kaydı artık bulunamıyor. Listeyi yenileyin.')
            if not station['url']:
                raise AudioError('Bu radyo yayını şu anda kullanılamıyor.')
            api.action(bot, 'play', station['url'])
            self.radio_playback.remember(bot,station['url'],station['name'])
            reply = 'Radyo açıldı: ' + station['name']
        elif action == 'level':
            if not str(value).isdigit() or not 1 <= int(value) <= 10:
                raise AudioError('Kullanım: !ses 1 ile !ses 10 arasında bir değer.')
            volume = round(int(value) * settings['config']['maximum_volume'] / 10)
            api.action(bot, 'volume', volume)
            reply = f'Ses düzeyi: {value}/10'
        else:
            result = api.action(bot, action, value)
            if action in ('play','stop','next'):self.radio_playback.clear(bot)
            elif action=='pause':self.radio_playback.toggle_pause(bot)
            if action == 'queue':
                items = result.get('Items', []) if isinstance(result, dict) else []
                offset = result.get('DisplayOffset', 0) if isinstance(result, dict) else 0
                lines = [f"{offset+i+1}. {str(item.get('Title') or 'İsimsiz parça')[:100]}"
                         for i,item in enumerate(items[:10])]
                reply = 'Çalma sırası\n' + '\n'.join(lines) if lines else 'Çalma sırası boş.'
            else:
                reply = {'play':'Müzik açıldı.', 'add':'Parça sıraya eklendi.', 'pause':'Duraklatma ayarı değiştirildi.',
                         'stop':'Müzik durduruldu.', 'next':'Sonraki parçaya geçildi.', 'volume':'Ses düzeyi değiştirildi.',
                         'repeat':'Tekrar ayarı değiştirildi.', 'clear':'Çalma sırası temizlendi.'}.get(action,'Müzik işlemi tamamlandı.')
        if caller and reply:
            self.send(api, bot, caller['clid'], reply)
        return reply or 'Müzik işlemi tamamlandı.'

    def run(self):
        while not self.engine.stop.is_set():
            for job in self.store.pending(kinds=('music_action',)):
                payload = json.loads(job['payload'])
                try:
                    with self.engine.media_lock:
                        result = self.execute(payload)
                    self.store.finish(job['id'], result)
                    self.store.log('music', 'Müzik işlemi: ' + payload['action'], bot=payload['bot'])
                except (ValueError, OSError) as error:
                    result = str(error) if isinstance(error, ValueError) else 'Müzik bağlantısı tamamlanamadı.'
                    self.store.finish(job['id'], result, ok=False)
                    self.store.log('music_error', result, bot=payload['bot'])
                    caller = payload.get('caller')
                    if caller:
                        try:
                            self.send(AudioClient(self.config.get('music_secret', '/etc/ts3-panel/music.json')),
                                      payload['bot'], caller['clid'], result)
                        except (ValueError, OSError):
                            pass
            try:
                with self.engine.media_lock:
                    self.radio_playback.tick()
            except (ValueError,OSError) as error:
                self.store.log('radio_reconnect_error','Radyo bağlantısı kontrol edilemedi: '+str(error))
            self.engine.stop.wait(0.5)
