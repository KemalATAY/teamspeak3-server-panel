from ..registry import Module, field, ValidationError
from ..query import QueryError


class Clans(Module):
    id = 'clans'
    name = 'Klan yönlendirmeleri'
    description = 'Mevcut yetki grubuna göre girişte klan odasına taşır. Sonraki oda gezilerini serbest bırakır.'
    order = 20
    fields = [field('routes', 'Grup ve oda eşleştirmeleri', 'routes', []),
              field('on_group_change', 'Klan grubu değiştiğinde de taşı', 'boolean', True),
              field('fallback', 'Klan odası doluysa alternatif oda', 'channel', 0),
              field('ignore_groups', 'Hariç tutulacak gruplar', 'groups', []),
              field('ignore_uids', 'Hariç tutulacak UID’ler', 'uids', []),
              field('send_message', 'Klan odasına taşınınca özel mesaj gönder', 'boolean', True),
              field('send_poke', 'Klan odasına taşınınca dürt', 'boolean', True),
              field('poke_message', 'Klan dürtme mesajı', 'template', '{klan} klanınızın odasına taşındınız.', max=100),
              field('message', 'Taşınma mesajı', 'template', '{klan} klanınızın {oda} odasına taşındınız.')]

    def validate_list(self, kind, value):
        result, used = [], set()
        for route in value:
            try:
                group, channel, priority = int(route['group']), int(route['channel']), int(route.get('priority', 10))
                name = route['name'].strip()
                if group < 1 or channel < 1 or not 0 <= priority <= 999 or not name or len(name) > 60 or group in used:
                    raise ValueError()
            except (KeyError, ValueError, TypeError, AttributeError):
                raise ValidationError('Her klan için benzersiz grup, oda, ad ve 0–999 öncelik gerekli.')
            used.add(group)
            result.append(dict(group=group, channel=channel, priority=priority, name=name))
        return result

    def destination(self, client, settings):
        if not self.exempt_match(client, settings):
            return next((r for r in sorted(settings['routes'], key=lambda r: r['priority'])
                         if r['group'] in client['groups']), None)

    @staticmethod
    def exempt_match(client, settings):
        return client['uid'] in settings['ignore_uids'] or bool(set(client['groups']) & set(settings['ignore_groups']))

    def process(self, ctx, settings):
        pending = ctx.store.get('clan_pending',{})
        error = None
        clan_groups = {route['group'] for route in settings['routes']}
        for uid, client in ctx.clients.items():
            before = ctx.previous.get(uid)
            clan_changed = before is not None and (set(before['groups']) & clan_groups) != (set(client['groups']) & clan_groups)
            triggered = before is None or before['clid'] != client['clid'] or (settings['on_group_change'] and clan_changed)
            if (not ctx.first and triggered):
                pending[uid] = dict(clid=client['clid'],origin=client['cid'])
            entry = pending.get(uid)
            if not entry or uid in ctx.claimed or ctx.exempt(client, settings):
                continue
            if entry['clid'] != client['clid'] or entry['origin'] != client['cid']:
                pending.pop(uid,None)
                continue
            route = self.destination(client, settings)
            if route and client['cid'] != route['channel']:
                target = route['channel'] if ctx.available(route['channel']) else settings['fallback']
                try:
                    if ctx.move(client, target, 'clan', settings['message'] if settings.get('send_message', True) else '',
                                poke=settings.get('poke_message', '') if settings.get('send_poke', True) else '', klan=route['name']):
                        ctx.claimed.add(uid)
                        pending.pop(uid,None)
                except QueryError as failure:
                    error = failure
            else:
                pending.pop(uid,None)
        ctx.store.put('clan_pending',{uid:value for uid,value in pending.items() if uid in ctx.clients})
        if error:
            raise error


MODULE = Clans()
