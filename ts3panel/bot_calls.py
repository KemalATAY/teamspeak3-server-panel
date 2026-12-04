"""Temporary room visits. Speech leases take priority; voice sync owns all moves."""
from .registry import ValidationError
from .music_worker import MusicWorker


def bots(states):
    result={row['id']:row for row in states['music']['config']['bots'] if row['enabled']} if states['music']['enabled'] else {}
    if states['helper']['enabled']:
        result['aka_destek']=dict(id='aka_destek',channel=states['helper']['config']['channel'],name=states['helper']['config']['name'])
    return result


def request_move(ctx,bot,cid=None,home=False,caller=None):
    states=ctx.store.modules()
    if not states['bot_calls']['enabled']:raise ValidationError('Bot çağırma özelliği kapalı.')
    available=bots(states)
    if bot not in available:raise ValidationError('Etkin bir bot seçin.')
    if caller:
        client=ctx.clients.get(caller['uid'])
        if not client or client['clid']!=caller['clid']:raise ValidationError('Komutu gönderen kişi artık bağlı değil.')
        if not MusicWorker.allowed(client,states['music']['config'],None if bot=='aka_destek' else bot):
            raise ValidationError('Bu botu çağırma yetkiniz yok.')
        cid=client['cid']
    destination=available[bot]['channel'] if home else cid
    if not isinstance(destination,int) or destination not in ctx.channels:raise ValidationError('Hedef oda bulunamadı.')
    if not ctx.available(destination):raise ValidationError('Hedef oda dolu veya saat için ayrılmış.')
    worker=getattr(ctx.engine,'speech_worker',None)
    if worker:worker.cancel(bot,reason='move')
    visits=ctx.store.get('bot_calls',{})
    visits[bot]=dict(cid=destination,home=bool(home),at=ctx.now.timestamp())
    ctx.store.put('bot_calls',visits)
    ctx.engine.__dict__.get('voice_cache',{}).get(bot,{}).pop('next_check',None)
    ctx.store.log('bot_room','Bot varsayılan odasına dönüyor.' if home else 'Bot çağrıldığı odaya gidiyor.',bot=bot,destination=destination)
    return 'Varsayılan odama dönüyorum.' if home else 'Odanıza geliyorum. Çalma devam edecek.'


def tick(ctx):
    visits=ctx.store.get('bot_calls',{})
    if not visits:return
    states=ctx.store.modules();active=bots(states)
    identities={ctx.store.get('voice_identity:'+key,{}).get('uid') for key in active}
    kept={}
    for bot,visit in visits.items():
        if states['bot_calls']['enabled'] and bot in active and visit['cid'] in ctx.channels:
            if visit.get('home') or any(c['cid']==visit['cid'] and not c.get('is_bot') and c['uid'] not in identities for c in ctx.clients.values()):
                kept[bot]=visit;continue
        ctx.engine.__dict__.get('voice_cache',{}).get(bot,{}).pop('next_check',None)
        ctx.store.log('bot_room_return','Çağrıldığı oda boşaldı veya çağırma kapatıldı; bot geri dönüyor.',bot=bot)
    if kept!=visits:ctx.store.put('bot_calls',kept)
