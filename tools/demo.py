"""Render the real dashboard with fictitious data into a self-contained offline HTML file."""
import argparse
import json
import re
import secrets
import sys
import tempfile
from pathlib import Path
from build import build

def render(language,output):
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)/'release'
        build(language,root,False)
        sys.path.insert(0,str(root))
        from app import demo_engine
        from ts3panel.db import Store
        from ts3panel.engine import Engine
        from ts3panel.legacy_clock import ROLES
        from ts3panel.registry import load_modules
        from ts3panel.web import create_app
        from unittest.mock import patch
        clock=dict(deployment='demo',channels={r:100+i for i,r in enumerate(ROLES)},
                   prefixes=['[cspacer'+str(i)+']' for i in range(100,106)],server_name='Northstar Community',server_id=1,voice_port=9987)
        config=dict(schema=1,clock=clock,session_secret=secrets.token_hex(32),password_hash=secrets.token_hex(40),port=8098,feature_permissions_revision=2)
        store=Store(Path(d)/'preview.sqlite')
        modules=load_modules()
        store.seed(modules)
        engine=Engine(config,store,modules,demo=True)
        demo_engine(engine)
        app=create_app(config,store,modules,engine)
        http=app.test_client()
        with http.session_transaction() as session:
            session['owner']=config['password_hash'][-32:]
            session['csrf']='offline-preview'
        resources={'cpu_percent':12,'cores':4,'memory':{'used':2684354560,'total':8589934592,'percent':31},
                   'disk':{'free':67645734912,'total':85899345920,'percent':21},'load':[0.24,0.31,0.19]}
        with patch('ts3panel.resources.Resources.snapshot',return_value=resources):
            state=http.get('/api/state').get_json()
        assert len(state['modules'])>=14
        connected='Connected' if language=='en' else 'Bağlı'
        bots=[dict(name=name,enabled=True,connected=True,status=connected,address='voice.example.org:9987',id=identity)
              for name,identity in [('Community Helper','aka_destek'),('Northstar FM','aka_muzik_x'),('Night Radio','aka_muzik_y')]]
        state['music']={'ready':True,'bots':bots[1:]}
        state['server_name']='Northstar Community'
        data={'/api/state':state,'/api/bot-connection':{'bots':bots,'host':'voice.example.org','port':9987},
              '/api/banner':{},'/api/banner/entries':{'entries':[]},'/api/radio/stations':{'stations':[],'featured':[]},
              '/api/community':{'enabled':False,'endpoint':'','reader':False},'/api/community/downloads':{'total':0},
              '/api/speech/people':{'people':[]},'/api/channels/manage':{'clans':{},'normal':{},'protected':[],'authorized':True}}
        html=http.get('/').get_data(as_text=True)
        scripts=re.findall(r'<script src="/static/([^"]+)"[^>]*></script>',html)
        html=re.sub(r'<script src="/static/[^"]+"[^>]*></script>','',html)
        html=re.sub(r'<link rel="stylesheet" href="/static/([^"]+)">',lambda m:'<style>'+(root/'static'/m[1]).read_text()+'</style>',html)
        policy='<meta http-equiv="Content-Security-Policy" content="default-src &#39;none&#39;; script-src &#39;unsafe-inline&#39;; style-src &#39;unsafe-inline&#39;; img-src data:; connect-src &#39;none&#39;; form-action &#39;none&#39;">'
        html=html.replace('<head>','<head>'+policy)
        encoded=json.dumps(data,ensure_ascii=False).replace('<',r'\u003c')
        driver="const previewData="+encoded+"; window.fetch=async(path, options={})=>{const k=String(path).split('?')[0];const ok=(!options.method||options.method==='GET')&&Object.hasOwn(previewData,k);return new Response(JSON.stringify(ok?previewData[k]:{error:'Offline demo / Çevrimdışı önizleme'}),{status:ok?200:400,headers:{'Content-Type':'application/json'}})};"
        code='<script>'+driver+'</script>'+''.join('<script>'+(root/'static'/s).read_text().replace('</script',r'<\/script')+'</script>' for s in scripts)
        output.write_text(html.replace('</body>',code+'</body>'),encoding='utf-8')

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--lang',choices=['en','tr'],default='en')
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    render(args.lang,args.out.resolve())
