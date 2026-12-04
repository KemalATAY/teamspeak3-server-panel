import re
from ..registry import Module, field
from ..query import QueryError


class GuestRooms(Module):
    id = 'guest_rooms'
    name = 'Misafir odası süresi'
    description = 'Misafir odasında süresi dolanı dürter ve aynı klanın uygun oyun odasına taşır.'
    order = 30
    fields = [field('duration', 'Misafir odasında kalma süresi', 'number', 5, min=1, max=86400),
              field('unit', 'Süre birimi', 'choice', 'minutes', options=[
                  dict(value='minutes',label='Dakika'), dict(value='seconds',label='Saniye')]),
              field('channels', 'İzlenecek misafir odaları (boşsa tüm klan misafir odaları)', 'channels', []),
              field('ignore_channels', 'Hariç tutulacak odalar', 'channels', []),
              field('ignore_uids', 'Hariç tutulacak UID’ler', 'uids', []),
              field('ignore_groups', 'Hariç tutulacak yetki grupları', 'groups', []),
              field('send_poke', 'Taşınan kişiyi dürt', 'boolean', True),
              field('poke_message', 'Dürtme mesajı', 'template',
                    'Misafir odası geçici giriş içindir. Lütfen odalarınızdan birine geçiniz.', max=100),
              field('send_message', 'Taşınan kişiye özel mesaj gönder', 'boolean', True),
              field('message', 'Taşınma mesajı', 'template',
                    '[b]Misafir odasında bekleme süreniz doldu.[/b] {oda} odasına alındınız.')]

    @staticmethod
    def guests(ctx, settings):
        if settings['channels']:
            return set(settings['channels'])
        return {cid for cid,row in ctx.channels.items() if int(row.get('pid',0)) and any(word in row['channel_name'].casefold() for word in ('misafir','guest'))}

    def process(self, ctx, settings):
        limit = min(settings['duration']*(60 if settings['unit']=='minutes' else 1), 7*86400)
        sources = self.guests(ctx,settings)-set(settings['ignore_channels'])
        states = ctx.store.get('guest_room_stays',{})
        for uid,client in ctx.clients.items():
            if client['cid'] not in sources or uid in ctx.claimed or ctx.exempt(client,settings):
                states.pop(uid,None)
                continue
            state = states.get(uid)
            if not state or state['cid']!=client['cid'] or state['clid']!=client['clid']:
                state = states[uid] = dict(cid=client['cid'],clid=client['clid'],since=ctx.now.timestamp(),retry=0)
            if ctx.now.timestamp()-state['since']<limit or ctx.now.timestamp()<state['retry']:
                continue
            parent = ctx.channels[client['cid']].get('pid','0')
            candidates = [cid for cid,row in ctx.channels.items() if str(row.get('pid','0'))==str(parent)
                          and re.search(r'game\s*room(?:\s*[12])?\s*$',row['channel_name'],re.I)
                          and cid not in settings['ignore_channels'] and ctx.available(cid)]
            candidates.sort(key=lambda cid: ('2' in ctx.channels[cid]['channel_name'].rsplit('Room',1)[-1],cid))
            state['retry'] = ctx.now.timestamp()+15
            for target in candidates:
                try:
                    moved = ctx.move(client,target,'guest_timeout',settings['message'] if settings['send_message'] else '',
                                     poke=settings['poke_message'] if settings['send_poke'] else '')
                except QueryError as error:
                    if error.code not in (778,770,771):raise
                    moved = False
                if moved:
                    ctx.claimed.add(uid);states.pop(uid,None);break
            if not candidates and not state.get('reported'):
                ctx.store.log('guest_room_blocked','Misafir süresi doldu; aynı klanın uygun oyun odası bulunamadı.',uid=uid,cid=client['cid'])
                state['reported'] = True
        ctx.store.put('guest_room_stays',{uid:value for uid,value in states.items() if uid in ctx.clients})


MODULE = GuestRooms()
