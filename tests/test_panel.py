import collections
import copy
import datetime as dt
import json
from pathlib import Path
import re
import socket
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo
from werkzeug.security import generate_password_hash
from ts3panel.db import Store
from ts3panel.engine import Engine, Context
from ts3panel.registry import load_modules, ValidationError
from ts3panel.audio import AudioClient, AudioError, media_url
from ts3panel.music_worker import MusicWorker
from ts3panel.query import Query
from ts3panel.web import create_app
from ts3panel.legacy_clock import ROLES, marker, channel_names

BASE = Path(__file__).resolve().parents[2]


class FakeQuery:
    def __init__(self, channels):
        self.channels, self.calls, self.events = channels, [], collections.deque()
    def execute(self, verb, *flags, **params):
        self.calls.append((verb, params))
        if verb == 'channelcreate':
            cid = 500 + len(self.channels)
            self.channels[cid] = dict(cid=str(cid), pid=str(params.get('cpid', 0)),
                                      channel_name=params['channel_name'], channel_topic=params['channel_topic'],
                                      channel_flag_permanent='1', channel_maxclients=str(params.get('channel_maxclients', 8)))
            return [dict(cid=str(cid))]
        if verb == 'channelinfo':
            return [self.channels[params['cid']]]
        if verb == 'channeldelete':
            self.channels.pop(params['cid'])
        if verb == 'channeledit':
            self.channels[params['cid']].update({k:str(v) for k,v in params.items() if k != 'cid'})
        return []


def client(uid='u1', groups=(49,), cid=10, muted=False, clid=1):
    return dict(uid=uid, name='Robin' if uid=='owner' else uid, clid=clid, dbid=clid,
                groups=list(groups), cid=cid, muted=muted, connected_seconds=0)


class Fixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='panel-test-', dir=BASE)
        self.path = Path(self.temp.name).resolve()
        assert self.path.parent == BASE.resolve()
        self.store = Store(self.path/'panel.db')
        self.registry = load_modules()
        self.store.seed(self.registry)
        for name, module in self.registry.items():
            self.store.save_module(name, False, module.defaults())
        self.clock = dict(deployment='test', channels={r:100+i for i,r in enumerate(ROLES)},
                          prefixes=[f'[cspacer{i}]' for i in range(100,106)], server_name='Test', server_id=1)
        self.config = dict(schema=1, clock=self.clock, session_secret='unit-session-secret',
                           password_hash=generate_password_hash('test-password-long'), listen='127.0.0.1', port=8098)
        self.channels = {i:dict(cid=str(i), pid='0', channel_name='Oda '+str(i), channel_maxclients='32',
                                channel_topic='', channel_flag_permanent='1') for i in range(10,17)}
        self.engine = Engine(self.config,self.store,self.registry)
        self.engine.groups=[dict(id=49,name='Orion'),dict(id=50,name='Nova')]
        self.engine.music_worker=MusicWorker(self.engine)
        self.query = FakeQuery(self.channels)
        self.now = dt.datetime(2026,12,1,21,45,tzinfo=ZoneInfo('Europe/Istanbul'))
        self.clients = {'u1':client()}
    def tearDown(self):
        self.temp.cleanup()
    def enable(self,module_id,**settings):
        data=self.registry[module_id].defaults();data.update(settings)
        self.store.save_module(module_id,True,self.registry[module_id].validate(data))
    def tick(self,seconds=0,first=False):
        return self.engine.process(self.query,self.clients,self.channels,self.now+dt.timedelta(seconds=seconds),first)
    def moves(self):
        return [p for verb,p in self.query.calls if verb=='clientmove']
    def messages(self):
        return [p['msg'] for verb,p in self.query.calls if verb=='sendtextmessage']


class Rules(Fixture):
    def test_afk_delay_then_true_previous_room_and_private_messages(self):
        self.enable('afk',channel=13,fallback=10,delay=5)
        self.clients['u1']['cid']=11;self.clients['u1']['muted']=True
        self.tick(0);self.tick(4);self.assertEqual([],self.moves())
        self.tick(5);self.assertEqual(13,self.clients['u1']['cid'])
        self.clients['u1']['muted']=False;self.tick(6)
        self.assertEqual(11,self.clients['u1']['cid']);self.assertEqual(2,len(self.messages()))
    def test_admin_manual_move_is_respected(self):
        self.enable('afk',channel=13,fallback=10,delay=0)
        self.clients['u1']['muted']=True;self.tick()
        self.clients['u1']['cid']=12;self.tick(1)
        self.clients['u1']['muted']=False;self.tick(2)
        self.assertEqual(12,self.clients['u1']['cid']);self.assertEqual(1,len(self.moves()))
    def test_afk_state_survives_process_restart(self):
        self.enable('afk',channel=13,fallback=10,delay=0)
        self.clients['u1'].update(cid=11,muted=True);self.tick()
        other=Engine(self.config,self.store,self.registry)
        self.clients['u1']['muted']=False
        other.process(self.query,self.clients,self.channels,self.now,True)
        self.assertEqual(11,self.clients['u1']['cid'])
    def test_missing_or_full_original_uses_fallback(self):
        self.enable('afk',channel=13,fallback=10,delay=0)
        self.clients['u1'].update(cid=11,muted=True);self.tick()
        self.channels[11]['channel_maxclients']='0';self.clients['u1']['muted']=False
        self.tick(1);self.assertEqual(10,self.clients['u1']['cid'])
    def test_busy_fallback_keeps_return_state_for_retry(self):
        self.enable('afk',channel=13,fallback=10,delay=0)
        self.clients['u1']['muted']=True;self.tick()
        self.channels[10]['channel_maxclients']='0';self.clients['u1']['muted']=False;self.tick(1)
        self.assertIn('u1',self.store.get('afk'))
        self.channels[10]['channel_maxclients']='32';self.tick(2)
        self.assertEqual(10,self.clients['u1']['cid'])
    def test_general_exemptions_do_not_auto_move_owner(self):
        self.enable('afk',channel=13,fallback=10,delay=0)
        self.store.put('general',dict(ignore_uids=['u1'],ignore_groups=[]))
        self.clients['u1']['muted']=True;self.tick();self.assertEqual([],self.moves())
    def test_clans_join_only_roaming_remains_free(self):
        self.enable('clans',routes=[dict(group=49,channel=11,priority=10,name='Orion')])
        self.tick(first=True);self.assertEqual([],self.moves())
        self.clients={};self.tick(1);self.clients={'u1':client()};self.tick(2)
        self.assertEqual(11,self.clients['u1']['cid'])
        self.clients['u1']['cid']=12;self.tick(3);self.assertEqual(12,self.clients['u1']['cid'])
    def test_multiple_clans_follow_priority_and_group_change(self):
        self.enable('clans',routes=[dict(group=49,channel=11,priority=10,name='A'),dict(group=50,channel=12,priority=1,name='B')])
        self.tick(first=True);self.clients['u1']['groups']=[49,50];self.tick(2)
        self.assertEqual(12,self.clients['u1']['cid'])
    def test_personal_room_created_and_deleted_after_five_seconds(self):
        self.enable('rooms',lobby=14)
        self.clients['u1']['cid']=14;self.tick()
        cid=self.clients['u1']['cid'];self.assertGreaterEqual(cid,500)
        self.clients['u1']['cid']=10;self.tick(1);self.tick(5)
        self.assertIn(cid,self.channels)
        self.tick(6);self.assertNotIn(cid,self.channels)
        self.assertTrue(all(p['force']==0 for v,p in self.query.calls if v=='channeldelete'))
    def test_reentry_cancels_room_deletion(self):
        self.enable('rooms',lobby=14)
        self.clients['u1']['cid']=14;self.tick();cid=self.clients['u1']['cid']
        self.clients['u1']['cid']=10;self.tick(1)
        self.clients['u1']['cid']=cid;self.tick(4);self.tick(20)
        self.assertIn(cid,self.channels)
    def test_room_ownership_change_never_deletes_an_unrelated_channel(self):
        self.enable('rooms',lobby=14)
        self.clients['u1']['cid']=14;self.tick();cid=self.clients['u1']['cid']
        self.channels[cid]['channel_topic']='somebody else';self.clients={};self.tick(1);self.tick(60)
        self.assertIn(cid,self.channels)
    def test_room_password_never_enters_audit(self):
        self.enable('rooms',lobby=14)
        self.clients['u1']['cid']=14;ctx=self.tick()
        self.registry['rooms'].command(ctx,self.clients['u1'],self.store.modules()['rooms']['config'],'!oda sifre SECRET-ROOM-PASSWORD')
        self.assertNotIn('SECRET-ROOM-PASSWORD',json.dumps(self.store.logs()))
    def test_welcome_style_and_visit_history_survive_restart(self):
        self.enable('welcome');self.tick(first=True);self.assertEqual([],self.messages())
        self.clients={};self.tick(1);self.clients={'u1':client()};self.tick(2)
        self.assertEqual(1,self.store.get('visit:u1')['count'])
        self.assertIn('[b]', ''.join(self.messages()));self.assertIn('[color=', ''.join(self.messages()))
        self.engine=Engine(self.config,self.store,self.registry);self.tick(3,first=True)
        self.assertEqual(1,self.store.get('visit:u1')['count'])
        self.clients={};self.tick(4);self.clients={'u1':client()};self.tick(5)
        self.assertEqual(2,self.store.get('visit:u1')['count'])
        self.assertIn('01.12.2026', ''.join(self.messages()))
    def test_bots_are_excluded_from_welcome_and_clock_counter(self):
        self.enable('welcome');self.enable('music',bots=[dict(id='aka_m1',name='Müzik Botu',channel=11,enabled=True)])
        self.clients={'voice':dict(client('voice'),name='Müzik Botu')};self.tick()
        self.assertEqual([],self.messages())
    def test_clock_preserves_original_six_channel_ids(self):
        self.enable('clock')
        for role,title in zip(ROLES,channel_names(self.clock,self.now,0)):
            cid=self.clock['channels'][role]
            self.channels[cid]=dict(cid=str(cid),pid='0',channel_name=title,channel_topic=marker(self.clock,role),channel_flag_permanent='1')
        self.tick()
        self.assertEqual(set(range(100,106)),set(self.clock['channels'].values()))
        self.assertFalse(any(v=='channelcreate' for v,p in self.query.calls))
    def test_clock_adopts_selected_six_rooms_and_orders_without_creating_rooms(self):
        selected=dict(zip(ROLES,range(11,17)))
        self.enable('clock',**selected)
        self.tick()
        self.assertEqual(selected,self.store.get('clock_active')['channels'])
        for index,role in enumerate(ROLES):
            channel=self.channels[selected[role]]
            self.assertEqual(marker(self.clock,role),channel['channel_topic'])
            self.assertEqual(str(0 if index==0 else selected[ROLES[index-1]]),channel['channel_order'])
            self.assertEqual('0',channel['channel_maxclients'])
        self.assertFalse(any(v=='channelcreate' for v,p in self.query.calls))
        self.tick(60)
        self.assertEqual(selected,self.store.get('clock_active')['channels'])
    def test_occupied_clock_target_prevents_every_channel_mutation(self):
        self.enable('clock',**dict(zip(ROLES,range(10,16))))
        original=copy.deepcopy(self.channels)
        self.tick()
        self.assertEqual(original,self.channels)
        self.assertFalse(any(v=='channeledit' for v,p in self.query.calls))
    def test_clock_rejects_partial_or_duplicate_selection(self):
        settings=self.registry['clock'].defaults();settings['clock1']=11
        with self.assertRaises(ValidationError):self.registry['clock'].validate(settings)
        settings.update(dict.fromkeys(ROLES,11))
        with self.assertRaises(ValidationError):self.registry['clock'].validate(settings)
    def test_welcome_ip_is_private_and_not_in_visit_or_audit_data(self):
        self.enable('welcome');self.tick(first=True)
        self.clients={};self.tick(1)
        self.clients={'u1':dict(client(),ip='198.51.100.24')};self.tick(2)
        self.assertIn('198.51.100.24',''.join(self.messages()))
        self.assertNotIn('198.51.100.24',json.dumps(self.store.get('visit:u1'))+json.dumps(self.store.logs()))
    def test_unknown_private_message_gets_command_help(self):
        self.query.events.append(('notifytextmessage',[dict(targetmode='1',invokerid='1',invokeruid='u1',msg='ne haber')]))
        self.tick();self.assertIn('komutlar',self.messages()[-1])
    def test_room_commands_require_bang_prefix(self):
        self.enable('rooms',lobby=14)
        self.query.events.append(('notifytextmessage',[dict(targetmode='1',invokerid='1',invokeruid='u1',msg='oda')]))
        self.tick();self.assertEqual(10,self.clients['u1']['cid'])
        self.assertIn('!oda',self.messages()[-1])
        self.query.events.append(('notifytextmessage',[dict(targetmode='1',invokerid='1',invokeruid='u1',msg='!oda')]))
        self.tick(2);self.assertGreaterEqual(self.clients['u1']['cid'],500)
    def test_poke_does_not_retarget_reconnected_client_id(self):
        self.store.job('poke',dict(recipients=[dict(uid='u1',clid=99)],message='Duyuru'))
        self.tick();self.assertFalse(any(v=='clientpoke' for v,p in self.query.calls))
    def test_music_group_or_uid_can_control_multiple_bots(self):
        settings=self.registry['music'].defaults();settings.update(control_groups=[49,50],control_uids=['special'])
        self.assertTrue(MusicWorker.allowed(client(groups=[50]),settings))
        self.assertTrue(MusicWorker.allowed(client(uid='special',groups=[]),settings))
        self.assertFalse(MusicWorker.allowed(client(groups=[]),settings))
    def test_text_search_plays_first_youtube_result(self):
        api=AudioClient.__new__(AudioClient)
        with patch.object(api,'call',return_value=[]) as call,patch('ts3panel.youtube.first_result',return_value='https://www.youtube.com/watch?v=dQw4w9WgXcQ'):
            api.action('aka_m1','play','Tarkan Kuzu Kuzu')
        self.assertEqual(('play','https://www.youtube.com/watch?v=dQw4w9WgXcQ'),call.call_args.args)
        self.assertEqual(1,call.call_count)
    def test_module_template_cannot_access_python_fields(self):
        for text in ['{kullanici.__class__}','{kullanici!r}','{kullanici:1000000}']:
            with self.assertRaises(ValidationError):self.registry['afk'].validate(dict(away_message=text))
    def test_future_schema_is_not_silently_reset(self):
        db=sqlite3.connect(self.path/'future.db')
        db.execute('PRAGMA user_version=999');db.close()
        with self.assertRaises(RuntimeError):Store(self.path/'future.db')


class Web(Fixture):
    def setUp(self):
        super().setUp()
        self.engine.snapshot=dict(connected=True,clients=list(self.clients.values()),channels=list(self.channels.values()),groups=self.engine.groups,error='',updated=None)
        self.app=create_app(self.config,self.store,self.registry,self.engine)
        self.app.testing=True;self.http=self.app.test_client()
    def login(self):
        self.http.get('/login')
        with self.http.session_transaction() as session:token=session['csrf']
        self.assertEqual(302,self.http.post('/login',data=dict(csrf=token,password='test-password-long')).status_code)
        with self.http.session_transaction() as session:self.token=session['csrf']
    def write(self,url,data,method='post'):
        return getattr(self.http,method)(url,json=data,headers={'X-CSRF-Token':self.token})
    def test_authentication_and_csrf_required(self):
        self.assertEqual(401,self.http.get('/api/state').status_code)
        self.login();self.assertEqual(403,self.http.put('/api/general',json={}).status_code)
        self.assertEqual(200,self.http.get('/api/state').status_code)
    def test_module_update_is_persisted_without_reinstallation(self):
        self.login();self.enable('afk',channel=13,fallback=10)
        state=self.store.modules()['afk'];state['config']['delay']=9
        self.assertEqual(200,self.write('/api/modules/afk',state,'put').status_code)
        other=Store(self.path/'panel.db');other.seed(self.registry)
        self.assertEqual(9,other.modules()['afk']['config']['delay'])
    def test_backup_does_not_contain_any_authentication_secrets(self):
        self.login();body=self.http.get('/api/backup').get_data(as_text=True)
        self.assertNotIn('password',body);self.assertNotIn(self.config['session_secret'],body)
        self.assertNotIn(self.config['password_hash'],body)
    def test_invalid_restore_does_not_partially_apply(self):
        self.login();before=self.store.modules()
        modules=copy.deepcopy(before);modules['afk']['config']['delay']=-30
        response=self.write('/api/restore',dict(format='ts3panel-settings',schema=1,modules=modules))
        self.assertEqual(400,response.status_code);self.assertEqual(before,self.store.modules())
    def test_removed_plugin_settings_can_be_restored_for_later(self):
        self.login();data=dict(format='ts3panel-settings',schema=1,modules={'future_module':dict(enabled=True,config=dict(a=1))})
        self.assertEqual(200,self.write('/api/restore',data).status_code)
        self.assertEqual(dict(enabled=False,config=dict(a=1)),self.store.modules()['future_module'])
    def test_poke_preview_deduplicates_groups_and_requires_confirmation(self):
        self.login();data=dict(mode='groups',groups=[49,49],message='Toplantı başlıyor.')
        response=self.write('/api/poke/preview',data);self.assertEqual(1,len(response.json['recipients']))
        self.assertEqual(200,self.write('/api/poke/send',{}).status_code)
        self.assertEqual(400,self.write('/api/poke/send',{}).status_code)
    def test_poke_length_matches_teamspeak_utf16_limit(self):
        self.login()
        self.assertEqual(400,self.write('/api/poke/preview',dict(mode='all',message='😀'*51)).status_code)
    def test_internal_bridge_rejects_requests_without_shared_secret(self):
        self.assertEqual(403,self.http.post('/internal/voice-message',json={}).status_code)
    def test_clock_channels_cannot_be_used_for_afk(self):
        self.login();self.engine.snapshot['channels'].append(dict(cid='100',channel_name='Clock'))
        state=self.store.modules()['afk'];state.update(enabled=True);state['config'].update(channel=100,fallback=10)
        self.assertEqual(400,self.write('/api/modules/afk',state,'put').status_code)
    def test_radio_api_retains_twelve_favorites_and_the_full_catalogue(self):
        self.login()
        rows=[dict(id='r'+str(i),name='Radyo '+str(i),url='https://radio.example/stream',codec='MP3',bitrate=128) for i in range(778)]
        featured=[dict(row,available=True) for row in rows[:12]]
        with patch('ts3panel.radio.RadioDirectory.stations',return_value=rows),patch('ts3panel.radio.RadioDirectory.chat_stations',return_value=featured):
            response=self.http.get('/api/radio/stations')
        self.assertEqual(778,len(response.json['stations']));self.assertEqual(12,len(response.json['featured']))
        self.assertTrue(response.json['featured'][0]['available'])


class Wire(unittest.TestCase):
    def test_fragmented_unicode_and_notifications_with_lf_cr(self):
        peer, local=socket.socketpair()
        def serve():
            with peer as connection:
                connection.recv(2048)
                raw=('TS3\n\rWelcome to test\n\rnotifytextmessage invokerid=1 invokeruid=u1 msg=oda targetmode=1\n\r'
                     'cid=7 channel_name=Çevrimiçi\\sOda\n\rerror id=0 msg=ok\n\r').encode()
                for offset in range(0,len(raw),3):connection.sendall(raw[offset:offset+3])
        thread=threading.Thread(target=serve);thread.start()
        with patch('ts3panel.query.socket.create_connection',return_value=local), Query(pace=0) as query:
            rows=query.execute('channellist');self.assertEqual('Çevrimiçi Oda',rows[0]['channel_name'])
            self.assertEqual('notifytextmessage',query.events[0][0])
        thread.join(timeout=5)
    def test_media_rejects_local_files_and_private_ip_addresses(self):
        for url in ['file:///etc/passwd','http://127.0.0.1','http://192.168.1.1','http://user:secret@example.com']:
            with self.assertRaises(AudioError):media_url(url)


if __name__=='__main__':unittest.main()
