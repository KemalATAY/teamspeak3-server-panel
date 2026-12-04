from ..registry import Module, field, ValidationError


class AFK(Module):
    id = 'afk'
    name = 'AFK ve geri dönüş'
    description = 'Away veya hoparlör durumuna göre AFK odasına taşır; durum düzeldiğinde önceki odaya döndürür.'
    order = 10
    fields = [field('channel', 'AFK odası', 'channel', 0),
              field('fallback', 'Eski oda yoksa dönüş odası', 'channel', 0),
              field('trigger', 'Hangi durumda AFK sayılacak?', 'choice', 'speaker', options=[
                  dict(value='speaker', label='Hoparlörünü kapatanlar'),
                  dict(value='away', label='Away durumuna geçenler'),
                  dict(value='either', label='Her ikisi: Away veya hoparlör kapalı')]),
              field('delay', 'Taşımadan önce bekleme (saniye)', 'number', 5, min=0, max=300),
              field('ignore_groups', 'Hariç tutulacak gruplar', 'groups', []),
              field('ignore_uids', 'Hariç tutulacak UID’ler', 'uids', []),
              field('ignore_channels', 'Hariç tutulacak oda numaraları', 'groups', []),
              field('send_message', 'AFK ve dönüş özel mesajı gönder', 'boolean', True),
              field('send_poke', 'AFK odasına taşınınca dürt', 'boolean', True),
              field('poke_message', 'AFK dürtme mesajı', 'template',
                    'AFK olduğunuz için AFK odasına taşındınız. Aktif olduğunuzda geri alınacaksınız.', max=100),
              field('away_message', 'AFK mesajı', 'template',
                    '[b][color=#e5a04b]AFK[/color][/b] olduğunuz için AFK odasına alındınız. Aktif olduğunuzda önceki odanıza döneceksiniz.'),
              field('back_message', 'Dönüş mesajı', 'template', 'Tekrar hoş geldiniz. {oda} odasına geri alındınız.')]

    @staticmethod
    def active(client, settings):
        trigger = settings.get('trigger', 'speaker')
        return ((trigger in ('speaker', 'either') and client.get('muted', False)) or
                (trigger in ('away', 'either') and client.get('away', False)))

    def process(self, ctx, settings):
        if not settings['channel']:
            return
        states = ctx.store.get('afk', {})
        for uid, client in ctx.clients.items():
            state = states.get(uid)
            muted = self.active(client, settings)
            if state and state.get('moved'):
                if client['cid'] != state['afk']:
                    # A human or another authorized admin moved them. Do not fight that decision.
                    state['suspended'] = True
                if not muted:
                    if not state.get('suspended') and client['cid'] == state['afk']:
                        target = state['origin'] if ctx.available(state['origin']) else settings['fallback']
                        if ctx.move(client, target, 'afk_return', settings['back_message'] if settings.get('send_message', True) else ''):
                            ctx.claimed.add(uid)
                        else:
                            ctx.claimed.add(uid)
                            continue
                    states.pop(uid, None)
                else:
                    ctx.claimed.add(uid)
                continue
            if not muted or ctx.exempt(client, settings) or client['cid'] in settings['ignore_channels']:
                states.pop(uid, None)
                continue
            if client['cid'] == settings['channel']:
                continue
            state = states.setdefault(uid, {'since': ctx.now.timestamp()})
            ctx.claimed.add(uid)
            if ctx.now.timestamp() - state['since'] >= settings['delay']:
                origin = client['cid']
                ctx.store.put('afk', states)
                if ctx.move(client, settings['channel'], 'afk',
                            settings['away_message'] if settings.get('send_message', True) else '',
                            poke=settings.get('poke_message', '') if settings.get('send_poke', True) else ''):
                    state.update(origin=origin, afk=settings['channel'], moved=True)
        states = {uid: state for uid, state in states.items() if uid in ctx.clients}
        ctx.store.put('afk', states)


MODULE = AFK()
