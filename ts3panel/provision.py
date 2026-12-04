"""Idempotent initial/repair setup. Reuse selected rooms and keep user settings."""
from .modules.helper import UNKNOWN_MESSAGE
from .modules.welcome import MESSAGE



def prepare(query, config, store, registry, audio_ready=False, activate=False):
    channels = {int(c['cid']): c for c in query.execute('channellist', '-topic', '-flags')}
    info = set(store.get('clock_active', {}).get('channels', config['clock']['channels']).values())
    states = store.modules()
    claimed = set()
    def valid(cid):
        return cid in channels and cid not in info
    def room(role, name, selected=0):
        if valid(selected):
            claimed.add(selected)
            return selected
        topic = f"TS3PANEL:{config['clock']['deployment']}:system:{role}"
        existing = [cid for cid,c in channels.items() if c.get('channel_topic') == topic]
        if not existing:
            existing = [cid for cid,c in channels.items() if cid not in info|claimed and c['channel_name'] == name]
        if existing:
            cid = existing[0]
        else:
            cid = int(query.execute('channelcreate', channel_name=name, channel_topic=topic,
                                    channel_flag_permanent=1, cpid=0)[0]['cid'])
            channels[cid] = dict(cid=str(cid),pid='0',channel_name=name,channel_topic=topic,channel_flag_permanent='1')
            store.log('setup', 'Gerekli oda hazırlandı: ' + name, cid=cid)
        claimed.add(cid)
        return cid
    waiting = room('support_waiting', 'Destek Bekleme', states['support']['config']['waiting'])
    support = room('support', 'Destek', states['support']['config']['destination'])
    afk = room('afk', 'AFK', states['afk']['config']['channel'])
    lobby = room('personal_lobby', 'Kişisel Oda Oluştur', states['rooms']['config']['lobby'])
    entry = next((cid for cid,c in channels.items() if c.get('channel_flag_default') == '1' and valid(cid)), 0)
    if not entry:
        entry = next((cid for cid in channels if valid(cid) and cid not in claimed), support)
    changes = {'support':dict(waiting=waiting,destination=support),
               'afk':dict(channel=afk,fallback=states['afk']['config']['fallback'] if valid(states['afk']['config']['fallback']) else entry),
               'rooms':dict(lobby=lobby),
               'helper':dict(channel=states['helper']['config']['channel'] if valid(states['helper']['config']['channel']) else support)}
    for name, value in changes.items():
        states[name]['config'].update(value)
    if states['rooms']['config']['parent'] and not valid(states['rooms']['config']['parent']):
        states['rooms']['config']['parent'] = 0
    if not states['music']['config']['bots'] and audio_ready:
        cid = room('music', 'Müzik')
        states['music']['config']['bots'] = [dict(id='aka_muzik_1',name='Müzik Botu 1',channel=cid,enabled=True,
                                                inherit=True,control_uids=[],control_groups=[])]
    for bot in states['music']['config']['bots']:
        if not valid(bot['channel']):
            bot['channel'] = room('music', 'Müzik')
    # Replace only the old shipped help text; customized templates are preserved.
    helper = states['helper']['config']
    if helper['unknown_message'].startswith('[b]Kullanılabilir komutlar[/b]\n• oda'):
        helper['unknown_message'] = UNKNOWN_MESSAGE
    welcome = states['welcome']['config']
    welcome['message'] = welcome['message'].replace('[b]oda[/b]', '[b]!oda[/b]').replace('Komutlar: oda · destek · yardım', 'Komutlar: !oda · !destek · !yardım')
    if activate:
        for name in ('clock','afk','clans','rooms','support','welcome'):
            states[name]['enabled'] = True
        if audio_ready:
            states['helper']['enabled'] = states['music']['enabled'] = True
    for name, state in states.items():
        if name in registry:
            store.save_module(name,state['enabled'],registry[name].validate(state['config']))
    store.put('setup_revision', 2)
    return changes
