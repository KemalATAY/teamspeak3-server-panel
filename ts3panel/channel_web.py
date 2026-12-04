import secrets,time
from flask import jsonify,request,session
from .registry import ValidationError
from .channel_manager import validate_create,deletion,protected_channels,TEMPLATE_ROLES


def register(app,owner,engine,store):
    def context():
        from types import SimpleNamespace
        snapshot=engine.status()
        return SimpleNamespace(store=store,config=engine.config,channels={int(row['cid']):row for row in snapshot['channels']})
    def live():
        if engine.demo:raise ValidationError('Önizleme gerçek oda oluşturmaz veya silmez.')
        if not engine.config.get('feature_permissions_revision'):raise ValidationError('Yeni oda işlemleri için tek seferlik özellik yetkilendirmesini tamamlayın.')
        if not engine.status()['connected']:raise ValidationError('TeamSpeak bağlantısı bekleniyor.')

    @app.get('/api/channels/manage',endpoint='channel_manage')
    @owner
    def list_channels():
        return jsonify(clans=store.get('managed_clans',{}),normal=store.get('managed_channels',{}),
                       protected=list(protected_channels(context())),authorized=bool(engine.config.get('feature_permissions_revision')))

    @app.put('/api/channels/templates')
    @owner
    def templates():
        data=request.get_json()
        if not isinstance(data,dict) or set(data)!=set((*TEMPLATE_ROLES,'group')):
            raise ValidationError('Tüm şablon alanlarını seçin.')
        snapshot=engine.status()
        rooms={int(row['cid']) for row in snapshot['channels']}
        groups={int(row['id']) for row in snapshot['groups'] if int(row.get('type',1))==1}
        for key,value in data.items():
            if type(value) is not int or (value and value not in (groups if key=='group' else rooms)):
                raise ValidationError('Şablon seçimi geçersiz.')
        store.put('channel_templates',data)
        return jsonify(ok=True)

    @app.post('/api/channels',endpoint='channel_create')
    @owner
    def create():
        live();data=validate_create(request.get_json(),context().channels)
        return jsonify(job_id=store.job('channel_create',data))

    @app.post('/api/channels/delete-preview',endpoint='channel_delete_preview')
    @owner
    def preview():
        data=request.get_json()
        if not isinstance(data,dict):raise ValidationError('Oda seçin.')
        try:cid=int(data.get('cid'))
        except (ValueError,TypeError):raise ValidationError('Oda seçin.')
        ctx=context();clans=store.get('managed_clans',{})
        ids=deletion(ctx.channels,cid,clans,protected_channels(ctx))
        token=secrets.token_urlsafe(24);session['channel_delete']=token
        store.put('channel_delete_preview',dict(token=token,cid=cid,ids=sorted(ids),expires=time.time()+120))
        return jsonify(channels=[dict(id=key,name=ctx.channels[key]['channel_name']) for key in sorted(ids)],
                       can_delete_group=str(cid) in clans)

    @app.post('/api/channels/delete',endpoint='channel_delete')
    @owner
    def delete():
        live();preview=store.get('channel_delete_preview',{});token=session.pop('channel_delete','')
        if not token or token!=preview.get('token') or time.time()>preview.get('expires',0):raise ValidationError('Oda silme önizlemesini yenileyin.')
        data=request.get_json() or {};store.put('channel_delete_preview',{})
        return jsonify(job_id=store.job('channel_delete',dict(cid=preview['cid'],preview=preview['ids'],delete_group=data.get('delete_group') is True)))
