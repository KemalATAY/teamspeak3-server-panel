"""Opt-in reporting. Only the version and explicitly entered public voice address may leave the host."""
import json
import ipaddress
import re
import secrets
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit
from flask import jsonify, request
from . import VERSION
from .registry import ValidationError

RELEASES='https://api.github.com/repos/KemalATAY/teamspeak3-server-panel/releases'
LOCK=threading.RLock()

def public_voice(value):
    if not value:return ''
    if not isinstance(value,str) or not re.fullmatch(r'(?:\[[0-9a-fA-F:]+\]|[A-Za-z0-9.-]+)(?::[0-9]{1,5})?',value):
        raise ValueError('Enter a public TeamSpeak hostname or IP, with optional voice port.')
    try:
        parts=urlsplit('//'+value);host=parts.hostname;port=parts.port
        if not host or port==0:raise ValueError()
        try:ip=ipaddress.ip_address(host)
        except ValueError:
            if '.' not in host or not re.fullmatch(r'[a-z]{2,63}',host.rsplit('.',1)[-1]) or host.endswith(('.local','.localhost','.internal')) or any(not re.fullmatch(r'[a-z0-9](?:[-a-z0-9]{0,61}[a-z0-9])?',p) for p in host.split('.')):raise ValueError()
        else:
            if not ip.is_global or ip.is_multicast:raise ValueError()
        return value
    except (ValueError,TypeError):raise ValueError('Enter a publicly routable TeamSpeak voice address.') from None

def registry_origin(value):
    if not value:return ''
    url=urlsplit(value)
    if url.scheme!='https' or not url.hostname or url.username or url.password or url.path not in ('','/') or url.query or url.fragment:
        raise ValueError('Configure a dedicated HTTPS registry origin.')
    return 'https://'+url.netloc

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def call(url,method='GET',token='',data=None):
    body=None if data is None else json.dumps(data).encode()
    headers={'User-Agent':'AKA-TS3-Panel','Accept':'application/json'}
    if token:headers['Authorization']='Bearer '+token
    if body is not None:headers['Content-Type']='application/json'
    req=urllib.request.Request(url,data=body,method=method,headers=headers)
    with urllib.request.build_opener(NoRedirect).open(req,timeout=6) as response:
        raw=response.read(4*1024*1024+1)
        if len(raw)>4*1024*1024:raise ValueError('Response too large.')
        return json.loads(raw) if raw else None

def sync(store,endpoint):
    with LOCK:
        item=store.get('usage_consent',{})
        if not item.get('key') or item.get('origin')!=endpoint:return
        if item.get('enabled'):
            call(endpoint+'/v1/report','PUT',item['key'],{'version':VERSION,'voice':item.get('voice','')})
            item['sent']=int(time.time());store.put('usage_consent',item)
        else:
            call(endpoint+'/v1/report','DELETE',item['key'])
            store.put('usage_consent',{})

def start(store,config,stop):
    endpoint=registry_origin(config.get('usage_registry',''))
    if not endpoint:return
    def run():
        while not stop.is_set():
            try:
                item=store.get('usage_consent',{})
                if item.get('key') and (not item.get('enabled') or int(time.time())-item.get('sent',0)>=86400):
                    sync(store,endpoint)
            except (OSError,ValueError):pass
            stop.wait(900)
    threading.Thread(target=run,name='opt-in-usage',daemon=True).start()

def register(app,owner,store,config,demo):
    endpoint=registry_origin(config.get('usage_registry',''))
    @app.get('/api/community')
    @owner
    def usage_state():
        with LOCK:
            item=store.get('usage_consent',{})
        return jsonify(endpoint=endpoint,enabled=bool(item.get('enabled') and item.get('origin')==endpoint),
                       voice=item.get('voice',''),pending=bool(item.get('key') and not item.get('enabled')),
                       reader=bool(endpoint and config.get('usage_reader_token')))
    @app.put('/api/community')
    @owner
    def save_usage():
        if demo or not endpoint:raise ValidationError('Configure a registry before enabling sharing.')
        data=request.get_json()
        if not isinstance(data,dict) or type(data.get('enabled')) is not bool:raise ValidationError('Choose whether to share.')
        try:voice=public_voice(data.get('voice','')) if data['enabled'] else ''
        except ValueError as e:raise ValidationError(str(e)) from None
        with LOCK:
            old=store.get('usage_consent',{})
            if old.get('origin') not in (None,endpoint) and old.get('key'):
                raise ValidationError('Withdraw your previous registration at its original registry first.')
            if not old.get('key') and not data['enabled']:return jsonify(ok=True)
            store.put('usage_consent',dict(enabled=data['enabled'],key=old.get('key') or secrets.token_hex(32),origin=endpoint,voice=voice,sent=0))
            try:sync(store,endpoint)
            except (OSError,ValueError):return jsonify(ok=True,pending=True)
        return jsonify(ok=True)
    @app.get('/api/community/downloads')
    @owner
    def downloads():
        if demo:return jsonify(total=0,assets=[],demo=True)
        cached=store.get('community_downloads',{})
        if time.time()-cached.get('at',0)<3600:return jsonify(cached)
        assets=[]
        try:
            for page in range(1,101):
                releases=call(RELEASES+'?per_page=100&page='+str(page))
                for release in releases:
                    for a in release.get('assets',[]):
                        if re.fullmatch(r'ts3-panel-[0-9.]+-(?:en|tr)\.zip',a['name']):
                            assets.append({'name':a['name'],'downloads':int(a['download_count'])})
                if len(releases)<100:break
        except (OSError,ValueError,KeyError):return jsonify(error='GitHub download statistics are currently unavailable.'),503
        record=dict(total=sum(a['downloads'] for a in assets),assets=assets,at=int(time.time()))
        store.put('community_downloads',record)
        return jsonify(record)
    @app.get('/api/community/installs')
    @owner
    def installs():
        token=config.get('usage_reader_token')
        if not endpoint or not token or demo:return jsonify(error='Registry reader is not configured.'),403
        try:return jsonify(call(endpoint+'/v1/summary',token=token))
        except (OSError,ValueError):return jsonify(error='Registry unavailable.'),503

