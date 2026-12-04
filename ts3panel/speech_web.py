import re
from flask import abort,jsonify,request,send_file
from .registry import ValidationError


def register(app,owner,engine,store):
    @app.get('/api/speech/people')
    @owner
    def speech_people():
        from .voice_people import lookup
        uid = request.args.get('uid', '').strip()
        term = request.args.get('q', '').strip()
        if len(uid) > 100 or len(term) > 100 or (uid and term):
            raise ValidationError('Bir UID veya en fazla 100 karakterlik bir isim gir.')
        return jsonify(people=lookup(store, engine.status(), uid, term))

    @app.get('/internal/speech/<name>',endpoint='speech_media')
    def media(name):
        if request.remote_addr not in ('127.0.0.1','::1') or not re.fullmatch(r'[0-9a-f]{48}\.mp3',name):abort(404)
        path=store.path.parent/'speech'/name
        if not path.is_file() or path.is_symlink():abort(404)
        return send_file(path,mimetype='audio/mpeg',conditional=True)

    @app.post('/api/speech',endpoint='speech_speak')
    @owner
    def speak():
        if engine.demo:raise ValidationError('Önizleme gerçek seslendirme yapmaz.')
        data=request.get_json()
        if not isinstance(data,dict):raise ValidationError('Metin ve bot seçin.')
        worker=getattr(engine,'speech_worker',None)
        if worker is None:raise ValidationError('Seslendirme hazırlanıyor. Biraz sonra tekrar deneyin.')
        return jsonify(job_id=worker.enqueue_panel(data.get('bot'),data.get('text')))

    @app.post('/api/speech/stop',endpoint='speech_stop')
    @owner
    def stop():
        data=request.get_json()
        if not isinstance(data,dict) or not isinstance(data.get('bot'),str):raise ValidationError('Bot seçin.')
        if getattr(engine,'speech_worker',None):engine.speech_worker.cancel(data['bot'])
        return jsonify(ok=True)
