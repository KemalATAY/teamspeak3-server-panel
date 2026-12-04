import base64
import time
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from test_panel import Fixture, client
from ts3panel import entry_banners as banners
from ts3panel.audio import AudioError
from ts3panel.banner import apply_banner
from ts3panel.engine import Context
from ts3panel.entry_announcement import play
from ts3panel.registry import ValidationError
from ts3panel.speech_worker import SpeechWorker
from ts3panel.web import create_app


def uid(n):
    return base64.b64encode(bytes([n])*20).decode()


class Entrances(Fixture):
    def setUp(self):
        super().setUp()
        self.art = self.path/'sample.png'
        Image.new('RGB', (80,20), '#bb7722').save(self.art)
        self.main = {'name':'a'*40+'.png', 'url':'https://panel.example/assets/banner/'+'a'*40+'.png'}
        self.store.put('host_banner', self.main)
        folder = self.path/'banners'
        folder.mkdir()
        Image.new('RGB', (80,20), '#224477').save(folder/self.main['name'])
        self.actual = dict(virtualserver_hostbanner_gfx_url=self.main['url'],virtualserver_hostbanner_mode=2,
                           virtualserver_hostbanner_gfx_interval=300)
        original = self.query.execute
        def execute(command, *args, **params):
            if command == 'serverinfo':
                return [self.actual.copy()]
            if command == 'serveredit':
                from ts3panel.query import QueryError
                interval = int(params.get('virtualserver_hostbanner_gfx_interval', 0))
                if 0 < interval < 60:
                    raise QueryError(command, dict(id=1541, msg='invalid parameter size'))
                self.actual.update(params)
            return original(command,*args,**params)
        self.query.execute = execute

    def rule(self, who=1, **values):
        data = dict(uid=uid(who),name='Demo Guest',seconds=20,**values)
        return banners.save_rule(self.store,data,self.art,'https://panel.example')

    def test_real_join_pokes_exact_online_uids_once_and_restores_in_twenty_seconds(self):
        rule = self.rule(poke=True,poke_text=banners.DEFAULT_POKE,recipients={uid(2):'A',uid(3):'B'})
        self.clients = {uid(1):client(uid(1)), uid(2):client(uid(2),clid=2), uid(4):client(uid(4),clid=4)}
        self.tick(first=True)
        self.assertFalse(banners.active(self.store))
        del self.clients[uid(1)]
        self.tick(1)
        self.clients[uid(1)] = client(uid(1),clid=5)
        self.tick(2)
        live = banners.active(self.store)
        self.assertEqual(rule['file'],live['file'])
        event_url = self.actual['virtualserver_hostbanner_gfx_url']
        self.assertIn(live['token'],event_url)
        self.clients[uid(1)]['cid'] = 12
        self.clients[uid(3)] = client(uid(3),clid=3)
        self.tick(5)
        self.tick(21)
        self.assertEqual(event_url,self.actual['virtualserver_hostbanner_gfx_url'])
        self.tick(22,first=True)
        self.assertFalse(banners.active(self.store))
        self.assertEqual(self.main['url'],self.actual['virtualserver_hostbanner_gfx_url'])
        self.assertEqual([{'clid':2,'msg':banners.DEFAULT_POKE}],[p for cmd,p in self.query.calls if cmd=='clientpoke'])
        banners.remove_rule(self.store,uid(1),rule['revision'])
        self.tick(23)
        self.assertEqual(300,self.actual['virtualserver_hostbanner_gfx_interval'])

    def test_fast_reconnect_same_clid_starts_new_countdown_once(self):
        from collections import deque
        self.rule(poke=True,poke_text='Tekrar hoş geldin',recipients={uid(2):'Alıcı'})
        self.query.entry_notifications = deque()
        self.clients = {uid(2):client(uid(2),clid=2)}
        self.tick(first=True)
        self.clients[uid(1)] = client(uid(1),clid=7)
        self.tick(1)
        first = banners.active(self.store)
        enter = ('notifycliententerview', dict(clid='7',client_unique_identifier=uid(1),client_type='0'))
        self.query.entry_notifications.append(enter)
        self.tick(2)
        self.assertEqual(first['token'],banners.active(self.store)['token'])
        self.query.entry_notifications.extend([('notifyclientleftview',dict(clid='7')),enter])
        self.tick(6)
        second = banners.active(self.store)
        self.assertNotEqual(first['token'],second['token'])
        self.assertEqual(first['until']+5,second['until'])
        self.tick(21)
        self.assertEqual(second['token'],banners.active(self.store)['token'])
        self.tick(26)
        self.assertFalse(banners.active(self.store))
        self.assertEqual(2,len([1 for cmd,p in self.query.calls if cmd=='clientpoke']))

    def test_overlapping_entries_keep_their_full_duration_and_new_main(self):
        self.rule(1)
        second = self.rule(2)
        self.clients = {uid(1):client(uid(1)),uid(2):client(uid(2),clid=2)}
        ctx = self.tick(0)
        new = dict(name='c'*40+'.png',url='https://panel.example/assets/banner/'+'c'*40+'.png')
        (self.path/'banners'/new['name']).write_bytes(self.art.read_bytes())
        apply_banner(ctx,new)
        self.assertIn('/assets/entry-banner/',self.actual['virtualserver_hostbanner_gfx_url'])
        self.tick(20)
        self.assertEqual(second['uid'],banners.active(self.store)['uid'])
        self.tick(39)
        self.assertIn('/assets/entry-banner/',self.actual['virtualserver_hostbanner_gfx_url'])
        self.tick(40)
        self.assertEqual(new['url'],self.actual['virtualserver_hostbanner_gfx_url'])

    def test_edit_delete_and_poke_validation(self):
        rule = self.rule()
        data = dict(rule,seconds=7,poke=True,recipients={uid(4):'Ada'},poke_text='Hoş geldin')
        updated = banners.save_rule(self.store,data,None,'https://panel.example',rule['uid'])
        self.assertEqual(rule['file'],updated['file'])
        with self.assertRaises(ValidationError):
            banners.save_rule(self.store,data,None,'https://panel.example',rule['uid'])
        for change in [dict(uid='bad'),dict(seconds=0),dict(recipients={}),dict(poke_text='x'*101),dict(recipients={'bad':'x'})]:
            with self.subTest(change=change), self.assertRaises(ValidationError):
                banners.validate(dict(data,**change))
        banners.remove_rule(self.store,rule['uid'],updated['revision'])
        self.assertFalse((self.path/'banners'/rule['file']).exists())

    def test_both_public_addresses_follow_current_art_without_login(self):
        rule=self.rule()
        self.clients={uid(1):client(uid(1))}
        self.tick(1)
        web=create_app(self.config,self.store,self.registry,self.engine).test_client()
        self.assertEqual(401,web.get('/api/banner/entries').status_code)
        link=self.actual['virtualserver_hostbanner_gfx_url'].removeprefix('https://panel.example')
        base=self.main['url'].removeprefix('https://panel.example')
        start=self.now.timestamp()+1
        with patch('time.time',return_value=start+1):
            for path in [link,base]:
                with web.get(path) as response:
                    self.assertEqual(response.status_code,200)
                    self.assertEqual(response.data,(self.path/'banners'/rule['file']).read_bytes())
        with patch('time.time',return_value=start+21):
            for path in [link,base]:
                with web.get(path) as response:
                    self.assertEqual(response.data,(self.path/'banners'/self.main['name']).read_bytes())

    def test_disabled_poke_never_sends_and_reconnecting_does_not_replay(self):
        self.rule(poke=False,poke_text='Merhaba',recipients={uid(3):'Ada'})
        self.clients = {uid(1):client(uid(1)),uid(3):client(uid(3),clid=3)}
        self.tick(first=True)
        self.tick(1)
        self.assertFalse(banners.active(self.store))
        self.clients[uid(1)]['clid']=8
        self.tick(5)
        self.assertTrue(banners.active(self.store))
        self.assertFalse(any(cmd=='clientpoke' for cmd,_ in self.query.calls))


class AudioEngine:
    def __init__(self, profiles):
        self.profiles=profiles
        self.calls=[]
        self.queues={name:{} for name in profiles}
        self.played={}
    def call(self,*cmd,scope):
        self.calls.append((scope,cmd))
        p=self.profiles[scope]
        if cmd[:3]==('bot','info','client'):return {'Uid':p['uid'],'Channel':10}
        if cmd==('song',):
            if scope in self.played:
                if self.played[scope]:
                    self.played[scope]=False
                    return {'Link':p['announcement']}
                raise AudioError('not playing')
            if not p.get('song'):raise AudioError('not playing')
            return p['song']
        if cmd[0]=='info':return dict(PlaybackIndex=0,SongCount=1)
        if cmd==('repeat',):return 0
        if cmd==('volume',):return {'Value':44}
        if cmd[0]=='play' and '/internal/speech/' in cmd[1]:
            self.played[scope]=True
            p['announcement']=cmd[1]
        return None


class EntranceAudio(Fixture):
    def test_four_bots_stop_before_play_and_restore_radio_paused_track_and_idle_queue(self):
        music=[dict(id=f'aka_m{i}',name=f'Müzik {i}',channel=11+i,enabled=True) for i in range(3)]
        self.enable('music',bots=music)
        self.enable('helper',name='Yardım',channel=10)
        worker=SpeechWorker(self.engine)
        name='a'*48+'.mp3'
        source=self.path/'entry-audio'
        source.mkdir()
        (source/name).write_bytes(b'demo')
        profiles={}
        for i,bot in enumerate([b['id'] for b in music]+['aka_destek']):
            self.store.put('voice_identity:'+bot,dict(uid=uid(i+5)))
            profiles[bot]=dict(uid=uid(i+5))
            if bot!='aka_destek':
                profiles[bot]['song']=dict(Link='https://example.org/audio',Paused=i==1,Position=12.5,Length=80 if i==1 else 0)
        self.store.put('radio_playback',{'aka_m0':dict(url='https://example.org/audio')})
        api=AudioEngine(profiles)
        payload=dict(token='t',until=time.time()+20,audio=name)
        self.store.put(banners.RUN,{'active':payload})
        with patch('ts3panel.entry_announcement.AudioClient',return_value=api):
            self.assertIn('4/4',play(worker,payload))
        first_play=next(i for i,(_,cmd) in enumerate(api.calls) if cmd[0]=='play')
        self.assertEqual({'aka_m0','aka_m1','aka_m2'},{bot for bot,cmd in api.calls[:first_play] if cmd==('stop',)})
        self.assertTrue(all(any(b==bot and cmd[:2]==('list','play') for b,cmd in api.calls) for bot in profiles if bot!='aka_destek'))
        self.assertIn(('aka_m1',('pause',)),api.calls)
        self.assertIn(('aka_m1',('seek','00:00:12')),api.calls)
        self.assertIn(('aka_destek',('clear',)),api.calls)
        self.assertTrue(any(b=='aka_destek' and cmd[:3]==('list','merge','.mix') for b,cmd in api.calls))
        self.assertEqual({},self.store.get('speech_returns'))
        self.assertEqual([],list(worker.folder.glob('*.mp3')))
