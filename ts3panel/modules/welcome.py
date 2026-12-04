import datetime as dt
from ..registry import Module, field

PLACEHOLDERS = ('kullanici', 'giris_saati', 'son_giris', 'giris_sayisi', 'yetkiler', 'klan', 'kayitli_oda',
                'bulundugu_oda', 'kisisel_oda', 'destek_odasi', 'oda_olustur', 'kayit_baslangici', 'bot_adi', 'ip_adresi')
MESSAGE = ('[b][color=#e5844b]Merhaba {kullanici}![/color][/b] [i]İyi sohbetler dileriz.[/i]\n'
           '[b][color=#72a9d6]IP adresiniz:[/color][/b] {ip_adresi}\n'
           '[b][color=#72a9d6]Giriş:[/color][/b] {giris_saati}\n'
           '[b][color=#72a9d6]Önceki giriş:[/color][/b] {son_giris}\n'
           '[b][color=#72a9d6]Giriş sayısı:[/color][/b] {giris_sayisi} [i](bot kaydına göre)[/i]\n'
           '[b][color=#72a9d6]Yetkileriniz:[/color][/b] {yetkiler}\n'
           '[b]Klan:[/b] {klan} · [b]Kayıtlı oda:[/b] {kayitli_oda}\n'
           '[b][color=#79ad83]Kendi odanızı açın:[/color][/b] {oda_olustur} lobisine girin veya {bot_adi} botuna [b]!oda[/b] yazın.\n'
           '[i]Giriş kayıtları {kayit_baslangici} tarihinden itibaren tutulur.[/i]')


class Welcome(Module):
    id = 'welcome'
    name = 'Karşılama mesajı'
    description = 'Yeni bağlanan kişiye giriş geçmişini, yetkilerini ve kullanabileceği odaları özel mesajla anlatır.'
    order = 100
    template_fields = PLACEHOLDERS
    fields = [field('message', 'Ayrıntılı karşılama mesajı', 'template', MESSAGE, placeholders=PLACEHOLDERS),
              field('ignore_uids', 'Mesaj gönderilmeyecek bot UID’leri', 'uids', [])]

    def process(self, ctx, settings):
        start = ctx.store.get('welcome_started')
        if not start:
            start = ctx.now.strftime('%d.%m.%Y')
            ctx.store.put('welcome_started', start)
        states = ctx.store.modules()
        clans = states.get('clans', {}).get('config', {})
        personal = ctx.store.get('rooms', {})
        group_names = {g['id']: g['name'] for g in ctx.groups}
        support = states.get('support', {})
        rooms = states.get('rooms', {})
        pending = ctx.store.get('welcome_pending', {})
        for uid, client in ctx.clients.items():
            if uid in settings['ignore_uids'] or client.get('is_bot'):
                continue
            key = 'visit:' + uid
            before = ctx.previous.get(uid)
            newly_joined = before is None or before['clid'] != client['clid']
            if not ctx.first and newly_joined:
                history = ctx.store.get(key, {'count':0})
                previous = history.get('last')
                joined = ctx.now - dt.timedelta(seconds=client.get('connected_seconds',0))
                history.update(count=history['count']+1,last=joined.isoformat())
                ctx.store.put(key,history)
                pending[uid] = dict(clid=client['clid'],previous=previous,joined=joined.isoformat(),
                                    count=history['count'],next=0,created=ctx.now.timestamp())
                ctx.store.put('welcome_pending',pending)
            entry = pending.get(uid)
            if not entry or entry['clid'] != client['clid'] or ctx.now.timestamp() < entry['next']:
                continue
            previous = entry['previous']
            joined = dt.datetime.fromisoformat(entry['joined'])
            route = ctx.engine.registry['clans'].destination(client, dict(clans, ignore_uids=[], ignore_groups=[]))
            def name(cid, fallback):
                return ctx.channels.get(cid, {}).get('channel_name', fallback)
            values = dict(giris_saati=joined.strftime('%d.%m.%Y %H:%M:%S'),
                          son_giris=dt.datetime.fromisoformat(previous).strftime('%d.%m.%Y %H:%M') if previous else 'Önceki giriş kaydı bulunmuyor',
                          giris_sayisi=entry['count'], yetkiler=', '.join(group_names.get(g, f'Grup #{g}') for g in client['groups'])[:180] or 'Misafir',
                          klan=route['name'] if route else 'Klan kaydı yok',
                          kayitli_oda=name(route['channel'], 'Kayıtlı oda bulunamadı') if route else 'Kayıtlı klan odanız yok',
                          bulundugu_oda=name(client['cid'], 'Oda bulunamadı'),
                          kisisel_oda=name(personal.get(uid, {}).get('cid'), 'Henüz kişisel odanız yok'),
                          destek_odasi=name(support['config']['waiting'], 'Destek şu anda kullanılamıyor') if support.get('enabled') else 'Destek şu anda kullanılamıyor',
                          oda_olustur=name(rooms['config']['lobby'], 'Kişisel oda özelliği şu anda kapalı') if rooms.get('enabled') else 'Kişisel oda özelliği şu anda kapalı',
                          kayit_baslangici=start, bot_adi=states.get('helper', {}).get('config', {}).get('name', 'BOT'),
                          ip_adresi=client.get('ip', 'Alınamadı'))
            if ctx.private(client, ctx.render(settings['message'], client, **values)):
                pending.pop(uid,None)
                ctx.store.log('welcome', 'Karşılama mesajı gönderildi: ' + client['name'], uid=uid, visits=entry['count'])
            else:
                entry['next'] = ctx.now.timestamp()+10
        pending = {uid:value for uid,value in pending.items() if uid in ctx.clients and
                   value['clid']==ctx.clients[uid]['clid'] and ctx.now.timestamp()-value['created']<300}
        ctx.store.put('welcome_pending',pending)


MODULE = Welcome()
