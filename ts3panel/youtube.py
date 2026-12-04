"""Canonical video links and a stateless first-result search for the audio API."""
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import parse_qs,urlsplit
from .audio import AudioError

VIDEO_ID=re.compile(r'[A-Za-z0-9_-]{11}')
HOSTS={'youtube.com','www.youtube.com','m.youtube.com','music.youtube.com','youtube-nocookie.com','www.youtube-nocookie.com','youtu.be','www.youtu.be'}


def video_link(value):
    candidate=value.strip()
    if '://' not in candidate and candidate.split('/',1)[0].lower() in HOSTS:candidate='https://'+candidate
    parsed=urlsplit(candidate)
    if (parsed.hostname or '').lower() not in HOSTS:return None
    if parsed.scheme not in ('http','https') or parsed.username or parsed.password:
        raise AudioError('Gecerli bir YouTube baglantisi girin.')
    segments=[part for part in parsed.path.split('/') if part]
    if parsed.hostname.lower() in ('youtu.be','www.youtu.be'):identifier=segments[0] if segments else ''
    elif segments and segments[0] in ('shorts','embed','live','v'):identifier=segments[1] if len(segments)>1 else ''
    else:identifier=parse_qs(parsed.query).get('v',[''])[0]
    if not VIDEO_ID.fullmatch(identifier):raise AudioError('YouTube video baglantisi eksik veya gecersiz; videonun tam baglantisini yapistirin.')
    return 'https://www.youtube.com/watch?v='+identifier


def first_result(query,executable='/opt/ts3-panel/audio/yt-dlp'):
    if not Path(executable).is_file():raise AudioError('YouTube cozumleyicisi bulunamadi; muzik altyapisini kontrol edin.')
    command=[str(executable),'--ignore-config','--no-cache-dir','--no-warnings','--flat-playlist',
             '--dump-single-json','--playlist-end','1','--socket-timeout','10','--retries','1','--','ytsearch1:'+query]
    try:
        result=subprocess.run(command,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=45)
    except subprocess.TimeoutExpired:raise AudioError('YouTube aramasi zaman asimina ugradi. Tekrar deneyin.') from None
    except OSError:raise AudioError('YouTube arama cozumleyicisi calistirilamadi.') from None
    if result.returncode:
        detail=re.sub(r'https?://\S+','[baglanti]',result.stderr.strip())[-500:]
        raise AudioError('YouTube aramasi tamamlanamadi. '+detail)
    if len(result.stdout)>2000000:raise AudioError('YouTube arama yaniti cok buyuk.')
    try:
        data=json.loads(result.stdout)
        entries=data.get('entries') if isinstance(data,dict) else None
        first=next((entry for entry in entries or [] if isinstance(entry,dict) and VIDEO_ID.fullmatch(str(entry.get('id','')))),None)
        if not first:raise ValueError()
        return 'https://www.youtube.com/watch?v='+first['id']
    except (ValueError,TypeError,KeyError):raise AudioError('YouTube aramasinda calinabilir bir sonuc bulunamadi.') from None
