import re
from ..registry import Module, field, ValidationError


class Announcements(Module):
    id = 'announcements'
    name = 'Duyurular'
    description = 'Belirli aralıklarla veya her gün seçtiğiniz saatte sunucuya ya da klan üyelerine mesaj gönderir.'
    order = 90
    fields = [field('items', 'Duyurular', 'announcements', [])]

    def validate_list(self, kind, value):
        result, used = [], set()
        for item in value:
            try:
                key = item['id']
                text = item['text'].strip()
                mode = item['mode']
                at = item.get('at', '20:00')
                interval = int(item.get('minutes', 60))
                group = int(item.get('group', 0))
                enabled = item.get('enabled', True)
                if not isinstance(enabled, bool) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,50}', key) or key in used:
                    raise ValueError()
                if not 1 <= len(text) <= 800 or mode not in ('interval', 'daily') or not 5 <= interval <= 10080:
                    raise ValueError()
                if not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', at) or group < 0:
                    raise ValueError()
            except (KeyError, TypeError, ValueError, AttributeError):
                raise ValidationError('Duyuru adı, metni, zamanı veya hedef grubu geçersiz.')
            used.add(key)
            result.append(dict(id=key, text=text, mode=mode, at=at, minutes=interval, group=group, enabled=enabled))
        return result

    def process(self, ctx, settings):
        states = ctx.store.get('announcements', {})
        for item in settings['items']:
            if not item['enabled']:
                continue
            key = item['id']
            stamp = states.get(key)
            now = ctx.now.timestamp()
            if stamp is None:
                states[key] = now
                continue
            if item['mode'] == 'interval':
                due = now - stamp >= item['minutes'] * 60
            else:
                scheduled = ctx.now.replace(hour=int(item['at'][:2]), minute=int(item['at'][3:]), second=0, microsecond=0)
                due = scheduled.timestamp() <= now and stamp < scheduled.timestamp()
            if not due:
                continue
            # Mark before sending so a restart never duplicates a partly delivered announcement.
            states[key] = now
            ctx.store.put('announcements', states)
            if item['group']:
                for client in ctx.clients.values():
                    if item['group'] in client['groups']:
                        ctx.private(client, item['text'])
            else:
                ctx.query.execute('sendtextmessage', targetmode=3, target=ctx.config['clock']['server_id'], msg=item['text'])
            ctx.store.log('announcement', 'Duyuru gönderildi.', name=key, group=item['group'])
        ctx.store.put('announcements', states)


MODULE = Announcements()
