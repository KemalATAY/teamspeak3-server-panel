"""Optional standalone usage registry. Run behind HTTPS on an independent host."""
import hashlib
import hmac
import os
import re
import sqlite3
import time
from pathlib import Path
from flask import Flask, abort, jsonify, request

def create_app(database, reader):
    if len(reader)<32:
        raise ValueError('Set a unique read token of at least 32 characters.')
    app=Flask(__name__)
    app.config['MAX_CONTENT_LENGTH']=2048
    def connect():
        db=sqlite3.connect(database,timeout=10)
        db.row_factory=sqlite3.Row
        return db
    with connect() as db:
        db.execute('CREATE TABLE IF NOT EXISTS installs(id TEXT PRIMARY KEY, version TEXT NOT NULL, voice TEXT NOT NULL, seen INTEGER NOT NULL)')
    def bearer():
        scheme,_,token=request.headers.get('Authorization','').partition(' ')
        if scheme!='Bearer' or not token or not token.isascii():abort(401)
        return token
    @app.route('/v1/report',methods=['PUT','DELETE'])
    def report():
        token=bearer()
        if not re.fullmatch(r'[0-9a-f]{64}',token):abort(401)
        identity=hashlib.sha256(token.encode()).hexdigest()
        with connect() as db:
            if request.method=='DELETE':
                db.execute('DELETE FROM installs WHERE id=?',(identity,))
                return '',204
            data=request.get_json()
            if not isinstance(data,dict) or set(data)!={'version','voice'}:abort(400)
            version,voice=data['version'],data['voice']
            if not isinstance(version,str) or not re.fullmatch(r'\d{1,5}\.\d{1,5}\.\d{1,5}',version):abort(400)
            if not isinstance(voice,str) or len(voice)>260:abort(400)
            if voice:
                from ts3panel.usage import public_voice
                try:voice=public_voice(voice)
                except ValueError:abort(400)
            now=int(time.time())
            db.execute('BEGIN IMMEDIATE')
            db.execute('DELETE FROM installs WHERE seen < ?', (now-90*86400,))
            if not db.execute('SELECT 1 FROM installs WHERE id=?',(identity,)).fetchone() and db.execute('SELECT COUNT(*) FROM installs').fetchone()[0]>=50000:
                abort(429)
            db.execute('INSERT OR REPLACE INTO installs VALUES (?,?,?,?)',(identity,version,voice,now))
        return '',204
    @app.get('/v1/summary')
    def summary():
        if not hmac.compare_digest(bearer(),reader):abort(403)
        now=int(time.time())
        with connect() as db:
            db.execute('DELETE FROM installs WHERE seen < ?', (now-90*86400,))
            rows=db.execute('SELECT version,voice,seen FROM installs WHERE seen>=? ORDER BY seen DESC',(now-7*86400,)).fetchall()
        response=jsonify(active=len(rows),installations=[dict(r) for r in rows])
        response.headers['Cache-Control']='no-store'
        return response
    return app

if __name__=='__main__':
    from waitress import serve
    directory=Path(os.environ.get('REGISTRY_DATA','./registry-data'))
    directory.mkdir(parents=True,exist_ok=True,mode=0o700)
    os.umask(0o077)
    serve(create_app(directory/'installs.sqlite',os.environ['REGISTRY_READ_TOKEN']),host='127.0.0.1',port=int(os.environ.get('PORT','8077')))

