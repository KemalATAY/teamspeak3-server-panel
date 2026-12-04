"""Create channels from templates selected by the local server owner."""
import re
import secrets
from .registry import ValidationError
from .query import QueryError

TEMPLATE_ROLES=('header','guest','private','game1','game2','music')
LABELS={'guest':'Misafir','private':'Özel','game1':'Game Room','game2':'Game Room 2','music':'Müzik'}
PROPERTIES=('channel_description','channel_codec','channel_codec_quality','channel_codec_latency_factor',
            'channel_maxclients','channel_maxfamilyclients','channel_flag_maxclients_unlimited',
            'channel_flag_maxfamilyclients_unlimited','channel_flag_maxfamilyclients_inherited','channel_needed_talk_power')


def valid_name(value):
    if not isinstance(value,str) or not value.strip() or len(value.encode('utf-16-le'))//2>40 or any(ord(c)<32 for c in value):
        raise ValidationError('Oda adı 1–40 karakter olmalı.')
    return value.strip()


def sibling_order(channels,parent,position,anchor):
    siblings=[row for row in channels.values() if int(row.get('pid',0))==parent]
    if position=='last':
        previous={int(row.get('channel_order',0)) for row in siblings}
        return next((int(row['cid']) for row in siblings if int(row['cid']) not in previous),0)
    target=channels.get(anchor)
    if position not in ('before','after') or not target or int(target.get('pid',0))!=parent:
        raise ValidationError('Yerleştirme için aynı üst odadaki bir konum seçin.')
    return anchor if position=='after' else int(target.get('channel_order',0))


def validate_create(data,channels):
    if not isinstance(data,dict) or data.get('kind') not in ('normal','clan'):raise ValidationError('Normal oda veya klan seçin.')
    result=dict(kind=data['kind'],name=valid_name(data.get('name')),parent=int(data.get('parent',0)),
                position=data.get('position','last'),anchor=int(data.get('anchor',0)))
    if result['parent'] and result['parent'] not in channels:raise ValidationError('Üst oda bulunamadı.')
    result['after']=sibling_order(channels,result['parent'],result['position'],result['anchor'])
    if result['kind']=='clan':
        if len(result['name'].encode('utf-16-le'))//2>21:raise ValidationError('Klan adı alt oda adlarıyla birlikte sığması için en fazla 21 karakter olmalı.')
    return result


def _create(ctx,name,parent,after,properties,permissions,topic):
    values={key:value for key,value in properties.items() if key in PROPERTIES}
    if not any(row.get('permsid')=='i_client_needed_talk_power' for row in permissions):
        values.pop('channel_needed_talk_power',None)
    values.update(channel_name=valid_name(name),cpid=parent,channel_order=after,channel_flag_permanent=1,channel_topic=topic)
    cid=int(ctx.query.execute('channelcreate',**values)[0]['cid'])
    try:
        for permission in permissions:
            ctx.query.execute('channeladdperm',cid=cid,permsid=permission['permsid'],permvalue=int(permission['permvalue']))
    except BaseException:
        ctx.query.execute('channeldelete',cid=cid,force=1);raise
    row=ctx.query.execute('channelinfo',cid=cid)[0]
    ctx.channels[cid]=dict(row,cid=str(cid),pid=str(parent))
    return cid


def preflight_codecs(ctx,properties):
    names={4:'b_channel_create_modify_with_codec_opusvoice',5:'b_channel_create_modify_with_codec_opusmusic'}
    for codec in sorted({int(row.get('channel_codec',4)) for row in properties}):
        name=names.get(codec)
        if not name:continue
        rows=ctx.query.execute('permget',permsid=name)
        if not rows or int(rows[0].get('permvalue',0))<1:
            label='Opus Music' if codec==5 else 'Opus Voice'
            raise ValidationError(f'Oda açılmadı: BOT hesabında {label} oda oluşturma izni eksik ({name}). Özellik yetkilendirmesini güncel sürümle bir kez çalıştırın.')


def create(ctx,data):
    data=validate_create(data,ctx.channels)
    selected=ctx.store.get('channel_templates',{})
    token=secrets.token_hex(12);created=[];group=None
    try:
        if data['kind']=='normal':
            source=selected.get('game1',0)
            if source and source not in ctx.channels:raise ValidationError('Seçilen örnek oda bulunamadı.')
            properties=ctx.query.execute('channelinfo',cid=source)[0] if source else {}
            permissions=ctx.query.execute('channelpermlist','-permsid',cid=source) if source else []
            preflight_codecs(ctx,[properties])
            cid=_create(ctx,data['name'],data['parent'],data['after'],properties,permissions,'AKA:normal:'+token)
            created.append(cid)
            policies=ctx.store.get('managed_channels',{});policies[str(cid)]=dict(name=data['name'],template=source)
            ctx.store.put('managed_channels',policies)
            return dict(kind='normal',cid=cid,created=created)
        # Read current permissions for each locally selected room.
        templates={}
        for role in TEMPLATE_ROLES:
            cid=selected.get(role)
            if cid not in ctx.channels:raise ValidationError('Önce oda şablonlarının her birini seçin.')
            templates[role]=(ctx.query.execute('channelinfo',cid=cid)[0],ctx.query.execute('channelpermlist','-permsid',cid=cid))
        preflight_codecs(ctx,[row[0] for row in templates.values()])
        groups=ctx.query.execute('servergrouplist')
        if any(row.get('type')=='1' and row['name'].casefold()==data['name'].casefold() for row in groups):
            raise ValidationError('Bu adla bir yetki grubu zaten var. Farklı bir klan adı seçin.')
        source=next((row for row in groups if row['sgid']==str(selected.get('group',0)) and row.get('type')=='1'),None)
        if source is None:raise ValidationError('Şablon olarak kullanılacak klan tagını seçin.')
        group=int(ctx.query.execute('servergroupcopy',ssgid=source['sgid'],tsgid=0,name=data['name'],type=1)[0]['sgid'])
        number=str(secrets.randbelow(1_000_000)).zfill(6)
        while any(f'spacer{number}' in row['channel_name'] for row in ctx.channels.values()):
            number=str(secrets.randbelow(1_000_000)).zfill(6)
        source_properties,source_permissions=templates['header']
        separator=dict(source_properties,channel_description='',channel_maxclients=0,
                       channel_maxfamilyclients=-1,channel_flag_maxclients_unlimited=0,
                       channel_flag_maxfamilyclients_unlimited=1,channel_flag_maxfamilyclients_inherited=0)
        top=_create(ctx,f'[*spacer{number}1]___',data['parent'],data['after'],separator,source_permissions,'AKA:clan:'+token+':top');created.append(top)
        header=_create(ctx,f'[cspacer{number}] ❱❱ '+data['name'],data['parent'],top,separator,source_permissions,'AKA:clan:'+token+':header');created.append(header)
        prior=0;roles={}
        for role,label in LABELS.items():
            properties,permissions=templates[role]
            cid=_create(ctx,'❱❱ '+data['name']+' | '+label,header,prior,properties,permissions,'AKA:clan:'+token+':'+role)
            created.append(cid);roles[role]=cid;prior=cid
        bottom=_create(ctx,f'[*spacer{number}2]___',data['parent'],header,separator,source_permissions,'AKA:clan:'+token+':bottom');created.append(bottom)
        clans=ctx.store.get('managed_clans',{});clans[str(header)]=dict(name=data['name'],channels=created,group=group,roles=roles,token=token)
        ctx.store.put('managed_clans',clans)
        state=ctx.store.modules()['clans'];state['config']['routes'].append(dict(name=data['name'],group=group,channel=roles['guest'],priority=10))
        ctx.store.save_module('clans',state['enabled'],ctx.engine.registry['clans'].validate(state['config']))
        ctx.engine.groups.append(dict(id=group,name=data['name'],type=1))
        return dict(kind='clan',cid=header,group=group,created=created)
    except BaseException:
        for cid in reversed(created):
            try:ctx.query.execute('channeldelete',cid=cid,force=1);ctx.channels.pop(cid,None)
            except QueryError:pass
        if group:
            try:ctx.query.execute('servergroupdel',sgid=group,force=1)
            except QueryError:pass
        raise


def deletion(channels,cid,clans,protected):
    if cid not in channels:raise ValidationError('Oda bulunamadı.')
    selected={cid};changed=True
    while changed:
        children={key for key,row in channels.items() if int(row.get('pid',0)) in selected}
        changed=not children<=selected;selected|=children
    owned=clans.get(str(cid))
    if owned:selected.update(owned['channels'])
    if selected&set(protected):raise ValidationError('Seçimde saat veya bir botun kullandığı oda var. Önce bu oda seçimlerini değiştirin.')
    return selected


def protected_channels(ctx):
    result=set(ctx.store.get('clock_active',{}).get('channels',ctx.config['clock']['channels']).values())
    for name,state in ctx.store.modules().items():
        if not state['enabled']:continue
        data=state['config']
        if name=='afk':result.update(data.get(key,0) for key in ('channel','fallback'))
        if name=='support':result.update(data.get(key,0) for key in ('waiting','destination'))
        if name=='helper':result.add(data.get('channel',0))
        if name=='rooms':result.update(data.get(key,0) for key in ('lobby','parent'))
        if name=='music':result.update(row['channel'] for row in data['bots'] if row['enabled'])
    return result-{0}


def delete(ctx,data):
    cid=int(data['cid']);clans=ctx.store.get('managed_clans',{})
    selected=deletion(ctx.channels,cid,clans,protected_channels(ctx))
    if set(data.get('preview',[]))!=selected:raise ValidationError('Odalar önizlemeden sonra değişti. Yeniden önizleyin.')
    owned=clans.get(str(cid))
    def depth(key):
        value=0;seen=set()
        while key in ctx.channels and key not in seen:
            seen.add(key);key=int(ctx.channels[key].get('pid',0));value+=1
        return value
    for key in sorted(selected,key=depth,reverse=True):
        ctx.query.execute('channeldelete',cid=key,force=1);ctx.channels.pop(key,None)
    if owned and data.get('delete_group'):
        ctx.query.execute('servergroupdel',sgid=owned['group'],force=1)
    clans.pop(str(cid),None);ctx.store.put('managed_clans',clans)
    policies=ctx.store.get('managed_channels',{});ctx.store.put('managed_channels',{key:value for key,value in policies.items() if int(key) not in selected})
    state=ctx.store.modules()['clans'];state['config']['routes']=[row for row in state['config']['routes'] if row['channel'] not in selected]
    ctx.store.save_module('clans',state['enabled'],state['config'])
    return f'{len(selected)} oda silindi.'
