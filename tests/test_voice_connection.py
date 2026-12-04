import datetime as dt
import json
from unittest.mock import patch

from test_panel import Fixture
from ts3panel.audio import AudioError
from ts3panel.engine import Context
from ts3panel.registry import ValidationError
from ts3panel.voice import sync
from ts3panel.voice_connection import NativeLog, RECONNECT_KEYS, departure, public_state, save, validate_address
from ts3panel.web import create_app


class NativeSession:
    def __init__(self):
        self.live = {'Id':2,'Name':'aka_test','Status':2,'Server':'ts.example:9987'}
        self.settings = {'connect.address':self.live['Server']}
        self.calls = []
        self.refusal = None

    def call(self,*args,scope=None):
        self.calls.append(args)
        if args == ('bot','list'):
            return [dict(self.live)]
        if args[:3] == ('settings','bot','get'):
            return self.settings.get(args[4])
        if args[:3] == ('settings','bot','set'):
            self.settings[args[4]] = args[5]
        if args == ('bot','disconnect'):
            self.live.update(Id=None,Status=0)
        if args[:3] == ('bot','connect','template'):
            if self.refusal:
                raise AudioError(self.refusal)
            self.live.update(Id=2,Status=2,Server=self.settings['connect.address'])
            return dict(self.live)
        if args == ('bot','info','client'):
            return dict(Uid='u1',Id=1)


class VoiceConnection(Fixture):
    def setUp(self):
        super().setUp()
        self.api = NativeSession()
        self.config['clock']['voice_port']=9987
        self.config['music_data']=str(self.path)
        self.bot=dict(id='aka_test',name='Robin',channel=10,enabled=True)
        mocked=patch('ts3panel.voice.AudioClient',return_value=self.api)
        mocked.start()
        self.addCleanup(mocked.stop)

    def sync(self,seconds):
        ctx=Context(self.engine,self.query,self.clients,self.channels,self.now+dt.timedelta(seconds=seconds))
        return sync(ctx,self.bot)

    def test_keep_existing_public_address_on_first_upgrade_and_native_retries(self):
        self.assertTrue(self.sync(0)['connected'])
        self.assertFalse(any(c[:5]==('settings','bot','set','aka_test','connect.address') for c in self.api.calls))
        for name in RECONNECT_KEYS:
            delays=json.loads(self.api.settings['reconnect.'+name])
            self.assertEqual('1s',delays[0])
            self.assertEqual('repeat last',delays[-1])
        self.assertNotIn('reconnect.onban',self.api.settings)
        self.assertNotIn(('bot','disconnect'),self.api.calls)

    def test_edit_reconnects_once_survives_worker_restart_and_keeps_secret(self):
        self.sync(0)
        profile=dict(host='2001:db8::1',port=10000,password_mode='set',password='secret-test')
        self.assertTrue(save(self.store,profile))
        self.assertTrue(self.sync(1)['connected'])
        self.assertEqual('[2001:db8::1]:10000',self.api.settings['connect.address'])
        digest=self.api.settings['connect.server_password.pw']
        self.assertNotIn('secret-test',str(self.api.calls)+str(self.store.logs())+str(self.store.get('voice_connection')))
        self.assertEqual('true',self.api.settings['connect.server_password.hashed'])
        self.assertNotIn(digest,json.dumps(public_state(self.engine,self.store,self.config))+str(self.store.logs()))
        self.assertFalse(save(self.store,dict(host='2001:db8::1',port=10000)))
        self.engine.voice_cache={}
        self.assertTrue(self.sync(3)['connected'])
        self.assertEqual(1,self.api.calls.count(('bot','disconnect')))
        self.assertTrue(save(self.store,dict(host='2001:db8::1',port=10000,password_mode='clear')))
        self.sync(4)
        self.assertEqual('',self.api.settings['connect.server_password.pw'])

    def test_kick_and_stopped_instance_return_on_next_observation(self):
        self.sync(0)
        self.engine.previous=self.clients.copy()
        departure(self.engine,{'clid':'1','reasonid':'5'})
        self.api.live.update(Id=None,Status=0)
        self.assertTrue(self.sync(1)['connected'])
        self.assertEqual(1,self.api.calls.count(('bot','connect','template','aka_test')))
        self.assertIn('kicklendi',self.store.get('voice_problem:aka_test')['detail'])

    def test_native_attempt_is_not_cancelled_every_fifteen_seconds(self):
        self.api.live['Status']=1
        self.sync(0)
        status=self.sync(16)
        self.assertFalse(status['connected'])
        self.assertIn('kesin bir neden bildirmedi',status['detail'])
        self.assertNotIn(('bot','disconnect'),self.api.calls)
        self.assertTrue(self.sync(92)['connected'])
        self.assertEqual(1,self.api.calls.count(('bot','disconnect')))

    def test_wrong_password_is_visible_then_owner_retry_wakes_backoff(self):
        self.api.live.update(Id=None,Status=0)
        self.api.refusal='invalid server password'
        with self.assertRaisesRegex(AudioError,'sunucu parolası'):
            self.sync(0)
        self.assertIn('parolası reddedildi',self.store.get('voice_state:aka_test')['detail'])
        self.api.refusal=None
        self.store.put('voice_retry',123)
        self.assertTrue(self.sync(1)['connected'])
        self.assertEqual('',self.store.get('voice_state:aka_test')['detail'])

    def test_form_validates_dns_port_and_ipv6(self):
        self.assertEqual(('ts.example',9987), validate_address('TS.EXAMPLE','9987'))
        self.assertEqual(('::1',9987), validate_address('[::1]',9987))
        for host,port in [('https://ts.example/path',9987),('999.1.1.1',9987),('ts.example',70000),('a b',9987)]:
            with self.assertRaises(ValidationError):validate_address(host,port)

    def test_owner_api_and_persistent_address(self):
        app=create_app(self.config,self.store,self.registry,self.engine)
        http=app.test_client()
        self.assertEqual(401,http.get('/api/bot-connection').status_code)
        http.get('/login')
        with http.session_transaction() as session:token=session['csrf']
        http.post('/login',data={'csrf':token,'password':'test-password-long'})
        with http.session_transaction() as session:token=session['csrf']
        url='/api/bot-connection'
        self.assertEqual(403,http.post(url,json={'host':'ts.example','port':9987}).status_code)
        self.assertEqual(200,http.post(url,json={'host':'ts.example','port':9987},headers={'X-CSRF-Token':token}).status_code)
        response=http.get(url).get_json()
        self.assertEqual('ts.example',response['host'])
        self.assertNotIn('password_hash',response)
        self.assertEqual(200,http.post(url+'/retry',json={},headers={'X-CSRF-Token':token}).status_code)

    def test_log_maps_only_fresh_connection_errors_to_stable_native_slots(self):
        directory=self.path/'logs'
        directory.mkdir()
        log=directory/'ts3audiobot_fixture.log'
        line=b'2026-12-04 05:00:00| WARN|2|Ts3Client.OnDisconnect Could not connect: invalid server password\n'
        log.write_bytes(line)
        reader=NativeLog()
        reader.read(self.path,[self.api.live])
        self.assertEqual({},reader.notices)
        with log.open('ab') as out:out.write(line[:-1])
        reader.checked=0;reader.read(self.path,[self.api.live])
        self.assertEqual({},reader.notices)
        with log.open('ab') as out:out.write(b'\n')
        reader.checked=0;reader.read(self.path,[self.api.live])
        self.assertIn('sunucu parolası',reader.notices['aka_test'][1])
        with log.open('ab') as out:out.write(line)
        reader.checked=0;reader.read(self.path,[dict(self.api.live,Name='aka_other')])
        self.assertNotIn('aka_other',reader.notices)
