import hashlib
import json
import os
from pathlib import Path
import re
from ..audio import AudioClient, AudioError
from ..registry import Module, field, ValidationError
from ..query import QueryError
from ..voice import sync

PLAY_RIGHTS = ['cmd.help.*', 'cmd.play', 'cmd.pause', 'cmd.stop', 'cmd.volume', 'cmd.seek', 'cmd.song',
               'cmd.add', 'cmd.next', 'cmd.previous', 'cmd.clear', 'cmd.list.*', 'cmd.repeat.*', 'cmd.random.*']


class Music(Module):
    id = 'music'
    name = 'Müzik botları'
    description = 'YouTube ve radyo yayınları, çoklu bot, ses kontrolü ve çalma sırası. Her bot bir TS3 bağlantısı kullanır.'
    order = 5
    fields = [field('bots', 'Müzik botları', 'bots', []),
              field('control_groups', 'Müzik kontrol yetkisi olan gruplar', 'groups', []),
              field('control_uids', 'Müzik kontrolü olan UID’ler', 'uids', []),
              field('maximum_volume', 'Kullanıcıların çıkabileceği ses düzeyi', 'number', 80, min=1, max=100)]

    def validate_list(self, kind, values):
        result, ids = [], set()
        for row in values:
            try:
                key, name, cid = row['id'], row['name'].strip(), int(row['channel'])
                enabled = row['enabled']
                if not isinstance(enabled, bool) or not re.fullmatch(r'aka_[a-z0-9_]{1,35}', key) or key in ids or key == 'aka_destek':
                    raise ValueError()
                if not name or len(name.encode('utf-16-le')) // 2 > 30 or cid < 1:
                    raise ValueError()
            except (KeyError, TypeError, ValueError, AttributeError):
                raise ValidationError('Bot kodu aka_ ile başlamalı; ad, oda ve açık/kapalı durumu gerekli.')
            ids.add(key)
            try:
                groups = row.get('control_groups', [])
                uids = row.get('control_uids', [])
                inherit = row.get('inherit', True)
                if isinstance(uids, str):
                    uids = re.split(r'[\n,]+', uids)
                if not isinstance(groups, list) or not isinstance(uids, list) or not isinstance(inherit, bool):
                    raise ValueError()
                groups = list(dict.fromkeys(int(g) for g in groups))
                if any(g < 1 for g in groups) or any(not isinstance(u, str) or len(u.strip()) > 100 for u in uids):
                    raise ValueError()
                uids = list(dict.fromkeys(u.strip() for u in uids if u.strip()))
                if len(groups) > 500 or len(uids) > 500:
                    raise ValueError()
            except (TypeError, ValueError):
                raise ValidationError('Botun kontrol grupları veya Unique ID listesi geçersiz.')
            result.append(dict(id=key, name=name, channel=cid, enabled=enabled, inherit=inherit,
                               control_groups=groups, control_uids=uids))
        return result

    @staticmethod
    def rights(settings):
        # Nested rules require API + loopback together. Chat users only receive playback rights.
        # All user controls go through the panel's per-bot ACL. No alternate native chat/poke path.
        return '"+" = []\n[[rule]]\nisapi = true\n[[rule.rule]]\nip = ["127.0.0.1", "::1"]\n"+" = "*"\n'

    def process(self, ctx, settings):
        statuses, errors = [], []
        wanted = {b['id'] for b in settings['bots']}
        digest = json.dumps(sorted(wanted))
        if ctx.engine.__dict__.get('music_membership') != digest:
            api = AudioClient(ctx.config.get('music_secret','/etc/ts3-panel/music.json'))
            for old in api.call('bot','list') or []:
                if old.get('Name','').startswith('aka_') and old['Name']!='aka_destek' and old['Name'] not in wanted:
                    api.call('settings','bot','set',old['Name'],'run','false')
                    if old.get('Id') is not None:
                        api.call('bot','disconnect',scope=old['Name'])
            ctx.engine.music_membership = digest
        for bot in settings['bots']:
            try:
                statuses.append(sync(ctx,bot,settings['maximum_volume'],ensure_talk=True))
            except (AudioError, QueryError, OSError) as error:
                text = str(error) if not isinstance(error,OSError) else 'Ses altyapısına ulaşılamadı.'
                statuses.append(dict(id=bot['id'],name=bot['name'],connected=False,status=text))
                errors.append(bot['name']+': '+text)
        ctx.engine.music_digest = True
        ctx.store.put('music_status',dict(ready=not errors,bots=statuses,at=ctx.now.timestamp()))
        if errors:
            raise AudioError('; '.join(errors))

    def disabled(self, ctx):
        if not ctx.engine.__dict__.pop('music_digest', None):
            return
        api = AudioClient(ctx.config.get('music_secret', '/etc/ts3-panel/music.json'))
        for bot in api.call('bot', 'list') or []:
            if bot.get('Name', '').startswith('aka_') and bot['Name'] != 'aka_destek':
                api.call('settings', 'bot', 'set', bot['Name'], 'run', 'false')
                if bot.get('Id') is not None:
                    api.call('bot', 'disconnect', scope=bot['Name'])
        ctx.store.put('music_status', dict(ready=True, bots=[], at=ctx.now.timestamp()))
        ctx.engine.voice_cache = {key:value for key,value in ctx.engine.__dict__.get('voice_cache',{}).items() if key=='aka_destek'}


MODULE = Music()
