"""Normalize a host banner once on upload; keep the previous image until TS3 accepts the replacement."""
import json
from pathlib import Path
import re
import secrets
import warnings
from urllib.parse import urlsplit
from flask import abort,jsonify,request,send_file
from .registry import ValidationError
from .uploads import completed

PATTERN=re.compile('[0-9a-f]{40}\\.(png|gif)')


def normalize(source,directory):
    from PIL import Image,ImageOps
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True,mode=0o700)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error',Image.DecompressionBombWarning)
            with Image.open(source) as image:
                if image.format not in ('PNG','JPEG','WEBP','GIF'):raise ValueError()
                if image.width*image.height>20_000_000:raise ValidationError('Görsel en fazla 20 megapiksel olabilir.')
                count=getattr(image,'n_frames',1)
                if count*image.width*image.height>80_000_000 or count>200:
                    raise ValidationError('Animasyon çok büyük. Daha kısa veya daha küçük bir GIF seçin.')
                stride=max(1,(count+59)//60);frames=[];durations=[]
                for index in range(0,count,stride):
                    image.seek(index)
                    frame=ImageOps.exif_transpose(image.copy()).convert('RGBA')
                    frame=ImageOps.contain(frame,(921,236),Image.Resampling.LANCZOS)
                    canvas=Image.new('RGBA',(921,236),(0,0,0,0))
                    canvas.alpha_composite(frame,((921-frame.width)//2,(236-frame.height)//2))
                    frames.append(canvas);durations.append(max(40,min(2000,int(image.info.get('duration',100))))*stride)
                animated=len(frames)>1;suffix='.gif' if animated else '.png'
                path=directory/(secrets.token_hex(20)+suffix)
                if animated:frames[0].save(path,format='GIF',save_all=True,append_images=frames[1:],duration=durations,loop=0,disposal=2)
                else:frames[0].save(path,format='PNG',compress_level=6)
                if path.stat().st_size>16*1024**2:path.unlink();raise ValidationError('Düzenlenmiş banner çok büyük.')
                return dict(name=path.name,width=921,height=236,size=path.stat().st_size,animated=animated)
    except ValidationError:raise
    except (OSError,ValueError,Image.DecompressionBombError,Image.DecompressionBombWarning) as error:
        raise ValidationError('Geçerli PNG, JPG, WebP veya GIF görseli seçin.') from error


def apply_banner(ctx, payload):
    from .entry_banners import LOCK
    with LOCK:
        return _apply_banner(ctx, payload)


def _apply_banner(ctx,payload):
    folder=ctx.store.path.parent/'banners';name=payload.get('name')
    if not isinstance(name,str) or not PATTERN.fullmatch(name):raise ValidationError('Banner dosyası geçersiz.')
    path=folder/name
    if path.is_symlink() or not path.is_file():raise ValidationError('Banner dosyası bulunamadı.')
    old=ctx.store.get('host_banner',{})
    from .entry_banners import REFRESH_SECONDS, RUN, rules, show
    run = ctx.store.get(RUN, {})
    configured = bool(rules(ctx.store))
    target = dict(url=payload['url'], mode=2, interval=REFRESH_SECONDS if configured else 300)
    try:
        if run.get('active'):
            run['active']['base'] = target
        else:
            show(ctx.query, **target)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    with ctx.store.connect() as db:
        values = {'host_banner': payload, 'entry_banner_idle': dict(target, interval=300) if configured else {}}
        if run.get('active'):
            values[RUN] = run
        for key, value in values.items():
            db.execute('INSERT OR REPLACE INTO state VALUES(?,?)', (key, json.dumps(value)))
    old_name=old.get('name','')
    if old_name!=name and PATTERN.fullmatch(old_name):
        prior=folder/old_name
        if not prior.is_symlink():prior.unlink(missing_ok=True)
    return 'Sunucu bannerı güncellendi. Önceki görsel temizlendi.'


def register(app,owner,engine,store):
    from .entry_banner_web import register as register_entries
    register_entries(app, owner, engine, store)

    @app.get('/assets/banner/<name>',endpoint='banner_image')
    def image(name):
        if not PATTERN.fullmatch(name):abort(404)
        from .entry_banners import active
        import time
        if name == store.get('host_banner', {}).get('name') and not request.args.get('preview'):
            live = active(store)
            if live.get('phase') == 'showing' and time.time() < live['until']:
                name = live['file']
        path=store.path.parent/'banners'/name
        if path.is_symlink() or not path.is_file():abort(404)
        return send_file(path,mimetype='image/gif' if name.endswith('.gif') else 'image/png',max_age=3600)

    @app.get('/api/banner',endpoint='banner_current')
    @owner
    def current():return jsonify(store.get('host_banner',{}))

    @app.delete('/api/banner', endpoint='banner_delete')
    @owner
    def delete():
        if engine.demo:
            raise ValidationError('Önizlemede sunucu bannerı değişmez.')
        data = request.get_json()
        if not isinstance(data, dict) or not data.get('name') or data['name'] != store.get('host_banner', {}).get('name'):
            raise ValidationError('Ana banner değişmiş. Sayfayı yenile.')
        return jsonify(job_id=store.job('banner_delete', {'name':data['name']}))

    @app.post('/api/banner',endpoint='banner_upload')
    @owner
    def upload():
        if engine.demo:raise ValidationError('Önizlemede sunucu bannerı değişmez.')
        data=request.get_json()
        if not isinstance(data,dict):raise ValidationError('Bir banner yükleyin.')
        source,_=completed(data.get('ticket'),'banner')
        result=normalize(source,store.path.parent/'banners');source.unlink(missing_ok=True)
        base=request.host_url.rstrip('/')
        if urlsplit(base).scheme not in ('http','https'):raise ValidationError('Panel adresi geçersiz.')
        result['url']=base+'/assets/banner/'+result['name']
        job=store.job('banner_update',result)
        return jsonify(job_id=job,preview=result['url'],**result)
