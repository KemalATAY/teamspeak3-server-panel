from ..registry import Module, field


class Rooms(Module):
    id = 'rooms'
    name = 'Kişisel odalar'
    description = 'Oda oluştur lobisine giren kişi kendi odasına geçer. Boş odalar bekleme sonunda temizlenir.'
    order = 30
    fields = [field('lobby', 'Oda oluştur lobisi', 'channel', 0),
              field('parent', 'Yeni odaların üst kanalı (0: ana liste)', 'channel', 0),
              field('limit', 'Varsayılan kişi sınırı', 'number', 8, min=1, max=64),
              field('empty_seconds', 'Son kişi çıktıktan sonra sil (saniye)', 'number', 5, min=1, max=86400),
              field('allowed_groups', 'Oda açabilen gruplar (boş: herkes)', 'groups', []),
              field('ignore_groups', 'Otomatik açılıştan hariç gruplar', 'groups', []),
              field('ignore_uids', 'Otomatik açılıştan hariç UID’ler', 'uids', []),
              field('message', 'Oda mesajı', 'template',
                    '{oda} kişisel odanız hazır. Özelden !oda ad Yeni Ad / !oda sifre YeniSifre / !oda limit 8 kullanabilirsiniz.')]

    @staticmethod
    def marker(ctx, uid):
        return f"TS3PANEL:{ctx.config['clock']['deployment']}:room:{uid}"

    def ensure(self, ctx, client, settings):
        uid = client['uid']
        if settings['allowed_groups'] and not set(client['groups']) & set(settings['allowed_groups']):
            ctx.private(client, 'Bu özellik için izin verilen gruplardan birinde olmalısınız.')
            return
        rooms = ctx.store.get('rooms', {})
        owned = rooms.get(uid)
        # Recover a channel created immediately before a process interruption.
        if not owned:
            found = [cid for cid, c in ctx.channels.items() if c.get('channel_topic') == self.marker(ctx, uid)]
            if len(found) == 1:
                owned = {'cid': found[0], 'empty_since': None}
                rooms[uid] = owned
        if owned and owned['cid'] in ctx.channels:
            if ctx.channels[owned['cid']].get('channel_topic') != self.marker(ctx, uid):
                ctx.private(client, 'Odanın sahiplik bilgisi değişmiş. Yöneticiye başvurun.')
                return
            ctx.move(client, owned['cid'], 'personal_room', settings['message'])
            ctx.store.put('rooms', rooms)
            return
        if settings['parent'] and settings['parent'] not in ctx.channels:
            raise ValueError('Kişisel odaların üst kanalı bulunamadı.')
        name = (client['name'][:22] + ' · Oda')[:35]
        if any(c['channel_name'] == name and int(c.get('pid', c.get('cpid', 0))) == settings['parent']
               for c in ctx.channels.values()):
            name += ' ' + str(client['dbid'])[-4:]
        reply = ctx.query.execute('channelcreate', channel_name=name, cpid=settings['parent'],
                                  channel_topic=self.marker(ctx, uid), channel_flag_permanent=1,
                                  channel_flag_maxclients_unlimited=0, channel_maxclients=settings['limit'],
                                  channel_description='Kişisel oda. Sahibi özel mesajla !oda komutlarını kullanabilir.')
        cid = int(reply[0]['cid'])
        ctx.channels[cid] = dict(cid=str(cid), pid=str(settings['parent']), channel_name=name,
                                 channel_topic=self.marker(ctx, uid), channel_flag_permanent='1',
                                 channel_maxclients=str(settings['limit']))
        rooms[uid] = {'cid': cid, 'empty_since': None}
        ctx.store.put('rooms', rooms)
        ctx.move(client, cid, 'personal_room', settings['message'])

    def command(self, ctx, client, settings, command):
        parts = command.split(' ', 2)
        if len(parts) == 1:
            return self.ensure(ctx, client, settings)
        rooms = ctx.store.get('rooms', {})
        own = rooms.get(client['uid'], {})
        cid = own.get('cid')
        if cid not in ctx.channels or ctx.channels[cid].get('channel_topic') != self.marker(ctx, client['uid']):
            return ctx.private(client, 'Önce !oda yazarak kişisel odanızı açın.')
        if len(parts) != 3:
            return ctx.private(client, 'Kullanım: !oda ad Yeni Ad / !oda sifre YeniSifre / !oda limit 8')
        operation, value = parts[1].lower(), parts[2].strip()
        if operation == 'ad':
            if not 1 <= len(value.encode('utf-16-le')) // 2 <= 40 or value.startswith('['):
                return ctx.private(client, 'Oda adı 1–40 karakter olmalı ve [ ile başlamamalı.')
            ctx.query.execute('channeledit', cid=cid, channel_name=value)
            ctx.channels[cid]['channel_name'] = value
        elif operation in ('sifre', 'şifre'):
            if len(value) > 80:
                return ctx.private(client, 'Şifre en fazla 80 karakter olabilir.')
            ctx.query.execute('channeledit', cid=cid, channel_password='' if value == '-' else value)
        elif operation == 'limit':
            if not value.isdigit() or not 1 <= int(value) <= 64:
                return ctx.private(client, 'Kişi sınırı 1–64 arasında olmalı.')
            ctx.query.execute('channeledit', cid=cid, channel_maxclients=int(value), channel_flag_maxclients_unlimited=0)
        else:
            return ctx.private(client, 'Komut bulunamadı. !yardim yazabilirsiniz.')
        # Never store or echo room passwords.
        ctx.store.log('room_edit', 'Kişisel oda ayarı değiştirildi.', uid=client['uid'], cid=cid, operation=operation)
        ctx.private(client, 'Kişisel oda ayarınız güncellendi.')

    def process(self, ctx, settings):
        if settings['lobby']:
            for uid, client in list(ctx.clients.items()):
                excluded = (client.get('is_bot') or uid in settings['ignore_uids'] or
                            bool(set(client['groups']) & set(settings['ignore_groups'])))
                if client['cid'] == settings['lobby'] and uid not in ctx.claimed and not excluded:
                    self.ensure(ctx, client, settings)
                    ctx.claimed.add(uid)
        rooms = ctx.store.get('rooms', {})
        occupied = {c['cid'] for c in ctx.clients.values()}
        for uid, own in list(rooms.items()):
            cid = own['cid']
            channel = ctx.channels.get(cid)
            if not channel:
                rooms.pop(uid)
                continue
            if channel.get('channel_topic') != self.marker(ctx, uid):
                continue
            if cid in occupied:
                own['empty_since'] = None
            elif own.get('empty_since') is None:
                own['empty_since'] = ctx.now.timestamp()
            elif ctx.now.timestamp() - own['empty_since'] >= settings['empty_seconds']:
                # Read immediately before deletion. Never force-delete a populated room.
                current = ctx.query.execute('channelinfo', cid=cid)[0]
                if current.get('channel_topic') == self.marker(ctx, uid):
                    ctx.query.execute('channeldelete', cid=cid, force=0)
                    ctx.store.log('room_delete', 'Boş kişisel oda temizlendi.', cid=cid)
                    rooms.pop(uid)
                    ctx.channels.pop(cid, None)
        ctx.store.put('rooms', rooms)


MODULE = Rooms()
