import array
import json
import os
import socket
from flask import abort,jsonify,request,send_file
from .registry import ValidationError
from .updates import rpc,SOCKET
from .uploads import completed


def open_download(name):
    descriptors=[]
    try:
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as client:
            client.settimeout(30);client.connect(SOCKET)
            client.sendall(json.dumps(dict(action='server_backup_download',name=name)).encode()+b'\n')
            raw,ancillary,flags,_=client.recvmsg(16384,socket.CMSG_SPACE(array.array('i').itemsize),getattr(socket,'MSG_CMSG_CLOEXEC',0))
            for level,kind,value in ancillary:
                if level==socket.SOL_SOCKET and kind==socket.SCM_RIGHTS:
                    result=array.array('i');result.frombytes(value[:len(value)-len(value)%result.itemsize]);descriptors.extend(result)
            if flags&getattr(socket,'MSG_CTRUNC',0):raise ValueError()
            while b'\n' not in raw:
                part=client.recv(4096)
                if not part or len(raw)+len(part)>16384:raise ValueError()
                raw+=part
            reply=json.loads(raw)
            if not reply.get('ok') or len(descriptors)!=1:raise ValueError()
        descriptor=descriptors.pop();return os.fdopen(descriptor,'rb'),reply['result']
    except (OSError,ValueError,KeyError):
        for descriptor in descriptors:os.close(descriptor)
        raise ValidationError('Yedek indirilemedi. Yedek listesini yenileyip tekrar deneyin.') from None


def register(app,owner,engine,store):
    def live():
        if engine.demo:raise ValidationError('Önizleme TeamSpeak yedeği almaz veya geri yüklemez.')

    @app.get('/api/server-backups',endpoint='server_backup_status')
    @owner
    def status():
        if engine.demo:return jsonify(available=True,enabled=True,running=False,phase='demo',root='/home/ts3',
                                      directory='/home/ts3/yedek',retention=2,interval_days=7,backups=[],message='Önizleme: gerçek sunucu işlemi yapılmaz.')
        return jsonify(rpc('server_backup_status'))

    @app.put('/api/server-backups/settings',endpoint='server_backup_settings')
    @owner
    def settings():
        live();data=request.get_json()
        if not isinstance(data,dict) or not isinstance(data.get('enabled'),bool):raise ValidationError('Açık veya kapalı seçin.')
        result=rpc('server_backup_settings',enabled=data['enabled']);store.log('backup_settings','Otomatik TS3 yedeği ayarı değişti.',enabled=data['enabled'])
        return jsonify(result)

    @app.post('/api/server-backups',endpoint='server_backup_create')
    @owner
    def create():
        live();result=rpc('server_backup_create');store.log('server_backup','Tam TeamSpeak yedeği istendi.');return jsonify(result)

    @app.post('/api/server-backups/restore',endpoint='server_backup_restore')
    @owner
    def restore():
        live();data=request.get_json()
        if not isinstance(data,dict) or data.get('confirm') is not True:raise ValidationError('Geri yükleme onayı gerekli.')
        if data.get('ticket'):
            completed(data['ticket'],'ts3-backup');result=rpc('server_backup_restore',ticket=data['ticket'])
        else:result=rpc('server_backup_restore',name=data.get('name'))
        store.log('server_restore','TeamSpeak yedeği geri yükleme onayı verildi.')
        return jsonify(result)

    @app.get('/api/server-backups/download/<name>',endpoint='server_backup_download')
    @owner
    def download(name):
        live();stream,info=open_download(name)
        response=send_file(stream,mimetype='application/gzip',download_name=info['name'],as_attachment=True,conditional=False)
        response.content_length=info['size'];response.call_on_close(stream.close)
        return response
