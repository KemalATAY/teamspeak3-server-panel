import json
from ..audio import AudioClient
from ..registry import Module, field, ValidationError
from ..voice import sync

UNKNOWN_MESSAGE = ('[b]Kullanılabilir komutlar[/b]\n• !oda — Kişisel oda açar.\n'
                   '• !destek — Destek sırasına yönlendirir.\n• !yardım — Komutları gösterir.')


class Helper(Module):
    id = 'helper'
    name = 'Görünür yardım botu'
    description = 'Seçtiğiniz odada görünür. Üyeler özel mesajla !oda, !destek veya !yardım yazabilir.'
    order = 4
    fields = [field('channel', 'Botun duracağı destek odası', 'channel', 0),
              field('name', 'Botun giriş adı', 'text', 'Community Helper', max=30),
              field('follow_support', 'Destek görüşmesine eşlik et ve sonra geri dön', 'boolean', True),
              field('unknown_message', 'Anlaşılmayan mesaja yanıt', 'template', UNKNOWN_MESSAGE)]

    def validate(self, data):
        result = super().validate(data)
        if not result['name'].strip() or len(result['name'].encode('utf-16-le')) // 2 > 30:
            raise ValidationError('Bot giriş adı 1–30 karakter olmalı.')
        return result

    def process(self, ctx, settings):
        if not settings['channel']:
            return
        sessions=ctx.store.get('support_sessions',{})
        active={uid:channel for uid,channel in sessions.items() if uid in ctx.clients and ctx.clients[uid]['cid']==channel}
        if active!=sessions:ctx.store.put('support_sessions',active)
        destination=list(active.values())[-1] if settings.get('follow_support',True) and active else settings['channel']
        ctx.engine.helper_digest = True
        try:
            status = sync(ctx,dict(id='aka_destek',name=settings['name'],channel=destination,enabled=True))
        except Exception:
            ctx.engine.helper_connected = False
            raise
        ctx.engine.helper_connected = status.get('connected',False)

    def disabled(self, ctx):
        ctx.engine.helper_connected = False
        if not ctx.engine.__dict__.pop('helper_digest', None):
            return
        api = AudioClient(ctx.config.get('music_secret', '/etc/ts3-panel/music.json'))
        api.call('settings', 'bot', 'set', 'aka_destek', 'run', 'false')
        live = next((b for b in api.call('bot', 'list') or [] if b['Name'] == 'aka_destek'), {})
        if live.get('Id') is not None:
            api.call('bot', 'disconnect', scope='aka_destek')
        ctx.engine.__dict__.get('voice_cache',{}).pop('aka_destek',None)


MODULE = Helper()
