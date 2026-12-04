"""Authenticated owner endpoints; privileged work is delegated to the local signed updater."""
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import threading
import time
from flask import jsonify, request
from . import VERSION
from .registry import ValidationError
from .update_package import MAX_ZIP

SOCKET='/run/ts3-panel-updater/control.sock'
UPLOADS=Path('/var/lib/ts3-panel/updates/uploads')
CHUNK=128*1024
_lock=threading.Lock()


def rpc(action,**values):
    try:
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as client:
            client.settimeout(30)
            client.connect(SOCKET)
            client.sendall(json.dumps(dict(action=action,**values)).encode()+b'\n')
            raw=b''
            while b'\n' not in raw:
                part=client.recv(8192)
                if not part or len(raw)+len(part)>65536:raise ValueError()
                raw+=part
        response=json.loads(raw.split(b'\n',1)[0])
    except (OSError,ValueError,AttributeError):
        raise ValidationError('Güncelleme servisine ulaşılamadı. İlk panel güncellemesi PuTTY üzerinden tamamlanmalı.') from None
    if not response.get('ok'):
        raise ValidationError(response.get('error','Güncelleme işlemi tamamlanamadı.'))
    return response['result']


def upload_paths(ticket):
    if not re.fullmatch('[0-9a-f]{32}',ticket):raise ValidationError('Yükleme numarası geçersiz.')
    directory=UPLOADS/ticket
    if directory.is_symlink() or directory.resolve().parent!=UPLOADS.resolve():raise ValidationError('Yükleme yolu geçersiz.')
    return directory,directory/'package.zip',directory/'upload.json'


def register_updates(app,owner,engine,store):
    def live():
        if engine.demo:raise ValidationError('Önizleme gerçek güncelleme uygulamaz.')

    @app.get('/api/updates/status')
    @owner
    def status():
        if engine.demo:
            return jsonify(available=False,current_version=VERSION,phase='demo',message='Bu bir önizleme; sunucuda güncelleme uygulanmaz.',can_rollback=False)
        try:return jsonify(rpc('status'))
        except ValidationError as error:
            return jsonify(available=False,current_version=VERSION,phase='unavailable',message=str(error),can_rollback=False)

    @app.post('/api/updates/uploads')
    @owner
    def begin():
        live()
        if rpc('status').get('running'):raise ValidationError('Bir güncelleme zaten sürüyor.')
        data=request.get_json()
        if not isinstance(data,dict) or not isinstance(data.get('size'),int) or isinstance(data['size'],bool) or not 0<data['size']<=MAX_ZIP:
            raise ValidationError('En fazla128 MB boyutunda bir ZIP seçin.')
        if not isinstance(data.get('name'),str) or len(data['name'])>200 or not data['name'].lower().endswith('.zip'):
            raise ValidationError('ZIP biçiminde güncelleme paketi seçin.')
        with _lock:
            UPLOADS.mkdir(parents=True,exist_ok=True,mode=0o700)
            folders=[p for p in UPLOADS.iterdir() if p.is_dir() and not p.is_symlink()]
            for old in folders:
                if re.fullmatch('[0-9a-f]{32}',old.name) and time.time()-old.stat().st_mtime>86400:
                    if old.resolve().parent==UPLOADS.resolve():shutil.rmtree(old)
            if sum((p/'package.zip').stat().st_size for p in UPLOADS.iterdir() if p.is_dir() and (p/'package.zip').is_file())>2*MAX_ZIP:
                raise ValidationError('Bekleyen yükleme alanı dolu; eski yüklemeleri iptal edin.')
            ticket=secrets.token_hex(16)
            directory,package,metadata=upload_paths(ticket)
            directory.mkdir(mode=0o700)
            package.touch(mode=0o600)
            metadata.write_text(json.dumps(dict(size=data['size'],received=0)),encoding='utf-8')
        return jsonify(ticket=ticket,chunk_size=CHUNK)

    @app.put('/api/updates/uploads/<ticket>/chunk')
    @owner
    def chunk(ticket):
        live()
        directory,package,metadata=upload_paths(ticket)
        try:offset=int(request.headers.get('X-Upload-Offset','-1'))
        except ValueError:raise ValidationError('Yükleme sırası geçersiz.')
        raw=request.get_data(cache=False)
        if not 0<len(raw)<=CHUNK:raise ValidationError('Yükleme parçası boyutu geçersiz.')
        with _lock:
            try:state=json.loads(metadata.read_text(encoding='utf-8'))
            except (OSError,ValueError):raise ValidationError('Yükleme bulunamadı; yeniden başlayın.')
            if offset!=state['received'] or offset+len(raw)>state['size'] or package.is_symlink():
                raise ValidationError('Yükleme sırası uyuşmuyor; paketi yeniden seçin.')
            with open(package,'ab') as target:target.write(raw)
            state['received']+=len(raw)
            metadata.write_text(json.dumps(state),encoding='utf-8')
        return jsonify(received=state['received'])

    @app.post('/api/updates/uploads/<ticket>/finish')
    @owner
    def finish(ticket):
        live()
        _,package,metadata=upload_paths(ticket)
        try:state=json.loads(metadata.read_text(encoding='utf-8'))
        except (OSError,ValueError):raise ValidationError('Yükleme bulunamadı.')
        if state['received']!=state['size']:raise ValidationError('Paket yüklemesi tamamlanmadı.')
        result=rpc('inspect',ticket=ticket)
        # The helper keeps its own immutable copy; don't retain duplicate uploads in the web account.
        if package.is_file() and not package.is_symlink():package.unlink()
        return jsonify(result)

    @app.delete('/api/updates/uploads/<ticket>')
    @owner
    def cancel(ticket):
        live()
        directory,_,_=upload_paths(ticket)
        if directory.exists():shutil.rmtree(directory)
        return jsonify(ok=True)

    @app.post('/api/updates/apply')
    @owner
    def apply():
        live()
        data=request.get_json()
        if not isinstance(data,dict) or not isinstance(data.get('ticket'),str):raise ValidationError('Önce güncelleme paketi yükleyin.')
        result=rpc('apply',ticket=data['ticket'])
        store.log('update_request','Panelden sürüm güncellemesi başlatıldı.')
        return jsonify(result)

    @app.post('/api/updates/rollback')
    @owner
    def rollback():
        live()
        result=rpc('rollback')
        store.log('update_request','Panelden önceki sürüme dönüş başlatıldı.')
        return jsonify(result)
