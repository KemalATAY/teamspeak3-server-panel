import copy
from ..registry import Module, field, ValidationError
from ..legacy_clock import ROLES, verify_channel, channel_names, marker, choose_prefixes


class Clock(Module):
    id = 'clock'
    name = 'Büyük saat ve sayaçlar'
    description = 'Dört oda birleşerek saati gösterir. Tarih, çevrimiçi sayısı ve rekor panelde güncellenir.'
    order = 80
    enabled = True
    fields = [field('clock1', 'Saat · 1. satır odası', 'channel', 0, info_channel=True),
              field('clock2', 'Saat · 2. satır odası', 'channel', 0, info_channel=True),
              field('clock3', 'Saat · 3. satır odası', 'channel', 0, info_channel=True),
              field('clock4', 'Saat · 4. satır odası', 'channel', 0, info_channel=True),
              field('date', 'Tarih odası', 'channel', 0, info_channel=True),
              field('online', 'Çevrimiçi sayacı odası', 'channel', 0, info_channel=True),
              field('ignore_uids', 'Sayaçtan çıkarılacak UID’ler', 'uids', [])]

    def validate(self, data):
        result = super().validate(data)
        ids = [result[role] for role in ROLES]
        if any(ids) and (not all(ids) or len(set(ids)) != 6):
            raise ValidationError('Saat için dört, tarih ve sayaç için iki olmak üzere altı farklı oda seçin.')
        return result

    def process(self, ctx, settings):
        config = copy.deepcopy(ctx.config['clock'])
        selected = {role:settings[role] or config['channels'][role] for role in ROLES}
        active = ctx.store.get('clock_active', {})
        if active.get('channels') == selected:
            config['channels'] = selected
            config['prefixes'] = active['prefixes']
        elif selected != config['channels'] or not all(ctx.channels.get(selected[r], {}).get('channel_topic') == marker(config,r) for r in ROLES):
            # Selection was explicitly saved by the authenticated owner. Inspect every target first.
            for role, cid in selected.items():
                channel = ctx.channels.get(cid)
                if (not channel or channel.get('pid', channel.get('cpid')) != '0' or
                    channel.get('channel_flag_permanent') != '1' or channel.get('channel_flag_default') == '1' or
                    any(c['cid'] == cid for c in ctx.clients.values()) or
                    any(int(c.get('pid',c.get('cpid',0))) == cid for c in ctx.channels.values())):
                    raise ValidationError('Bilgi odaları ana listede, kalıcı, boş ve alt odasız olmalı; giriş odası seçilemez.')
                if channel.get('channel_topic','').startswith('TS3PANEL:'):
                    raise ValidationError('Kişisel oda saat kanalı olarak kullanılamaz.')
            backup_key = 'clock_original:' + ','.join(str(selected[r]) for r in ROLES)
            if ctx.store.get(backup_key) is None:
                ctx.store.put(backup_key, {str(cid):copy.deepcopy(ctx.channels[cid]) for cid in selected.values()})
            config['channels'] = selected
            config['prefixes'] = choose_prefixes({cid:c for cid,c in ctx.channels.items() if cid not in selected.values()})
            predecessor = 0
            for role, cid in selected.items():
                ctx.query.execute('channeledit', cid=cid, channel_topic=marker(config,role),
                                  channel_flag_maxclients_unlimited=0, channel_maxclients=0, channel_order=predecessor)
                ctx.channels[cid].update(channel_topic=marker(config,role),channel_maxclients='0',
                                          channel_flag_maxclients_unlimited='0',channel_order=str(predecessor))
                predecessor = cid
        count = sum(uid not in settings['ignore_uids'] and not client.get('is_bot') for uid, client in ctx.clients.items())
        record = ctx.store.get('online_record', {'count': 0})
        if count > record['count']:
            ctx.store.put('online_record', dict(count=count, at=ctx.now.isoformat()))
        names = channel_names(config, ctx.now, count)
        for role, name in zip(ROLES, names):
            cid = config['channels'][role]
            channel = ctx.channels.get(cid)
            verify_channel(config, role, channel)
            if channel['channel_name'] != name:
                ctx.query.execute('channeledit', cid=cid, channel_name=name)
                channel['channel_name'] = name
        ctx.store.put('clock_active', dict(channels=config['channels'], prefixes=config['prefixes']))


MODULE = Clock()
