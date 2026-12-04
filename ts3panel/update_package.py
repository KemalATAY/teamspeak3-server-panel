"""Verify signed, flat update archives before extracting or executing any payload."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import tempfile
import zipfile

MAX_ZIP = 128 * 1024 * 1024
MAX_EXTRACTED = 512 * 1024 * 1024
MAX_MANIFEST = 512 * 1024
REQUIRED = {'app.py','install.py','requirements.txt','permissions.json','VERSION','ts3-panel.service'}


class PackageError(ValueError):
    pass


def version_tuple(value):
    if not isinstance(value,str) or not re.fullmatch(r'\d{1,5}\.\d{1,5}\.\d{1,5}',value):
        raise PackageError('Sürüm numarası geçersiz.')
    return tuple(map(int,value.split('.')))


def safe_name(name):
    path=PurePosixPath(name)
    if (not name or not path.parts or path.is_absolute() or '..' in path.parts or '\\' in name or ':' in name
            or str(path)!=name or any(part in ('.deps','.preview','.venv','__pycache__') for part in path.parts)):
        raise PackageError('Paketin dosya yolu geçersiz.')
    return path


def verify_signature(manifest,signature,public_key):
    if len(signature)!=64:
        raise PackageError('Güncelleme imzası geçersiz.')
    try:
        from cryptography.hazmat.primitives.serialization import load_pem_public_key
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        from cryptography.exceptions import InvalidSignature
    except ImportError:
        pass
    else:
        try:
            key=load_pem_public_key(Path(public_key).read_bytes())
            if not isinstance(key,Ed25519PublicKey):raise ValueError()
            key.verify(signature,manifest)
            return
        except (ValueError,InvalidSignature):
            raise PackageError('Bu paketin imzası doğrulanamadı. Güncelleme uygulanmadı.') from None
    openssl=shutil.which('openssl')
    if not openssl:
        raise PackageError('İmza doğrulayıcı hazır değil; ilk kurulum tamamlanmalı.')
    with tempfile.TemporaryDirectory(prefix='aka-signature-') as temporary:
        directory=Path(temporary)
        (directory/'manifest').write_bytes(manifest)
        (directory/'signature').write_bytes(signature)
        result=subprocess.run([openssl,'pkeyutl','-verify','-pubin','-inkey',str(public_key),'-rawin',
                               '-in',str(directory/'manifest'),'-sigfile',str(directory/'signature')],
                              stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=15)
    if result.returncode:
        raise PackageError('Bu paketin imzası doğrulanamadı. Güncelleme uygulanmadı.')


def inspect_package(archive_path,public_key,destination=None,signature_verifier=None):
    archive_path=Path(archive_path)
    if not 0<archive_path.stat().st_size<=MAX_ZIP:
        raise PackageError('Güncelleme paketi en fazla128 MB olabilir.')
    try:
        with zipfile.ZipFile(archive_path) as archive:
            entries=archive.infolist()
            if len(entries)>2500:
                raise PackageError('Pakette çok fazla dosya var.')
            names=[entry.filename for entry in entries]
            if len(names)!=len(set(names)):
                raise PackageError('Pakette yinelenen dosya var.')
            if not {'manifest.json','manifest.sig'}<=set(names):
                raise PackageError('İmzalı güncelleme paketi seçin. Dosyalar ZIP içinde doğrudan bulunmalı.')
            if sum(e.file_size for e in entries)>MAX_EXTRACTED:
                raise PackageError('Açılmış paket boyutu sınırı aşıyor.')
            for entry in entries:
                safe_name(entry.filename)
                mode=(entry.external_attr>>16)&0o170000
                if entry.is_dir() or mode==stat.S_IFLNK or mode not in (0,stat.S_IFREG) or entry.flag_bits&1:
                    raise PackageError('Paket yalnızca normal dosyalar içerebilir.')
            if archive.getinfo('manifest.json').file_size>MAX_MANIFEST:
                raise PackageError('Sürüm bildirimi çok büyük.')
            if archive.getinfo('manifest.sig').file_size!=64:
                raise PackageError('Güncelleme imzası geçersiz.')
            raw=archive.read('manifest.json')
            (signature_verifier or verify_signature)(raw,archive.read('manifest.sig'),public_key)
            manifest=json.loads(raw)
            if manifest.get('schema')!=1 or not isinstance(manifest.get('files'),dict):
                raise PackageError('Sürüm bildirimi geçersiz.')
            version_tuple(manifest.get('version'))
            files=manifest['files']
            if not REQUIRED<=files.keys() or set(names)!=files.keys()|{'manifest.json','manifest.sig'}:
                raise PackageError('Paketin dosya listesi eksik veya değiştirilmiş.')
            for name,digest in files.items():
                safe_name(name)
                if not isinstance(digest,str) or not re.fullmatch('[0-9a-f]{64}',digest):
                    raise PackageError('Dosya özeti geçersiz.')
                checksum=hashlib.sha256()
                with archive.open(name) as stream:
                    while chunk:=stream.read(1024*1024):
                        checksum.update(chunk)
                if checksum.hexdigest()!=digest:
                    raise PackageError('Paket dosyası değiştirilmiş: '+name)
            if archive.read('VERSION').decode('ascii').strip()!=manifest['version']:
                raise PackageError('Paketin sürüm numaraları uyuşmuyor.')
            permissions=json.loads(archive.read('permissions.json'))
            if not isinstance(permissions,dict) or any(not isinstance(k,str) or not isinstance(v,int) or isinstance(v,bool) for k,v in permissions.items()):
                raise PackageError('Güncelleme izin listesi geçersiz.')
            if destination is not None:
                destination=Path(destination)
                if destination.exists():
                    raise PackageError('Güncelleme hazırlık klasörü zaten kullanılıyor.')
                destination.mkdir(mode=0o700,parents=True)
                for name in names:
                    path=destination.joinpath(*PurePosixPath(name).parts)
                    path.parent.mkdir(parents=True,exist_ok=True)
                    with archive.open(name) as source,open(path,'xb') as target:
                        shutil.copyfileobj(source,target,1024*1024)
                    path.chmod(0o600)
            return dict(version=manifest['version'],notes=str(manifest.get('release_notes',''))[:5000],
                        files=len(files),permissions=permissions,audio_files=any(n.startswith('audio/') for n in files))
    except (zipfile.BadZipFile,KeyError,UnicodeError,json.JSONDecodeError,RuntimeError) as error:
        raise PackageError('Güncelleme arşivi okunamadı veya geçersiz.') from error
