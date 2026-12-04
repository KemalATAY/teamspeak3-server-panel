"""One-time product changes, with the previous user template retained locally."""
from .modules.welcome import MESSAGE


def apply(store, registry):
    if 'channel_access' in store.modules():
        state=store.modules()['channel_access']
        if state['enabled']:store.save_module('channel_access',False,state['config'])
        store.put('module_error:channel_access',{})
    if not store.get('upgrade_1_2_welcome'):
        state = store.modules()['welcome']
        store.put('welcome_before_1_2', state['config'].get('message',''))
        state['config']['message'] = MESSAGE
        store.save_module('welcome', state['enabled'], registry['welcome'].validate(state['config']))
        afk = store.modules()['afk']
        if afk['config'].get('away_message','').startswith('Hoparlörünüzü kapattığınız için'):
            afk['config']['away_message'] = registry['afk'].defaults()['away_message']
            store.save_module('afk', afk['enabled'], registry['afk'].validate(afk['config']))
        store.put('upgrade_1_2_welcome', True)


def retire_access(ctx):
    """Only retire the panel's own former ACL grants, never unrelated TS3 roles."""
    if ctx.store.get('fixed_channel_templates_done'):return
    policies=ctx.store.get('managed_channels',{})
    if any('permissions' in row for row in policies.values()):
        source=ctx.store.get('channel_templates',{}).get('game1',0)
        if source not in ctx.channels:raise ValueError('Eski panel odalarını dönüştürmek için Game Room şablonu gerekiyor.')
        template=ctx.query.execute('channelpermlist','-permsid',cid=source)
        for cid,row in policies.items():
            if 'permissions' not in row or int(cid) not in ctx.channels:continue
            old=ctx.query.execute('channelpermlist','-permsid',cid=int(cid))
            names={item['permsid'] for item in template}
            for item in old:
                # These were the fixed keys of the retired per-group editor.
                if item['permsid'] not in names and item['permsid'] in (
                    'i_channel_needed_join_power','i_channel_needed_subscribe_power','i_client_needed_talk_power',
                    'i_channel_needed_modify_power','i_channel_needed_delete_power',
                    'i_channel_needed_permission_modify_power','b_channel_group_inheritance_end'):
                    ctx.query.execute('channeldelperm',cid=int(cid),permsid=item['permsid'])
            for item in template:
                ctx.query.execute('channeladdperm',cid=int(cid),permsid=item['permsid'],permvalue=int(item['permvalue']))
            row.pop('permissions',None);row['template']=source
            ctx.store.put('managed_channels',policies)
    for mask,group in ctx.store.get('room_acl_groups',{}).items():
        rows=ctx.query.execute('channelgrouppermlist','-permsid',cgid=group)
        for index,name in enumerate(('i_channel_join_power','i_channel_subscribe_power','i_client_talk_power')):
            expected=75 if int(mask)&(1<<index) else 0
            if any(row.get('permsid')==name and int(row.get('permvalue',-1))==expected for row in rows):
                ctx.query.execute('channelgroupdelperm',cgid=group,permsid=name)
    ctx.store.put('room_acl_groups',{})
    ctx.store.put('fixed_channel_templates_done',True)
    ctx.store.log('room_templates','Panel oda erişim eşleştirmesi kaldırıldı; seçilen örnek odanın izinleri geçerli.')
