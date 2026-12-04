"""Bounded sequential Turkish speech; temporary media never accumulates."""
import asyncio
import json
import re
import secrets
import threading
import time
from .audio import AudioClient, AudioError
from .music_worker import MusicWorker


def split_text(text,limit=1000):
    text=re.sub(r'\[[^\]]+\]','',str(text)).strip()
    while text:
        end=min(limit,len(text))
        if end<len(text):
            boundary=max(text.rfind('. ',0,end),text.rfind('! ',0,end),text.rfind('? ',0,end),text.rfind(' ',0,end))
            if boundary>limit//2:end=boundary+1
        yield text[:end].strip();text=text[end:].strip()


async def synthesize(text,path,settings):
    import edge_tts
    total=0
    async def write():
        nonlocal total
        with open(path,'xb') as output:
            async for chunk in edge_tts.Communicate(text,settings['voice'],rate=f"{settings['rate']:+d}%").stream():
                if chunk['type']!='audio':continue
                total+=len(chunk['data'])
                if total>8*1024**2:raise AudioError('Üretilen ses dosyası sınırı aştı.')
                output.write(chunk['data'])
    await asyncio.wait_for(write(),timeout=60)
    if not total:raise AudioError('Türkçe ses üretilemedi. İnternet bağlantısını kontrol edin.')


class SpeechWorker:
    def __init__(self,engine):
        self.engine,self.store=engine,engine.store
        self.folder=self.store.path.parent/'speech';self.folder.mkdir(exist_ok=True,mode=0o700)
        self.lock=threading.RLock();self.versions={};self.reasons={}
        for path in self.folder.glob('*.mp3'):
            if re.fullmatch(r'[0-9a-f]{48}\.mp3',path.name) and not path.is_symlink():path.unlink(missing_ok=True)
        with self.store.connect() as db:
            db.execute("UPDATE jobs SET status='failed',result='Yeniden başlatma nedeniyle seslendirme kesildi.' WHERE kind IN ('speech_action','entry_announcement') AND status='running'")

    def start(self):threading.Thread(target=self.run,daemon=True,name='speech-worker').start()

    def _settings(self,bot):
        from .bot_calls import bots
        states=self.store.modules();state=states['speech']
        if not state['enabled']:raise AudioError('Önce Türkçe seslendirme modülünü açın.')
        if not isinstance(bot,str) or bot not in bots(states):raise AudioError('Etkin bir seslendirme botu seçin.')
        return self.engine.registry['speech'].validate(state['config'])

    def enqueue(self,bot,text,caller=None,target=None,greeting=False):
        settings=self._settings(bot)
        if not isinstance(text,str) or not text.strip() or len(text)>settings['max_chars']:
            raise AudioError(f"Okunacak metin 1–{settings['max_chars']} karakter olmalı.")
        with self.lock:
            with self.store.connect() as db:
                count=db.execute("SELECT COUNT(*) FROM jobs WHERE kind='speech_action' AND status IN ('pending','running')").fetchone()[0]
            if count>=20:raise AudioError('Seslendirme sırası dolu. Bir süre sonra tekrar deneyin.')
            return self.store.job('speech_action',dict(bot=bot,text=text.strip(),caller=caller,target=target or caller,greeting=greeting))

    def _panel_target(self,settings):
        snapshot=self.engine.status()
        person=next((c for c in snapshot['clients'] if c['uid']==settings['panel_uid'] and not c.get('is_bot')),None)
        if not snapshot['connected'] or not person:
            raise AudioError('Panelde kayıtlı TeamSpeak UID’si çevrimiçi görünmüyor. TeamSpeak bağlantını ve seslendirme ayarındaki UID’yi kontrol et.')
        return dict(uid=person['uid'],clid=person['clid'])

    def enqueue_panel(self,bot,text):
        return self.enqueue(bot,text,target=self._panel_target(self._settings(bot)))

    def cancel(self,bot,reason='stop'):
        with self.lock:
            self.versions[bot]=self.versions.get(bot,0)+1;self.reasons[bot]=reason

    def _cancelled(self,bot,version):
        return self.versions.get(bot,0)!=version or self.engine.stop.is_set() or not self.store.modules()['speech']['enabled']

    def _position(self,bot):
        uid=self.store.get('voice_identity:'+bot,{}).get('uid')
        snapshot=self.engine.status()
        return next((c for c in snapshot['clients'] if c['uid']==uid),None) if snapshot['connected'] else None

    @staticmethod
    def _native_room(api,bot,uid):
        info=api.call('bot','info','client',scope=bot)
        if not isinstance(info,dict) or not uid or info.get('Uid')!=uid:
            raise AudioError('Seslendirme botunun TeamSpeak kimliği doğrulanamadı.')
        return int(info['Channel'])

    def _meet_target(self,api,bot,target,token,expires,version):
        end=time.monotonic()+15
        destination=None
        bot_uid=self.store.get('voice_identity:'+bot,{}).get('uid')
        while time.monotonic()<end and not self.engine.stop.is_set():
            if self._cancelled(bot,version):return None
            snapshot=self.engine.status()
            if not snapshot['connected']:
                raise AudioError('TeamSpeak bağlantısı kesildi. Seslendirme odası doğrulanamadı.')
            person=next((c for c in snapshot['clients'] if c['uid']==target['uid'] and c['clid']==target['clid']),None)
            if not person:
                raise AudioError('Seslendirmeyi bekleyen kullanıcı TeamSpeak oturumundan ayrıldı.')
            if destination!=person['cid']:
                destination=person['cid']
                self._override(bot,destination,token,expires)
            if (any(c['uid']==bot_uid and c['cid']==destination for c in snapshot['clients']) and
                    self._native_room(api,bot,bot_uid)==destination):
                return destination
            self.engine.stop.wait(.15)
        detail=self.store.get('voice_state:'+bot,{}).get('detail','')
        raise AudioError('Seslendirme botu kullanıcının odasına ulaşamadı. '+detail)

    def _override(self,bot,cid,token,expires):
        with self.engine.lock:self.engine.voice_overrides[bot]=dict(cid=cid,token=token,expires=expires)
        self.engine.__dict__.get('voice_cache',{}).get(bot,{}).pop('next_check',None)

    def _wait_room(self,api,bot,cid,timeout=15):
        end=time.monotonic()+timeout
        while time.monotonic()<end and not self.engine.stop.is_set():
            own=self._position(bot)
            if own and own['cid']==cid and self._native_room(api,bot,own['uid'])==cid:return
            self.engine.stop.wait(.2)
        raise AudioError('Seslendirme botu hedef odaya ulaşamadı.')

    def _save(self,bot,entry):
        with self.lock:
            returns=self.store.get('speech_returns',{})
            if entry is None:returns.pop(bot,None)
            else:returns[bot]=entry
            self.store.put('speech_returns',returns)

    def _resume(self,api,bot,entry):
        if not entry.get('restored'):
            if entry.get('interrupted') and entry.get('entry_announcement'):
                from .entry_announcement import restore_playback
                restore_playback(api, bot, entry)
            elif entry.get('interrupted'):
                if entry.get('had_song'):
                    api.call('list','play',entry['playlist'],entry.get('index',0),scope=bot)
                    if entry.get('paused'):api.call('pause',scope=bot)
                else:api.call('stop',scope=bot)
            if entry.get('repeat') in ('off','one','all'):api.call('repeat',entry['repeat'],scope=bot)
            if isinstance(entry.get('volume'),(int,float)):api.call('volume',entry['volume'],scope=bot)
            entry['restored']=True;self._save(bot,entry)
        if entry.get('playlist'):
            api.call('list','delete',entry['playlist'],scope=bot)
            entry.pop('playlist',None);self._save(bot,entry)

    def execute(self,payload):
        bot=payload['bot'];settings=self._settings(bot);states=self.store.modules()
        if not isinstance(payload.get('text'),str) or not 0<len(payload['text'])<=settings['max_chars']:raise AudioError('Metin uzunluğu geçersiz.')
        if bot in self.store.get('speech_returns',{}):raise AudioError('Bot önceki seslendirmeden geri dönüyor. Biraz sonra deneyin.')
        caller=payload.get('caller')
        if caller:
            client=next((c for c in self.engine.status()['clients'] if c['uid']==caller['uid'] and c['clid']==caller['clid']),None)
            allowed=client and (client['uid'] in settings['control_uids'] or set(client['groups'])&set(settings['control_groups']) or
                (settings['inherit_music'] and MusicWorker.allowed(client,states['music']['config'],None if bot=='aka_destek' else bot)))
            if not allowed:raise AudioError('Bu botta seslendirme yapma yetkiniz yok.')
        target=payload.get('target') or caller or self._panel_target(settings)
        own=self._position(bot)
        if not own:raise AudioError('Bot henüz sunucuya bağlı değil.')
        token=secrets.token_hex(12);version=self.versions.get(bot,0)
        api=AudioClient(self.engine.config.get('music_secret','/etc/ts3-panel/music.json'))
        entry=dict(origin=own['cid'],bot=bot,interrupted=False);paths=[];moved=False
        started=time.monotonic()
        busy=self.store.get('speech_busy',{});busy[bot]=time.time()+settings['max_seconds']+120;self.store.put('speech_busy',busy)
        try:
            for text in split_text(payload['text']):
                if self._cancelled(bot,version):break
                path=self.folder/(secrets.token_hex(24)+'.mp3');paths.append(path)
                try:asyncio.run(synthesize(text,path,settings))
                except Exception as error:
                    raise AudioError('Türkçe ses üretilemedi. İnternet bağlantısını kontrol edip tekrar deneyin.') from error
                if time.monotonic()-started>settings['max_seconds']:raise AudioError('Seslendirme süre sınırına ulaştı.')
                if self._cancelled(bot,version):break
                expires=time.time()+settings['max_seconds']+60
                with self.lock:
                    if self._cancelled(bot,version):break
                    if not entry.get('interrupted'):
                        entry['origin']=self._native_room(api,bot,own['uid'])
                        self._save(bot,entry)
                        try:song=api.call('song',scope=bot)
                        except AudioError:song=None
                        if isinstance(song,dict):
                            playlist='aka_tts_'+token
                            queue=api.call('info',0,1,scope=bot) or {}
                            api.call('list','create',playlist,scope=bot)
                            entry.update(playlist=playlist,had_song=True,index=queue.get('PlaybackIndex',0),position=song.get('Position'),
                                         paused=bool(song.get('Paused')),radio=bot in self.store.get('radio_playback',{}))
                            self._save(bot,entry)
                            api.call('list','merge',playlist,'.mix',scope=bot)
                        volume=api.call('volume',scope=bot)
                        entry['volume']=volume.get('Value') if isinstance(volume,dict) else volume
                        repeat=api.call('repeat',scope=bot)
                        entry['repeat']=({0:'off',1:'one',2:'all'}.get(repeat) if isinstance(repeat,int) else str(repeat).lower())
                        entry['interrupted']=True;self._save(bot,entry)
                        if entry.get('had_song'):api.call('stop',scope=bot)
                url=f"http://127.0.0.1:{self.engine.config['port']}/internal/speech/{path.name}"
                moved=True
                speaking_room=self._meet_target(api,bot,target,token,expires,version)
                with self.lock:
                    if speaking_room is None or self._cancelled(bot,version):break
                    api.call('repeat','off',scope=bot);api.call('volume',settings['volume'],scope=bot)
                    api.call('play',url,scope=bot)
                while not self.engine.stop.wait(.5):
                    if self._cancelled(bot,version):break
                    if time.monotonic()-started>settings['max_seconds']:raise AudioError('Seslendirme süre sınırına ulaştı.')
                    snapshot=self.engine.status()
                    if not snapshot['connected'] or not any(c['uid']==target['uid'] and c['clid']==target['clid'] and c['cid']==speaking_room for c in snapshot['clients']):
                        raise AudioError('Dinleyici bu odadan ayrıldı. Seslendirme durduruldu.')
                    try:current=api.call('song',scope=bot)
                    except AudioError:break
                    if not isinstance(current,dict) or current.get('Link')!=url:break
                path.unlink(missing_ok=True)
            result='Seslendirme durduruldu.' if self._cancelled(bot,version) else 'Seslendirme tamamlandı.'
        finally:
            restored=False
            try:
                with self.lock:
                    cancelled=self._cancelled(bot,version);reason=self.reasons.get(bot) if cancelled else None
                    if reason=='manual':entry['interrupted']=False
                    if entry.get('interrupted'):api.call('stop',scope=bot)
                if moved and reason!='move':
                    self._override(bot,entry['origin'],token,time.time()+20)
                    self._wait_room(api,bot,entry['origin'])
                elif reason=='move':
                    entry['origin']=None
                with self.lock:
                    self._resume(api,bot,entry);restored=True
            except (AudioError,OSError):
                self.store.log('speech_recovery','Önceki oda veya müziğe dönüş bağlantı bekliyor.',bot=bot)
            finally:
                with self.engine.lock:
                    if self.engine.voice_overrides.get(bot,{}).get('token')==token:self.engine.voice_overrides.pop(bot,None)
                if restored:self._save(bot,None)
                else:self._save(bot,entry)
                busy=self.store.get('speech_busy',{});busy.pop(bot,None);self.store.put('speech_busy',busy)
                for path in paths:path.unlink(missing_ok=True)
        return result if restored else result+' Önceki oda veya müziğe dönüş bağlantı bekliyor.'

    def recover(self):
        api=None
        for bot,entry in self.store.get('speech_returns',{}).items():
            if not self._position(bot):continue
            try:
                if api is None:api=AudioClient(self.engine.config.get('music_secret','/etc/ts3-panel/music.json'))
                if entry.get('origin'):
                    self._override(bot,entry['origin'],'recovery',time.time()+30);self._wait_room(api,bot,entry['origin'])
                self._resume(api,bot,entry);self._save(bot,None)
                with self.engine.lock:
                    if self.engine.voice_overrides.get(bot,{}).get('token')=='recovery':self.engine.voice_overrides.pop(bot,None)
            except (AudioError,OSError):pass

    def run(self):
        next_recovery=0
        while not self.engine.stop.is_set():
            if time.monotonic()>=next_recovery:
                self.recover();next_recovery=time.monotonic()+20
            jobs = self.store.pending(kinds=('entry_announcement',), limit=1)
            for job in jobs or self.store.pending(kinds=('speech_action',), limit=1):
                payload=json.loads(job['payload'])
                if job['kind'] == 'entry_announcement':
                    from .entry_announcement import play
                    try:
                        with self.engine.media_lock:
                            result = play(self, payload)
                        self.store.finish(job['id'], result)
                        self.store.log('entry_audio', result)
                    except Exception as error:
                        result = str(error) if isinstance(error, ValueError) else 'Giriş anonsu tamamlanamadı.'
                        self.store.finish(job['id'], result, ok=False)
                        self.store.log('entry_audio_error', result)
                    continue
                try:
                    result=self.execute(payload);self.store.finish(job['id'],result)
                    self.store.log('voice_welcome' if payload.get('greeting') else 'speech',result,bot=payload['bot'])
                except Exception as error:
                    result=str(error) if isinstance(error,ValueError) else 'Seslendirme tamamlanamadı. İşlem kaydını kontrol edin.'
                    self.store.finish(job['id'],result,ok=False);self.store.log('speech_error',result,bot=payload['bot'])
                caller=payload.get('caller')
                if caller and any(c['uid']==caller['uid'] and c['clid']==caller['clid'] for c in self.engine.status()['clients']):
                    try:MusicWorker.send(AudioClient(self.engine.config.get('music_secret','/etc/ts3-panel/music.json')),payload['bot'],caller['clid'],result)
                    except (OSError,ValueError):pass
            self.engine.stop.wait(.5)
