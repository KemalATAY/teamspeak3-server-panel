"""Ordered bounded chunks keep large uploads out of request memory."""
import json
from pathlib import Path
import re
import secrets
import shutil
import threading
import time
from flask import jsonify,request
from .registry import ValidationError

CHUNK=128*1024
UPLOADS=Path('/var/lib/ts3-panel/updates/uploads')
LIMITS={'banner':16*1024**2,'ts3-backup':2*1024**3}
lock=threading.RLock()


def paths(ticket):
    if not isinstance(ticket,str) or not re.fullmatch('[0-9a-f]{32}',ticket):raise ValidationError('Yükleme numarası geçersiz.')
    folder=UPLOADS/ticket
    if folder.is_symlink() or folder.resolve().parent!=UPLOADS.resolve():raise ValidationError('Yükleme yolu geçersiz.')
    return folder,folder/'blob',folder/'file.json'


def completed(ticket,kind=None):
    folder,blob,meta=paths(ticket)
    try:state=json.loads(meta.read_text())
    except (OSError,ValueError):raise ValidationError('Yükleme bulunamadı.')
    if blob.is_symlink() or state['received']!=state['size'] or blob.stat().st_size!=state['size'] or (kind and state['kind']!=kind):
        raise ValidationError('Dosya yüklemesi tamamlanmadı veya türü uyuşmuyor.')
    return blob,state


def register(app,owner,engine,store):
    @app.post('/api/files',endpoint='files_begin')
    @owner
    def begin():
        if engine.demo:raise ValidationError('Önizlemede sunucu dosyası yüklenmez.')
        data=request.get_json()
        if not isinstance(data,dict) or data.get('kind') not in LIMITS:raise ValidationError('Dosya türü geçersiz.')
        size=data.get('size')
        if isinstance(size,bool) or not isinstance(size,int) or not 0<size<=LIMITS[data['kind']]:
            raise ValidationError('Dosya boyutu izin verilen sınırın dışında.')
        with lock:
            UPLOADS.mkdir(parents=True,exist_ok=True,mode=0o700)
            used=0
            for old in UPLOADS.iterdir():
                if not old.is_dir() or old.is_symlink() or not re.fullmatch('[0-9a-f]{32}',old.name):continue
                if time.time()-old.stat().st_mtime>86400:shutil.rmtree(old);continue
                if (old/'blob').is_file():used+=(old/'blob').stat().st_size
            if used+size>2*1024**3:raise ValidationError('Yükleme alanı dolu. Bekleyen yüklemeyi tamamlayın veya iptal edin.')
            ticket=secrets.token_hex(16);folder,blob,meta=paths(ticket);folder.mkdir(mode=0o700)
            blob.touch(mode=0o600);meta.write_text(json.dumps(dict(kind=data['kind'],size=size,received=0)))
        return jsonify(ticket=ticket,chunk_size=CHUNK)

    @app.put('/api/files/<ticket>',endpoint='files_chunk')
    @owner
    def chunk(ticket):
        folder,blob,meta=paths(ticket)
        try:offset=int(request.headers.get('X-Upload-Offset','-1'));state=json.loads(meta.read_text())
        except (OSError,ValueError):raise ValidationError('Yükleme bulunamadı veya sırası geçersiz.')
        raw=request.get_data(cache=False)
        with lock:
            state=json.loads(meta.read_text())
            if not 0<len(raw)<=CHUNK or offset!=state['received'] or offset+len(raw)>state['size'] or blob.is_symlink():
                raise ValidationError('Yükleme sırası veya boyutu geçersiz.')
            with open(blob,'ab') as target:target.write(raw)
            state['received']+=len(raw);meta.write_text(json.dumps(state))
        return jsonify(received=state['received'])

    @app.delete('/api/files/<ticket>',endpoint='files_cancel')
    @owner
    def cancel(ticket):
        folder,_,_=paths(ticket)
        with lock:
            if folder.exists():shutil.rmtree(folder)
        return jsonify(ok=True)
