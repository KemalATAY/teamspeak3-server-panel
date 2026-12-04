#!/usr/bin/env python3
"""Root-owned local updater. Only signed packages and fixed service actions are accepted."""
import importlib.util
import array
import json
import os
from pathlib import Path
import re
import shutil
import socket
import stat
import struct
import subprocess
import sys
import threading
import time
try:
    from package_verify import inspect_package, PackageError, MAX_ZIP, version_tuple
except ImportError:
    from ts3panel.update_package import inspect_package, PackageError, MAX_ZIP, version_tuple

ROOT=Path('/opt/ts3-panel')
PRIVATE=Path('/var/lib/ts3-panel-updater')
UPLOADS=Path('/var/lib/ts3-panel/updates/uploads')
PUBLIC_KEY=Path('/etc/ts3-panel/update-public.pem')
CONFIG=Path('/etc/ts3-panel/config.json')
SOCKET=Path('/run/ts3-panel-updater/control.sock')
BACKUPS=Path('/var/backups/ts3-panel')


def read(path,default=None):
    try:return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError,ValueError):return default


def atomic(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    temporary=path.with_suffix('.new')
    with open(temporary,'w',encoding='utf-8') as stream:
        os.chmod(temporary,0o600)
        json.dump(value,stream,ensure_ascii=False)
        stream.flush();os.fsync(stream.fileno())
    os.replace(temporary,path)


class Controller:
    def __init__(self):
        self.lock=threading.RLock()
        self.busy=False
        self.server_backups=None
        self.state=read(PRIVATE/'status.json',dict(phase='idle',message='Güncelleme sistemi hazır.',logs=[]))

    def current(self):
        return (ROOT/'current/VERSION').read_text(encoding='ascii').strip()

    def mark(self,**values):
        with self.lock:
            self.state.update(values,updated=time.time())
            atomic(PRIVATE/'status.json',self.state)

    def rollback_backup(self):
        for folder in sorted(BACKUPS.glob('*'),reverse=True):
            info=read(folder/'backup.json',{})
            if not info.get('previous'):continue
            previous=Path(info['previous']).resolve()
            if previous.parent!=(ROOT/'releases').resolve() or not (previous/'VERSION').is_file():continue
            try:
                if version_tuple((previous/'VERSION').read_text().strip())>=(1,1,0):return folder
            except PackageError:continue
        return None

    def status(self):
        with self.lock:
            return dict(self.state,available=True,running=self.busy,current_version=self.current(),
                        can_rollback=self.rollback_backup() is not None)

    def copy_upload(self,ticket,destination,filename='package.zip',maximum=MAX_ZIP):
        # Walk every directory with O_NOFOLLOW; a compromised web process cannot make root read arbitrary paths.
        flags=os.O_RDONLY|getattr(os,'O_DIRECTORY',0)|getattr(os,'O_NOFOLLOW',0)
        parent=os.open('/',flags)
        try:
            for part in (*UPLOADS.parts[1:],ticket):
                child=os.open(part,flags,dir_fd=parent)
                os.close(parent);parent=child
            descriptor=os.open(filename,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0),dir_fd=parent)
            with os.fdopen(descriptor,'rb') as source,open(destination,'xb') as target:
                import pwd
                info=os.fstat(source.fileno())
                if (not stat.S_ISREG(info.st_mode) or not 0<info.st_size<=maximum or info.st_nlink!=1
                        or info.st_uid!=pwd.getpwnam('ts3panel').pw_uid):
                    raise PackageError('Yüklenen dosya geçersiz veya çok büyük.')
                copied=0
                while chunk:=source.read(1024*1024):
                    copied+=len(chunk)
                    if copied>maximum:raise PackageError('Dosya boyutu sınırı aşıldı.')
                    target.write(chunk)
                target.flush();os.fsync(target.fileno())
            if filename=='blob':
                # Use the same opened directory; never follow a replaced upload path.
                os.unlink(filename,dir_fd=parent)
        finally:
            os.close(parent)

    def inspect(self,ticket):
        if not isinstance(ticket,str) or not re.fullmatch('[0-9a-f]{32}',ticket):
            raise PackageError('Yükleme numarası geçersiz.')
        with self.lock:
            if self.busy:raise PackageError('Bir güncelleme zaten sürüyor.')
            folder=PRIVATE/'staged'/ticket
            metadata=read(folder/'prepared.json')
            if not metadata:
                if folder.exists():raise PackageError('Bu yükleme tamamlanamadı; paketi yeniden yükleyin.')
                staged=PRIVATE/'staged'
                staged.mkdir(parents=True,exist_ok=True,mode=0o700)
                for old in staged.iterdir():
                    if old.is_dir() and not old.is_symlink() and re.fullmatch('[0-9a-f]{32}',old.name) and time.time()-old.stat().st_mtime>172800:
                        if old.resolve().parent==staged.resolve():shutil.rmtree(old)
                if sum(p.stat().st_size for p in staged.rglob('*') if p.is_file())>MAX_ZIP*5:
                    raise PackageError('Güncelleme hazırlık alanı dolu; eski hazırlıkların temizlenmesi bekleniyor.')
                folder.mkdir(mode=0o700,parents=True)
                try:
                    self.copy_upload(ticket,folder/'package.zip')
                    metadata=inspect_package(folder/'package.zip',PUBLIC_KEY,folder/'source')
                except Exception:
                    if folder.resolve().parent==staged.resolve():shutil.rmtree(folder)
                    raise
                atomic(folder/'prepared.json',metadata)
            current=self.current()
            if version_tuple(metadata['version'])<=version_tuple(current):
                raise PackageError('Paket kurulu sürümden daha yeni olmalı. Kurulu sürüm: '+current)
            configured=read(CONFIG,{})
            installed=configured.get('installed_permissions',{})
            missing=[name for name,value in metadata['permissions'].items() if
                     (installed.get(name)!=-1 if value==-1 else installed.get(name,-1)<value)]
            return dict(metadata,ticket=ticket,current_version=current,missing_permissions=missing,
                        can_apply=not missing and not metadata['audio_files'])

    def launch(self,action,ticket=None):
        with self.lock:
            if self.busy:raise PackageError('Bir güncelleme zaten sürüyor.')
            if self.server_backups and self.server_backups.busy:raise PackageError('Önce TeamSpeak yedek işleminin tamamlanmasını bekleyin.')
            if action=='apply':
                metadata=self.inspect(ticket)
                if metadata['missing_permissions']:
                    raise PackageError('Bu paket yeni TeamSpeak yetkileri gerektiriyor; onar.sh ile yönetici doğrulaması yapılmalı.')
                if metadata['audio_files']:
                    raise PackageError('Panel için küçük güncelleme paketini yükleyin. Ses motoru kurulumu ayrı yapılır.')
                command=[sys.executable,'-B',str(PRIVATE/'staged'/ticket/'source/install.py'),'update','--non-interactive','--from-panel']
                target=metadata['version']
            else:
                backup=self.rollback_backup()
                if backup is None:raise PackageError('Panelden dönülebilecek bir önceki sürüm bulunamadı.')
                command=None;target='Önceki sürüm'
            self.busy=True
            self.mark(phase='applying' if action=='apply' else 'rollback',message='Yedek alınıyor ve sürüm hazırlanıyor.',
                      logs=[],started=time.time(),previous=str((ROOT/'current').resolve()),target_version=target,
                      rollback_backup=str(backup) if action!='apply' else None)
            threading.Thread(target=self.run_job,args=(action,command,backup if action!='apply' else None),daemon=True).start()
            return dict(accepted=True)

    def installer(self):
        spec=importlib.util.spec_from_file_location('trusted_installer',Path(__file__).with_name('trusted_install.py'))
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        return module

    def run_job(self,action,command,backup):
        try:
            if action=='rollback':
                self.installer().restore(backup)
            else:
                with subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                                      text=True,encoding='utf-8',errors='replace',cwd=str(PRIVATE)) as process:
                    for line in process.stdout:
                        with self.lock:
                            logs=(self.state.get('logs',[])+[line.strip()[:600]])[-35:]
                            self.mark(logs=logs)
                    if process.wait():raise PackageError('Güncelleme tamamlanamadı. Önceki sürümün durumu kayıtlarda gösteriliyor.')
            self.mark(phase='success',message='Güncelleme tamamlandı.' if action=='apply' else 'Önceki sürüme dönüldü.')
        except Exception as error:
            self.mark(phase='failed',message=str(error)[:600])
        finally:
            with self.lock:self.busy=False
        # Replacement helper files are installed while this process is still serving the current operation.
        if action=='apply' and self.state.get('phase')=='success':
            subprocess.run(['systemctl','--no-block','restart','ts3-panel-updater.service'],check=False)

    def recover(self):
        if self.state.get('phase') not in ('applying','rollback'):return
        previous=self.state.get('previous')
        candidates=[]
        if self.state.get('phase')=='rollback' and self.state.get('rollback_backup'):
            chosen=Path(self.state['rollback_backup']).resolve()
            if chosen.parent==BACKUPS.resolve() and (chosen/'backup.json').is_file():candidates.append(chosen)
        for folder in BACKUPS.glob('*'):
            info=read(folder/'backup.json',{})
            if info.get('previous')==previous and folder.stat().st_mtime>=self.state.get('started',0):
                candidates.append(folder)
        try:
            if candidates:self.installer().restore(sorted(candidates)[-1])
            else:subprocess.run(['systemctl','start','ts3-panel.service'],check=True)
            self.mark(phase='failed',message='Yarım kalan güncelleme algılandı; önceki sürüm korundu.')
        except Exception:
            self.mark(phase='failed',message='Yarım kalan güncelleme için sunucu kaydını kontrol edin.')

    def backups(self):
        if self.server_backups is None:
            try:from server_backups import ServerBackups
            except ImportError:from ts3panel.server_backups import ServerBackups
            config=read(CONFIG,{})
            self.server_backups=ServerBackups(config.get('ts3_data_root','/opt/teamspeak3-server'),PRIVATE/'server',config.get('clock',{}).get('server_uid',''),
                                             coordinator=self.lock,update_running=lambda:self.busy)
        return self.server_backups

    def handle(self,request):
        action=request.get('action')
        if action=='status':return self.status()
        if action=='inspect':return self.inspect(request.get('ticket'))
        if action=='apply':return self.launch('apply',request.get('ticket'))
        if action=='rollback':return self.launch('rollback')
        if action=='server_backup_status':return self.backups().status()
        if action in ('server_backup_settings','server_backup_create','server_backup_restore'):
            if self.busy:raise PackageError('Panel güncellemesi sürerken TeamSpeak yedek işlemi başlatılamaz.')
            if action=='server_backup_settings':return self.backups().settings(request.get('enabled'))
            if action=='server_backup_create':return self.backups().launch('create')
            ticket=request.get('ticket')
            if ticket is not None:
                if not isinstance(ticket,str) or not re.fullmatch('[0-9a-f]{32}',ticket):raise PackageError('Yükleme numarası geçersiz.')
                def copy():
                    folder=PRIVATE/'server/uploads';folder.mkdir(parents=True,exist_ok=True,mode=0o700)
                    path=folder/(ticket+'-'+str(time.time_ns())+'.tar.gz')
                    try:self.copy_upload(ticket,path,filename='blob',maximum=2*1024**3)
                    except BaseException:path.unlink(missing_ok=True);raise
                    return path
                return self.backups().launch('restore',upload=copy)
            return self.backups().launch('restore',name=request.get('name'))
        raise PackageError('Güncelleme işlemi geçersiz.')


def main():
    if os.name!='posix' or os.geteuid()!=0:raise RuntimeError('Bu yardımcı Linux sistem servisi olarak çalışır.')
    import pwd
    os.umask(0o077)
    uid=pwd.getpwnam('ts3panel').pw_uid
    controller=Controller();controller.recover()
    manager=controller.backups()
    if manager.state.get('restore_pending'):manager.recover()
    threading.Thread(target=manager.scheduler,args=(threading.Event(),lambda:controller.busy),daemon=True,name='ts3-weekly-backup').start()
    if SOCKET.exists():SOCKET.unlink()
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as server:
        server.bind(str(SOCKET));os.chmod(SOCKET,0o660);server.listen(8)
        while True:
            connection,_=server.accept()
            with connection:
                connection.settimeout(20)
                try:
                    _,peer_uid,_=struct.unpack('3i',connection.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
                    if peer_uid not in (0,uid):raise PackageError('Güncelleme erişimi reddedildi.')
                    raw=b''
                    while b'\n' not in raw:
                        chunk=connection.recv(4096)
                        if not chunk or len(raw)+len(chunk)>16000:raise PackageError('Güncelleme isteği geçersiz.')
                        raw+=chunk
                    request=json.loads(raw.split(b'\n',1)[0])
                    if not isinstance(request,dict):raise PackageError('İstek geçersiz.')
                    if request.get('action')=='server_backup_download':
                        path=controller.backups().selected(request.get('name'))
                        descriptor=os.open(path,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0))
                        try:
                            response=json.dumps(dict(ok=True,result=dict(name=path.name,size=os.fstat(descriptor).st_size))).encode()+b'\n'
                            connection.sendmsg([response],[(socket.SOL_SOCKET,socket.SCM_RIGHTS,array.array('i',[descriptor]))])
                        finally:os.close(descriptor)
                        continue
                    result=controller.handle(request)
                    response=dict(ok=True,result=result)
                except Exception as error:
                    response=dict(ok=False,error=str(error)[:600])
                try:connection.sendall(json.dumps(response,ensure_ascii=False).encode()+b'\n')
                except OSError:pass


if __name__=='__main__':main()
