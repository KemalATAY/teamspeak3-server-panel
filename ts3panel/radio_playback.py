"""Resume selected radio streams after an unexpected stream end; respect manual controls."""
import time
from .audio import AudioClient,AudioError,media_url


class RadioPlayback:
    def __init__(self,store,config):
        self.store,self.config=store,config
        self.next_checks={}

    def remember(self,bot,url,name):
        entries=self.store.get('radio_playback',{})
        entries[bot]=dict(url=media_url(url),name=name,paused=False,retries=0,error='')
        self.store.put('radio_playback',entries)
        self.next_checks[bot]=time.time()+15

    def clear(self,bot):
        entries=self.store.get('radio_playback',{})
        if entries.pop(bot,None):self.store.put('radio_playback',entries)
        self.next_checks.pop(bot,None)

    def toggle_pause(self,bot):
        entries=self.store.get('radio_playback',{})
        if bot in entries:
            entries[bot]['paused']=not entries[bot].get('paused',False)
            self.store.put('radio_playback',entries)
            self.next_checks.pop(bot,None)

    def tick(self,now=None):
        now=time.time() if now is None else now
        state=self.store.modules()['music']
        if not state['enabled']:return
        enabled={bot['id'] for bot in state['config']['bots'] if bot['enabled']}
        connected={bot['id'] for bot in self.store.get('music_status',{}).get('bots',[]) if bot.get('connected')}
        entries=self.store.get('radio_playback',{})
        changed=False
        for bot,entry in entries.items():
            if now<self.store.get('speech_busy',{}).get(bot,0):continue
            if bot not in enabled or bot not in connected or entry.get('paused') or now<self.next_checks.get(bot,0):continue
            self.next_checks[bot]=now+15
            try:
                api=AudioClient(self.config.get('music_secret','/etc/ts3-panel/music.json'))
                try:song=api.call('song',scope=bot)
                except AudioError:song=None
                if isinstance(song,dict) and (song.get('Title') or song.get('Link')):
                    if entry.get('error') or entry.get('retries'):
                        entry.update(error='',retries=0);changed=True
                    continue
                api.action(bot,'play',entry['url'])
                entry.update(error='',retries=0);changed=True
                self.store.log('radio_reconnect','Radyo yayını yeniden bağlandı: '+entry['name'],bot=bot)
            except (ValueError,OSError) as error:
                text=str(error) if isinstance(error,ValueError) else 'Radyo yayınına ulaşılamadı.'
                attempts=entry.get('retries',0)+1
                if entry.get('error')!=text or attempts%5==1:
                    self.store.log('radio_reconnect_error','Radyo yeniden deneniyor: '+entry['name']+'. '+text,bot=bot)
                entry.update(error=text,retries=attempts);changed=True
                self.next_checks[bot]=now+min(60,5*2**min(attempts,4))
        if changed:self.store.put('radio_playback',entries)
