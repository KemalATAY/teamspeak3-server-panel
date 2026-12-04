"""Undo a second clan membership; use native permission audit records to identify the actor."""
import datetime as dt
import hashlib
import re
from ..registry import Module, field
from ..query import QueryError

ADDED = re.compile(r"client\s+'.*?'\s*\(id:(\d+)\)\s+was added to servergroup\s+'.*?'\s*\(id:(\d+)\)\s+by client\s+'.*?'\s*\(id:(\d+)\)",re.I)


def additions(rows, now):
    result=[]
    for row in rows:
        text=' '.join(str(value) for value in row.values())
        match=ADDED.search(text)
        if not match:continue
        stamp=re.search(r'(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2}:\d{2})',text)
        if not stamp:continue
        at=dt.datetime.fromisoformat(stamp[1]+'T'+stamp[2]).replace(tzinfo=dt.timezone.utc).timestamp()
        if not -10<=now-at<=180:continue
        target,group,actor=map(int,match.groups())
        result.append(dict(dbid=target,group=group,actor=actor,at=at,key=hashlib.sha256(text.encode()).hexdigest()))
    return sorted(result,key=lambda row:row['at'])


class ClanGuard(Module):
    id='clan_guard'
    name='Tek klan tagı'
    description='İkinci klan tagını geri alır ve tagı veren çevrimiçi kişiyi dürter.'
    order=6
    fields=[field('notify_actor','İkinci tagı veren kişiyi dürt','boolean',True),
            field('poke_message','Dürtme mesajı','template',
                  'Bir kişiye iki klan tagı verilemez. Son eklediğiniz klan tagı geri alındı.',max=100)]

    def process(self,ctx,settings):
        clan_groups={row['group'] for row in ctx.store.modules()['clans']['config']['routes']}
        if len(clan_groups)<2:return
        now=ctx.now.timestamp()
        if not getattr(ctx.engine,'clan_audit_ready',False):
            info=ctx.query.execute('serverinfo')[0]
            keys=('virtualserver_log_permissions','virtualserver_log_client','virtualserver_log_query')
            before=ctx.store.get('clan_guard_log_original')
            if not isinstance(before,dict):
                before={key:info.get(key,'0') for key in keys};ctx.store.put('clan_guard_log_original',before)
            changes={key:1 for key in keys if info.get(key)!='1'}
            if changes:ctx.query.execute('serveredit',**changes)
            ctx.engine.clan_audit_ready=True
        handled=ctx.store.get('clan_guard_events',{})
        if now>=getattr(ctx.engine,'clan_audit_next',0):
            rows=ctx.query.execute('logview',lines_count=80,reverse=1,instance=0)
            events=additions(rows,now)
            ctx.engine.clan_audit_next=now+2
            for event in reversed(events):
                if event['key'] in handled or event['group'] not in clan_groups:continue
                try:
                    memberships=ctx.query.execute('servergroupsbyclientid',cldbid=event['dbid'])
                except QueryError as error:
                    if error.code in (512,1281):handled[event['key']]=now;continue
                    raise
                groups={int(row['sgid']) for row in memberships}&clan_groups
                if len(groups)>1 and event['group'] in groups:
                    ctx.query.execute('servergroupdelclient',sgid=event['group'],cldbid=event['dbid'])
                    target=next((client for client in ctx.clients.values() if client['dbid']==event['dbid']),None)
                    if target:target['groups']=[group for group in target['groups'] if group!=event['group']]
                    actor=next((client for client in ctx.clients.values() if client['dbid']==event['actor']),None)
                    if settings['notify_actor'] and actor:ctx.poke(actor,ctx.render(settings['poke_message'],actor))
                    ctx.store.log('clan_tag_removed','İkinci klan tagı geri alındı.',target_dbid=event['dbid'],
                                  removed_group=event['group'],actor_dbid=event['actor'],actor_online=bool(actor))
                handled[event['key']]=now
            ctx.store.put('clan_guard_events',{key:at for key,at in handled.items() if now-at<600})
        # Snapshot transitions catch additions even if the native log has rolled over.
        # A pre-existing ambiguous pair is preserved: its last-added tag is unknowable.
        known=ctx.store.get('clan_guard_members',{})
        changed=False
        for client in ctx.clients.values():
            if client.get('is_bot'):continue
            key=str(client['dbid']);current=set(client['groups'])&clan_groups
            prior=set(known.get(key,[]))&clan_groups
            added=current-prior
            if prior and len(current)>1 and len(added)==1:
                group=next(iter(added));ctx.query.execute('servergroupdelclient',sgid=group,cldbid=client['dbid'])
                client['groups'].remove(group);current.remove(group)
                ctx.store.log('clan_tag_removed','İkinci klan tagı geri alındı; ekleyen kişi denetim kaydında bulunamadı.',target_dbid=client['dbid'],removed_group=group)
            if known.get(key)!=sorted(current):known[key]=sorted(current);changed=True
        # Check one clan per interval rather than blocking movement with a full scan.
        if now>=getattr(ctx.engine,'clan_members_next',0):
            ordered=sorted(clan_groups);index=getattr(ctx.engine,'clan_members_index',0)%len(ordered);group=ordered[index]
            ctx.engine.clan_members_index=index+1;ctx.engine.clan_members_next=now+3
            rows=ctx.query.execute('servergroupclientlist',sgid=group)
            members={str(row['cldbid']) for row in rows}
            seen=ctx.engine.__dict__.setdefault('clan_members_seen',{})
            previous=seen.get(group)
            if previous is not None:
                for key in members-previous:
                    prior=set(known.get(key,[]))&clan_groups
                    if prior and group not in prior:
                        memberships=ctx.query.execute('servergroupsbyclientid',cldbid=int(key))
                        current={int(row['sgid']) for row in memberships}&clan_groups
                        if len(current)>1:
                            ctx.query.execute('servergroupdelclient',sgid=group,cldbid=int(key));members.discard(key)
                            ctx.store.log('clan_tag_removed','Son gözlenen ikinci klan tagı geri alındı.',target_dbid=int(key),removed_group=group)
            for key in members:
                value=sorted((set(known.get(key,[]))&clan_groups)|{group})
                if known.get(key)!=value:known[key]=value;changed=True
            for key in (previous or set())-members:
                if group in known.get(key,[]):known[key].remove(group);changed=True
            seen[group]=members
        if changed:ctx.store.put('clan_guard_members',known)

    def disabled(self,ctx):
        original=ctx.store.get('clan_guard_log_original')
        if not isinstance(original,dict):return
        info=ctx.query.execute('serverinfo')[0]
        changes={key:value for key,value in original.items() if value!='1' and info.get(key)=='1'}
        if changes:ctx.query.execute('serveredit',**changes)
        ctx.store.put('clan_guard_log_original',None)
        ctx.engine.clan_audit_ready=False


MODULE=ClanGuard()
