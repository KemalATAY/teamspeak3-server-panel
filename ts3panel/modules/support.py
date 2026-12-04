from ..registry import Module, field


class Support(Module):
    id = 'support'
    name = 'Destek sırası'
    description = 'Bekleme odasını sıraya çevirir, yetkilileri haberdar eder ve sıradaki kişiyi çağırır.'
    order = 40
    fields = [field('waiting', 'Destek bekleme odası', 'channel', 0),
              field('destination', 'Görüşme odası', 'channel', 0),
              field('staff_groups', 'Bildirim alacak yetkili grupları', 'groups', []),
              field('open_hour', 'Açılış saati (0–23)', 'number', 0, min=0, max=23),
              field('close_hour', 'Kapanış saati (aynıysa 24 saat)', 'number', 0, min=0, max=23),
              field('poke', 'Yetkilileri dürt', 'boolean', False),
              field('cooldown', 'Yetkili bildirim aralığı (saniye)', 'number', 60, min=30, max=3600),
              field('message', 'Sıra mesajı', 'template', 'Destek sırasına alındınız. Sıranız: {sira}. Lütfen bekleyin.'),
              field('taken_message', 'Çağrılma mesajı', 'template', 'Destek görüşmeniz için {oda} odasına alındınız.')]

    @staticmethod
    def is_open(settings, now):
        start, end = settings['open_hour'], settings['close_hour']
        return start == end or (start <= now.hour < end if start < end else now.hour >= start or now.hour < end)

    def process(self, ctx, settings):
        if not settings['waiting']:
            ctx.store.put('support_queue', [])
            return
        waiting = {uid: c for uid, c in ctx.clients.items() if c['cid'] == settings['waiting'] and not c.get('is_bot')
                   and not set(c['groups']) & set(settings['staff_groups'])}
        old = ctx.store.get('support_queue', [])
        queue = [uid for uid in old if uid in waiting]
        newcomers = [uid for uid in waiting if uid not in queue]
        queue.extend(newcomers)
        for index, uid in enumerate(queue):
            if uid in newcomers:
                if self.is_open(settings, ctx.now):
                    ctx.private(waiting[uid], ctx.render(settings['message'], waiting[uid], sira=index + 1))
                else:
                    ctx.private(waiting[uid], 'Destek şu anda kapalı. Talebiniz sırada bekliyor; açık saatlerde ilgilenilecektir.')
        last = ctx.store.get('support_notified', 0)
        if queue and self.is_open(settings, ctx.now) and ctx.now.timestamp() - last >= settings['cooldown']:
            for client in ctx.clients.values():
                if set(client['groups']) & set(settings['staff_groups']):
                    if settings['poke']:
                        ctx.query.execute('clientpoke', clid=client['clid'], msg=f'Destek sırasında {len(queue)} kişi bekliyor.')
                    else:
                        ctx.private(client, f'Destek sırasında {len(queue)} kişi bekliyor. Panelden sıradakini alabilirsiniz.')
            ctx.store.put('support_notified', ctx.now.timestamp())
        ctx.store.put('support_queue', queue)


MODULE = Support()
