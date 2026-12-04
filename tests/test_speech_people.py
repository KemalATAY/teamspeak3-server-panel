import json
from unittest.mock import patch

from test_panel import Fixture, client
from ts3panel.audio import AudioError
from ts3panel.speech_worker import SpeechWorker
from ts3panel.voice_people import lookup, remember
from ts3panel.web import create_app


class SpeechPeople(Fixture):
    def setUp(self):
        super().setUp()
        self.enable('helper', channel=10)
        self.enable('speech', panel_uid='listener', control_uids=['listener'], inherit_music=False)
        self.worker = SpeechWorker(self.engine)
        self.engine.speech_worker = self.worker
        self.listener = client('listener', cid=11, clid=3)
        self.listener['name'] = 'İpek'
        self.bot = client('voice', cid=10, clid=5)
        self.engine.snapshot.update(connected=True, clients=[self.listener,self.bot])
        self.store.put('voice_identity:aka_destek', dict(uid='voice', clid=5))
        app = create_app(self.config, self.store, self.registry, self.engine)
        self.http = app.test_client()
        self.http.get('/login')
        with self.http.session_transaction() as session: token=session['csrf']
        self.http.post('/login',data={'csrf':token,'password':'test-password-long'})
        with self.http.session_transaction() as session: self.headers={'X-CSRF-Token':session['csrf']}

    def test_names_use_uid_keep_overrides_and_remove_only_that_entry(self):
        remember(self.store,[('offline','İpek'),('listener','Eski isim')])
        result=self.http.get('/api/speech/people?q=ipek').json['people']
        self.assertEqual(['listener','offline'],[p['uid'] for p in result])
        self.assertEqual('İpek',lookup(self.store,self.engine.status(),'listener','')[0]['name'])
        self.assertEqual([],lookup(self.store,self.engine.status(),'unknown',''))
        config={'uids':['offline','listener','unknown'],'uid_names':{'listener':'İpek iş'}}
        def save(value):
            response=self.http.put('/api/modules/voice_welcome',headers=self.headers,json={'enabled':False,'config':value})
            self.assertEqual(200,response.status_code,response.json)
            return self.store.modules()['voice_welcome']['config']
        saved=save(config)
        self.assertEqual(config['uids'],saved['uids'])
        self.assertEqual({'listener':'İpek iş','offline':'İpek'},saved['uid_names'])
        self.assertEqual({'listener':'İpek iş'},save({'uids':['listener','unknown']})['uid_names'])
        self.assertEqual(401,self.http.application.test_client().get('/api/speech/people?q=ipek').status_code)

    def test_offline_or_recycled_session_cannot_receive_panel_speech(self):
        target=self.worker._panel_target(self.worker._settings('aka_destek'))
        self.listener['uid']='a-different-user'
        with self.assertRaisesRegex(AudioError,'çevrimiçi'):self.worker.enqueue_panel('aka_destek','Merhaba')
        with self.assertRaisesRegex(AudioError,'ayrıldı'):
            self.worker._meet_target(None,'aka_destek',target,'t',100,0)

    def test_name_is_never_a_substitute_for_uid_in_chat_access(self):
        self.listener['name']='listener'
        self.listener['uid']='another'
        with self.assertRaisesRegex(AudioError,'yetkiniz yok'):
            self.worker.execute({'bot':'aka_destek','text':'Merhaba','caller':{'uid':'another','clid':3}})

    def test_panel_and_chat_follow_actual_room_then_restore(self):
        for panel in (True,False):
            with self.subTest(panel=panel):
                self.listener['cid']=11
                self.bot['cid']=10
                if panel:
                    response=self.http.post('/api/speech',headers=self.headers,json={'bot':'aka_destek','text':'Merhaba'})
                    self.assertEqual(200,response.status_code,response.json)
                else:
                    self.worker.enqueue('aka_destek','Merhaba',caller={'uid':'listener','clid':3})
                job=self.store.pending(kinds=('speech_action',))[0]
                payload=json.loads(job['payload'])
                self.assertEqual({'uid':'listener','clid':3},payload['target'])
                events=[]
                async def synth(text,path,settings):
                    self.assertEqual(-10,settings['rate'])
                    self.listener['cid']=12
                    path.write_bytes(b'voice')
                def move(bot,room,token,expires):
                    self.bot['cid']=room
                    events.append(('move',room))
                def audio(*parts,scope=None):
                    if parts==('bot','info','client'):
                        return {'Uid':'voice','Channel':self.bot['cid']}
                    if parts==('song',):return None
                    if parts==('volume',):return 40
                    if parts==('repeat',):return 'off'
                    if parts[0]=='play':events.append(('play',self.bot['cid']))
                with patch('ts3panel.speech_worker.synthesize',synth),patch.object(self.worker,'_override',side_effect=move),patch('ts3panel.speech_worker.AudioClient') as cls:
                    cls.return_value.call.side_effect=audio
                    self.assertEqual('Seslendirme tamamlandı.',self.worker.execute(payload))
                self.assertEqual([('move',12),('play',12),('move',10)],events)
                self.assertEqual({},self.store.get('speech_returns'))
                self.store.finish(job['id'],'ok')
