from ..registry import Module, field


class VoiceWelcome(Module):
    id='voice_welcome'
    name='UID ile sesli karşılama'
    description='Seçili kişi giriş yaptığında bot odasına gider, mesajı okur ve önceki odasına döner.'
    order=110
    template_fields=('kullanici',)
    fields=[field('bot','Karşılayacak bot','bot','aka_destek',max=50),
            field('uids','Sesli karşılanacak kişiler','uids',[],names_key='uid_names'),
            field('message','Okunacak karşılama mesajı','template','Hoş geldin {kullanici}. İyi sohbetler dileriz.',placeholders=['kullanici']),
            field('cooldown','Aynı kişiyi yeniden karşılamadan önce bekleme (saniye)','number',30,min=0,max=3600)]

    def process(self,ctx,settings):
        if ctx.first:return
        spoken=ctx.store.get('voice_welcome_last',{})
        for uid,client in ctx.clients.items():
            old=ctx.previous.get(uid)
            if uid in getattr(ctx,'entry_announcers',()) or uid not in settings['uids'] or client.get('is_bot') or (old and old['clid']==client['clid']):continue
            if ctx.now.timestamp()-spoken.get(uid,0)<settings['cooldown']:continue
            worker=getattr(ctx.engine,'speech_worker',None)
            if worker:
                worker.enqueue(settings['bot'],ctx.render(settings['message'],client),target=dict(uid=uid,clid=client['clid']),greeting=True)
                spoken[uid]=ctx.now.timestamp()
        ctx.store.put('voice_welcome_last',{uid:at for uid,at in spoken.items() if uid in settings['uids']})


MODULE=VoiceWelcome()
