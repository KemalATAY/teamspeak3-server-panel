"""Root-side, bounded TS3 backups. Never write a running SQLite database as raw bytes."""
import datetime as dt
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import shutil
import sqlite3
import stat
import subprocess
import tarfile
import threading
import time

MAX_TOTAL = 8*1024**3
EXCLUDED = {'yedek','logs','crashdumps','__pycache__'}
NAME = re.compile(r'ts3-\d{8}-\d{6}-[0-9a-f]{8}\.tar\.gz')
DATA_FILES = {'ts3server.sqlitedb','query_ip_whitelist.txt','query_ip_blacklist.txt'}
RESTORE_NODES = DATA_FILES|{'files','ts3server.sqlitedb-wal','ts3server.sqlitedb-shm'}


def read_json(path, default=None):
    try:return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError,ValueError):return default


def atomic_json(path, value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    temporary=path.with_name(path.name+'.new')
    with open(temporary,'w',encoding='utf-8') as stream:
        os.chmod(temporary,0o600);json.dump(value,stream,ensure_ascii=False)
        stream.flush();os.fsync(stream.fileno())
    os.replace(temporary,path)


class HashingReader:
    def __init__(self, source):self.source,self.hash=source,hashlib.sha256()
    def read(self,size=-1):
        raw=self.source.read(size);self.hash.update(raw);return raw


class ServerBackups:
    def __init__(self, root, private, server_uid='', service='ts3server.service', service_action=None,coordinator=None,update_running=None):
        self.root,self.private=Path(root).resolve(),Path(private).resolve()
        self.folder=self.root/'yedek'
        if self.root==Path(self.root.anchor) or len(self.root.parts)<3:
            raise ValueError('TeamSpeak klasörü geçersiz.')
        if not re.fullmatch(r'[A-Za-z0-9_.@-]+\.service',service):raise ValueError('Servis adı geçersiz.')
        self.uid,self.service=server_uid,service
        self.service_action=service_action or self._service
        self.state=read_json(self.private/'backups.json',dict(enabled=True,created=time.time(),phase='idle',message='Yedekleme hazır.'))
        self.lock=coordinator or threading.RLock();self.busy=False;self.update_running=update_running or (lambda:False)
        if not (self.private/'backups.json').exists():self.mark()
        self.cleanup_interrupted()

    def cleanup_interrupted(self):
        # A service restart ends its worker threads. Only our precisely named
        # incomplete archives/snapshots are disposable; rollback data is retained.
        if self.folder.is_dir() and not self.folder.is_symlink():
            for path in self.folder.glob('ts3-*.tar.gz.partial'):
                if NAME.fullmatch(path.name.removesuffix('.partial')) and path.is_file() and not path.is_symlink():path.unlink()
        if self.private.is_dir():
            for path in self.private.glob('database-*.sqlite'):
                if re.fullmatch(r'database-[0-9a-f]{16}\.sqlite',path.name) and not path.is_symlink():path.unlink(missing_ok=True)
        if not self.state.get('restore_pending') and self.state.get('phase') in ('backup','validating','restoring'):
            self.mark(phase='failed',message='Yarım kalan işlem durduruldu. Tamamlanmış yedekler korundu.')

    def _service(self, action):
        subprocess.run(['systemctl',action,self.service],check=True,timeout=90,
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)

    def mark(self, **values):
        with self.lock:
            self.state.update(values,updated=time.time());atomic_json(self.private/'backups.json',self.state)

    def ready(self):
        return self.root.is_dir() and not self.folder.is_symlink() and (self.root/'ts3server.sqlitedb').is_file()

    def entries(self):
        result=[]
        if self.folder.is_dir() and not self.folder.is_symlink():
            for path in self.folder.glob('ts3-*.tar.gz'):
                if not NAME.fullmatch(path.name) or path.is_symlink():continue
                info=read_json(path.with_name(path.name+'.json'),{})
                if info.get('format')=='aka-ts3-full' and info.get('complete') and path.stat().st_size==info.get('size'):
                    result.append(dict(name=path.name,created=info['created'],size=info['size']))
        return sorted(result,key=lambda row:row['created'],reverse=True)

    def status(self):
        return dict(self.state,available=self.ready(),running=self.busy,root=str(self.root),directory=str(self.folder),
                    interval_days=7,retention=2,backups=self.entries(),
                    next_at=self.due_at())

    def due_at(self):
        return self.state['last_success']+7*86400 if self.state.get('last_success') else self.state.get('created',time.time())

    def settings(self, enabled):
        if not isinstance(enabled,bool):raise ValueError('Açık veya kapalı seçin.')
        self.mark(enabled=enabled)
        return self.status()

    def rotate(self):
        for entry in self.entries()[2:]:
            path=self.folder/entry['name']
            if path.resolve().parent!=self.folder.resolve() or path.is_symlink():raise ValueError('Yedek yolu geçersiz.')
            path.unlink();path.with_name(path.name+'.json').unlink(missing_ok=True)

    def create(self):
        if not self.ready():raise ValueError('TS3 SQLite veritabanı bulunamadı. Yedekleme konumunu kontrol edin.')
        self.folder.mkdir(mode=0o700,exist_ok=True)
        if shutil.disk_usage(self.folder).free<64*1024**2:raise ValueError('Yedek için yeterli boş alan yok.')
        moment=time.time();tag=dt.datetime.fromtimestamp(moment,dt.timezone(dt.timedelta(hours=3))).strftime('%Y%m%d-%H%M%S')
        target=self.folder/f'ts3-{tag}-{secrets.token_hex(4)}.tar.gz'
        partial=target.with_name(target.name+'.partial')
        snapshot=self.private/('database-'+secrets.token_hex(8)+'.sqlite')
        self.private.mkdir(parents=True,exist_ok=True,mode=0o700)
        manifest=dict(format='aka-ts3-full',schema=1,created=moment,server_uid=self.uid,files={})
        total=0
        try:
            source=sqlite3.connect((self.root/'ts3server.sqlitedb').as_uri()+'?mode=ro',uri=True,timeout=20)
            destination=sqlite3.connect(snapshot)
            try:source.backup(destination,pages=256,sleep=.01)
            finally:destination.close();source.close()
            with tarfile.open(partial,'w:gz',compresslevel=1) as archive:
                for directory,folders,names in os.walk(self.root,followlinks=False):
                    if Path(directory)==self.root:folders[:]=[name for name in folders if name=='files']
                    folders[:]=sorted(name for name in folders if name not in EXCLUDED and
                                      not name.startswith('.aka-') and not (Path(directory)/name).is_symlink())
                    for name in sorted(names):
                        path=Path(directory)/name;relative=path.relative_to(self.root)
                        if relative.as_posix() not in DATA_FILES and relative.parts[0]!='files':continue
                        if name.endswith(('-wal','-shm','.partial','.pid')) or name.startswith('core.') or path.is_symlink():continue
                        if not path.is_file():continue
                        actual=snapshot if relative.as_posix()=='ts3server.sqlitedb' else path
                        with open(actual,'rb') as stream:
                            info=os.fstat(stream.fileno())
                            if not stat.S_ISREG(info.st_mode):continue
                            total+=info.st_size
                            if total>MAX_TOTAL:raise ValueError('Yedek boyutu 8 GB sınırını aşıyor.')
                            item=tarfile.TarInfo('data/'+relative.as_posix());item.size=info.st_size
                            item.mode=path.stat().st_mode&0o777;item.mtime=info.st_mtime
                            reader=HashingReader(stream);archive.addfile(item,reader)
                            manifest['files'][relative.as_posix()]=dict(size=item.size,sha256=reader.hash.hexdigest(),mode=item.mode)
                import io
                raw=json.dumps(manifest,ensure_ascii=False).encode('utf-8')
                item=tarfile.TarInfo('AKA-BACKUP.json');item.size=len(raw);item.mode=0o600
                archive.addfile(item,io.BytesIO(raw))
            os.chmod(partial,0o600);os.replace(partial,target)
            atomic_json(target.with_name(target.name+'.json'),dict(format='aka-ts3-full',complete=True,created=moment,size=target.stat().st_size))
            self.mark(last_success=moment,last_backup=target.name)
            self.rotate()
            return target
        except BaseException:
            partial.unlink(missing_ok=True)
            if target.exists() and not target.with_name(target.name+'.json').exists():target.unlink()
            raise
        finally:snapshot.unlink(missing_ok=True)

    def selected(self, name):
        if not isinstance(name,str) or not NAME.fullmatch(name) or name not in {row['name'] for row in self.entries()}:
            raise ValueError('Yedek bulunamadı.')
        path=self.folder/name
        if path.is_symlink() or path.resolve().parent!=self.folder.resolve():raise ValueError('Yedek yolu geçersiz.')
        return path

    def unpack(self, archive_path):
        if not self.ready():raise ValueError('TeamSpeak klasörü bulunamadı.')
        self.folder.mkdir(exist_ok=True,mode=0o700)
        stage=self.folder/('restore-'+secrets.token_hex(16));stage.mkdir(mode=0o700)
        hashes={};manifest=None;total=0
        try:
            with tarfile.open(archive_path,'r|gz') as archive:
                for member in archive:
                    if not member.isfile() or len(hashes)>200000:raise ValueError('Yedek yalnızca normal dosyalar içermeli.')
                    name=PurePosixPath(member.name)
                    if name.is_absolute() or '..' in name.parts or '\\' in member.name or str(name)!=member.name:
                        raise ValueError('Yedek dosya yolu geçersiz.')
                    if member.name=='AKA-BACKUP.json':
                        if manifest is not None or member.size>32*1024**2:raise ValueError('Yedek bildirimi geçersiz.')
                        manifest=json.load(archive.extractfile(member));continue
                    if len(name.parts)<2 or name.parts[0]!='data' or name.parts[1] in EXCLUDED or name.parts[1].startswith('.aka-'):
                        raise ValueError('Yedekte beklenmeyen dosya var.')
                    relative=PurePosixPath(*name.parts[1:]).as_posix()
                    if relative not in DATA_FILES and name.parts[1]!='files':raise ValueError('Yedekte TS3 veri alanı dışında bir dosya var.')
                    if relative in hashes:raise ValueError('Yedekte tekrarlanan dosya var.')
                    total+=member.size
                    if total>MAX_TOTAL or shutil.disk_usage(self.folder).free<member.size+64*1024**2:
                        raise ValueError('Geri yüklemek için yeterli boş alan yok veya yedek çok büyük.')
                    path=stage.joinpath(*name.parts);path.parent.mkdir(parents=True,exist_ok=True)
                    digest=hashlib.sha256()
                    with archive.extractfile(member) as source,open(path,'xb') as target:
                        while raw:=source.read(256*1024):target.write(raw);digest.update(raw)
                    hashes[relative]=dict(size=member.size,sha256=digest.hexdigest(),mode=member.mode&0o777)
            if (not isinstance(manifest,dict) or manifest.get('format')!='aka-ts3-full' or manifest.get('schema')!=1
                    or manifest.get('files')!=hashes or 'ts3server.sqlitedb' not in hashes):
                raise ValueError('Yedek bildirimi veya dosya bütünlüğü geçersiz.')
            if self.uid and manifest.get('server_uid')!=self.uid:raise ValueError('Bu yedek başka TeamSpeak sunucusuna ait.')
            database=sqlite3.connect((stage/'data/ts3server.sqlitedb').as_uri()+'?mode=ro',uri=True)
            try:
                if database.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError('Yedek veritabanı bozuk.')
            finally:database.close()
            return stage,hashes
        except BaseException:
            shutil.rmtree(stage);raise

    def _node(self, folder, name):
        if not isinstance(name,str) or name in ('','.','..') or '/' in name or '\\' in name:
            raise ValueError('Geri yükleme dosyası geçersiz.')
        target=folder/name
        if target.is_symlink():raise ValueError('Geri yükleme sembolik bağlantı içermemeli.')
        return target

    def recover(self):
        pending=self.state.get('restore_pending')
        if not pending:return
        rollback=self.folder/pending['rollback']
        if not re.fullmatch('rollback-[0-9a-f]{32}',rollback.name) or rollback.is_symlink():
            raise ValueError('Kurtarma klasörü geçersiz.')
        self.service_action('stop')
        for name in pending.get('new',[]):
            path=self._node(self.root,name)
            if path.is_dir():shutil.rmtree(path)
            else:path.unlink(missing_ok=True)
            pending['new']=[value for value in pending['new'] if value!=name];self.mark(restore_pending=pending)
        for name in pending.get('old',[]):
            saved=self._node(rollback,name)
            if saved.exists():os.replace(saved,self._node(self.root,name))
        self.service_action('start')
        self.mark(restore_pending=None,phase='failed',message='Yarım kalan geri yükleme geri alındı; önceki TeamSpeak verileri korundu.')
        if rollback.exists():shutil.rmtree(rollback)
        stage=self.folder/pending['stage']
        if re.fullmatch('restore-[0-9a-f]{32}',stage.name) and stage.is_dir() and not stage.is_symlink():shutil.rmtree(stage)

    def restore(self, archive_path):
        stage,files=self.unpack(archive_path)
        rollback=self.folder/('rollback-'+secrets.token_hex(16));rollback.mkdir(mode=0o700)
        try:
            self.create()  # A fresh safety backup is completed before stopping or replacing anything.
            owner=(self.root/'ts3server.sqlitedb').stat()
            (stage/'data'/'files').mkdir(exist_ok=True)
            for relative,info in files.items():
                path=stage/'data'/relative;os.chmod(path,info['mode'])
                if hasattr(os,'chown'):os.chown(path,owner.st_uid,owner.st_gid)
            for directory,_,_ in os.walk(stage/'data'):
                os.chmod(directory,0o755)
                if hasattr(os,'chown'):os.chown(directory,owner.st_uid,owner.st_gid)
            pending=dict(stage=stage.name,rollback=rollback.name,old=[],new=[])
            self.mark(restore_pending=pending,phase='restoring',message='TeamSpeak yedeği geri yükleniyor.')
            self.service_action('stop')
            for path in sorted(self.root.iterdir()):
                if path.name not in RESTORE_NODES:continue
                if path.is_symlink():raise ValueError('TeamSpeak kökünde desteklenmeyen sembolik bağlantı var.')
                # Journal intent before rename; recover also tolerates a rename that did not finish.
                pending['old'].append(path.name);self.mark(restore_pending=pending)
                os.replace(path,rollback/path.name)
            for path in sorted((stage/'data').iterdir()):
                pending['new'].append(path.name);self.mark(restore_pending=pending)
                os.replace(path,self.root/path.name)
            self.service_action('start')
            self.mark(restore_pending=None,phase='success',message='TeamSpeak yedeği geri yüklendi.')
        except BaseException:
            if self.state.get('restore_pending'):self.recover()
            raise
        finally:
            if not self.state.get('restore_pending'):
                if stage.exists():shutil.rmtree(stage)
                if rollback.exists():shutil.rmtree(rollback)

    def launch(self, action, name=None, upload=None):
        if action not in ('create','restore'):raise ValueError('Yedek işlemi geçersiz.')
        with self.lock:
            if self.busy:raise ValueError('Bir TeamSpeak yedek işlemi zaten sürüyor.')
            if self.update_running():raise ValueError('Panel güncellemesi sürerken yedek işlemi başlatılamaz.')
            source=(upload if callable(upload) else Path(upload)) if upload is not None else self.selected(name) if action=='restore' else None
            self.busy=True;self.mark(phase='backup' if action=='create' else 'validating',message='TeamSpeak yedek işlemi başlatıldı.')
            threading.Thread(target=self._job,args=(action,source),daemon=True,name='ts3-backup').start()
        return dict(accepted=True)

    def _job(self, action, source):
        try:
            if callable(source):source=source()
            if action=='create':self.create();self.mark(phase='success',message='Tam TeamSpeak yedeği alındı. En yeni iki yedek korunuyor.')
            else:self.restore(source)
        except Exception as error:self.mark(phase='failed',message=str(error)[:600])
        finally:
            with self.lock:self.busy=False
            if source is not None and isinstance(source,Path) and source.parent==self.private/'uploads':
                source.unlink(missing_ok=True)

    def scheduler(self, stop, update_running):
        while not stop.is_set():
            if not self.busy and not update_running() and self.state.get('enabled') and self.ready():
                if time.time()>=self.due_at():
                    # A failed run backs off for an hour, preserving existing backups.
                    if time.time()-self.state.get('last_attempt',0)>=3600:
                        self.mark(last_attempt=time.time())
                        try:self.launch('create')
                        except ValueError:pass
            if stop.wait(60):break
