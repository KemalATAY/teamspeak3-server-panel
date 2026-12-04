"""Small adapter for the separately isolated, headless TS3AudioBot audio engine."""
import json
import re
from pathlib import Path
from urllib.parse import quote, urlsplit
import urllib.error
import urllib.request


class AudioError(ValueError):
    pass


def music_input(value):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 2000:
        raise AudioError('Şarkı adı veya YouTube/radyo bağlantısı yazın.')
    value = value.strip()
    link=re.fullmatch(r'\[url(?:=([^\]]+))?\](.*?)\[/url\]',value,flags=re.I|re.S)
    if link:value=(link.group(1) or link.group(2)).strip()
    if '://' in value:
        return media_url(value)
    if len(value) > 200:
        raise AudioError('Şarkı adı en fazla 200 karakter olabilir.')
    return value


def media_url(value):
    if not isinstance(value, str) or len(value) > 2000:
        raise AudioError('Geçerli bir YouTube veya radyo bağlantısı girin.')
    try:
        parsed = urlsplit(value.strip())
        parsed.port
    except ValueError:
        raise AudioError('Geçerli bir yayın bağlantısı girin.') from None
    if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
        raise AudioError('Yalnızca http/https yayın bağlantıları kullanılabilir.')
    # Music controls must not become a way to fetch server-local files/services.
    import ipaddress
    if parsed.hostname.lower() in ('localhost', 'localhost.localdomain'):
        raise AudioError('Yerel ağ bağlantıları kullanılamaz.')
    try:
        address = ipaddress.ip_address(parsed.hostname)
    except ValueError:
        pass
    else:
        if not address.is_global:
            raise AudioError('Yerel ağ bağlantıları kullanılamaz.')
    return value.strip()


class AudioClient:
    def __init__(self, secret_path='/etc/ts3-panel/music.json'):
        try:
            credentials = json.loads(Path(secret_path).read_text(encoding='utf-8'))
            self.key = credentials['key']
            self.port = int(credentials['port'])
            if not self.key or not 1024 <= self.port <= 65535:
                raise ValueError()
        except (OSError, ValueError, KeyError):
            raise AudioError('Müzik altyapısı henüz kurulmamış. Önce muzik-kur.sh çalıştırılmalı.')

    def error_detail(self,body):
        if not isinstance(body,dict):return ''
        detail=str(body.get('ErrorMessage') or body.get('errorMessage') or '')
        detail=detail.replace(self.key,'[gizlendi]')
        detail=re.sub(r'(?i)((?:password|passwd|secret|token|api_key|identity)\s*[:=]\s*)[^\s,;]+',r'\1[gizlendi]',detail)
        return re.sub(r'[\x00-\x1f\x7f]+',' ',detail).strip()[:500]

    def call(self, *parts, scope=None):
        path = '/'.join(quote(str(p), safe='') for p in parts)
        if scope:
            path = 'bot/template/' + quote(scope, safe='') + '/(/' + path + ')'
        request = urllib.request.Request(f'http://127.0.0.1:{self.port}/api/' + path,
                                         headers={'X-AKA-Key': self.key, 'Accept': 'application/json'})
        try:
            with urllib.request.urlopen(request, timeout=12) as response:
                raw = response.read(1000001)
            if len(raw) > 1000000:
                raise AudioError('Müzik altyapısının yanıtı çok büyük.')
            result = json.loads(raw) if raw else None
            if isinstance(result, dict) and result.get('ErrorCode'):
                private = any('password' in str(p).lower() for p in parts)
                raise AudioError('Gizli bağlantı ayarı kabul edilmedi.' if private else 'Ses işlemi tamamlanamadı. '+self.error_detail(result))
            return result
        except urllib.error.HTTPError as error:
            detail = ''
            try:
                body = json.loads(error.read(8000))
                detail = self.error_detail(body)
            except (OSError, ValueError, AttributeError):
                pass
            operation = ' '.join(str(p) for p in parts[:2])
            if any(word in str(part).lower() for part in parts for word in ('password','secret','identity')):
                detail='Gizli bağlantı ayarı kabul edilmedi.'
            raise AudioError(f'Ses işlemi {operation} reddedildi (HTTP {error.code}). '+detail) from None
        except (OSError, ValueError) as error:
            if isinstance(error, AudioError):
                raise
            raise AudioError('Müzik altyapısına ulaşılamadı veya yanıtı geçersiz.') from None

    def action(self, bot, action, value=None):
        if action in ('play', 'add'):
            from .youtube import video_link,first_result
            value = music_input(value)
            canonical=video_link(value)
            if canonical:return self.call(action,canonical,scope=bot)
            if '://' not in value:
                return self.call(action,first_result(value),scope=bot)
            return self.call(action, media_url(value), scope=bot)
        if action in ('pause', 'stop', 'next', 'song', 'clear'):
            return self.call(action, scope=bot)
        if action == 'volume':
            try:
                volume = int(value)
            except (TypeError, ValueError):
                raise AudioError('Ses düzeyi 0–100 arasında olmalı.')
            if not 0 <= volume <= 100:
                raise AudioError('Ses düzeyi 0–100 arasında olmalı.')
            return self.call('volume', volume, scope=bot)
        if action == 'repeat' and value in ('off', 'one', 'all'):
            return self.call('repeat', value, scope=bot)
        if action == 'queue':
            return self.call('info', 0, 10, scope=bot)
        raise AudioError('Desteklenmeyen müzik işlemi.')
