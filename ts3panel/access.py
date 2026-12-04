"""Grant only bot operations, and verify the effective permissions of its own connection."""
from .query import QueryError

POWER_PAIRS = {
    'i_client_needed_move_power': 'i_client_move_power',
    'i_client_needed_private_textmessage_power': 'i_client_private_textmessage_power',
    'i_client_needed_poke_power': 'i_client_poke_power',
    'i_channel_needed_join_power': 'i_channel_join_power',
    'i_channel_needed_modify_power': 'i_channel_modify_power',
    'i_channel_needed_delete_power': 'i_channel_delete_power',
    'i_channel_needed_subscribe_power': 'i_channel_subscribe_power',
    'i_client_needed_talk_power': 'i_client_talk_power',
}


def empty_ok(query, command, *flags, **params):
    try:
        return query.execute(command, *flags, **params)
    except QueryError as error:
        if error.code != 1281:
            raise
        return []


def channel_scope(config,states,stored):
    managed=set(stored.get('clock_active',{}).get('channels',config['clock']['channels']).values())
    deletable={value['cid'] for value in stored.get('rooms',{}).values() if value.get('cid')}
    managed.update(deletable)
    joined=set()
    audible=set()
    for name,state in states.items():
        data=state.get('config',{})
        if name=='clock':
            managed.update(data.get(role,0) for role in ('clock1','clock2','clock3','clock4','date','online'))
        elif name=='afk':joined.update(data.get(key,0) for key in ('channel','fallback'))
        elif name=='support':joined.update(data.get(key,0) for key in ('waiting','destination'))
        elif name=='rooms':
            joined.update(data.get(key,0) for key in ('lobby','parent'))
            managed.add(data.get('parent',0))
        elif name=='helper':joined.add(data.get('channel',0))
        elif name=='clans':joined.update(route['channel'] for route in data.get('routes',[]))
        elif name=='music':
            audible.update(bot['channel'] for bot in data.get('bots',[]) if bot.get('enabled'))
            joined.update(audible)
    managed.discard(0);joined.discard(0)
    return dict(managed=managed,joined=joined,deletable=deletable,audible=audible)


def required_powers(query, permission_rows,scope=None,budget=100,notices=None):
    names = {str(r['permid']): r['permname'] for r in permission_rows}
    powers = dict.fromkeys(POWER_PAIRS.values(), 100)
    notices=[] if notices is None else notices
    def collect(rows,allowed=None,source=''):
        for row in rows:
            name = row.get('permsid') or names.get(str(row.get('permid', row.get('p'))))
            if name in POWER_PAIRS and (allowed is None or name in allowed):
                key = POWER_PAIRS[name]
                value=int(row.get('permvalue', row.get('v', 0)))
                # A protected user is an optional target, not a prerequisite for starting every module.
                if name in ('i_client_needed_move_power','i_client_needed_private_textmessage_power','i_client_needed_poke_power') and value>budget:
                    note=f'{source}: {name}={value}; botun işlem gücü {budget}. Bu koruma değiştirilmedi.'
                    if note not in notices:notices.append(note)
                    continue
                powers[key] = max(powers[key], value)
    for group in query.execute('servergrouplist'):
        if group.get('type','1')!='1':
            continue
        collect(empty_ok(query, 'servergrouppermlist', '-permsid', sgid=int(group['sgid'])),
                {'i_client_needed_move_power','i_client_needed_private_textmessage_power','i_client_needed_poke_power'},
                f"Sunucu grubu {group['sgid']} ({group.get('name','')})")
    for group in query.execute('channelgrouplist'):
        collect(empty_ok(query, 'channelgrouppermlist', '-permsid', cgid=int(group['cgid'])),
                {'i_client_needed_move_power','i_client_needed_private_textmessage_power','i_client_needed_poke_power'},
                f"Kanal grubu {group['cgid']} ({group.get('name','')})")
    scope=scope or dict(managed=set(),joined=set())
    for channel in query.execute('channellist','-topic'):
        cid=int(channel['cid']);allowed=set()
        if cid in scope['managed']:allowed.add('i_channel_needed_modify_power')
        if cid in scope.get('deletable',set()):allowed.add('i_channel_needed_delete_power')
        if cid in scope['joined']:allowed.add('i_channel_needed_join_power')
        if not allowed:continue
        collect(empty_ok(query, 'channelpermlist', '-permsid', cid=cid),allowed)
        # Moderated music rooms use a talker grant on the authenticated voice client.
        # Query administrators need no personal talk power to issue that grant.
    for client in query.execute('clientlist', '-uid'):
        if client.get('client_type') == '0':
            collect(empty_ok(query, 'clientpermlist', '-permsid', cldbid=int(client['client_database_id'])),
                    {'i_client_needed_move_power','i_client_needed_private_textmessage_power','i_client_needed_poke_power'},
                    f"İstemci {client.get('client_nickname','')} (DB {client['client_database_id']})")
            if client.get('cid'):
                collect(empty_ok(query,'channelclientpermlist','-permsid',cid=int(client['cid']),cldbid=int(client['client_database_id'])),
                        {'i_client_needed_move_power','i_client_needed_private_textmessage_power','i_client_needed_poke_power'},
                        f"İstemci DB {client['client_database_id']}, oda {client['cid']}")
    return powers


def grant_budget(query):
    rows=query.execute('permget',permsid='i_permission_modify_power')
    value=int(rows[0].get('permvalue',0)) if rows else 0
    if value<100:
        raise RuntimeError(f'Kurulum için yönetici izin düzenleme gücü en az 100 olmalı; bu hesapta {value}.')
    return value


def verify_grant_limits(query,wanted,budget=None):
    budget=grant_budget(query) if budget is None else budget
    problems=[]
    for name in set(POWER_PAIRS.values()):
        if name not in wanted:continue
        if wanted[name]>budget:
            problems.append(f'{name}: bot için {wanted[name]} gerekiyor, yönetici izin düzenleme sınırı {budget}')
    if problems:
        raise RuntimeError('Seçili oda/istemci koruması yönetici sınırını aşıyor. İlgisiz korumalı odalar hesaba katılmadı. '+ '; '.join(problems))


def set_group_permissions(query,group_id,wanted,label):
    rows=empty_ok(query,'servergrouppermlist','-permsid',sgid=group_id)
    current={row.get('permsid'):row for row in rows}
    stronger=set(POWER_PAIRS.values())|{'i_channel_max_depth','i_channel_create_modify_with_codec_maxquality'}
    for name,value in wanted.items():
        before=current.get(name)
        if before is None and value==0:
            continue
        if before and before.get('permnegated','0')=='0' and before.get('permskip','0')=='1':
            actual=int(before.get('permvalue','0'))
            if actual==value or (name in stronger and value>=0 and actual>=value):
                continue
        try:
            query.execute('servergroupaddperm',sgid=group_id,permsid=name,permvalue=value,permnegated=0,permskip=1)
        except QueryError as error:
            raise RuntimeError(f'{label} (grup {group_id}): {name}={value} yazılamadı. {error}') from error


def verify_effective(query, wanted):
    failures = []
    for name, minimum in wanted.items():
        rows = query.execute('permget', permsid=name)
        actual = int(rows[0].get('permvalue', 0)) if rows else 0
        if minimum == -1:
            if actual != -1:failures.append(f'{name}: {actual}, gereken sinirsiz (-1)')
            continue
        if actual < minimum:
            failures.append(f'{name}: {actual}, gereken {minimum}')
    if failures:
        raise ValueError('Botun etkin yetkileri eksik: ' + '; '.join(failures))
