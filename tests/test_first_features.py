import io,tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
import test_panel
from ts3panel.engine import normalize
from ts3panel.web import create_app
from ts3panel.banner import normalize as normalize_banner


class Rules(test_panel.Fixture):
    def test_away_only_ignores_speaker_mute_then_moves_and_returns(self):
        self.enable('afk',channel=13,fallback=10,delay=0,trigger='away')
        self.clients['u1']['muted']=True;self.tick();self.assertEqual([],self.moves())
        self.clients['u1']['away']=True;self.tick(1);self.assertEqual(13,self.clients['u1']['cid'])
        self.clients['u1']['away']=False;self.tick(2);self.assertEqual(10,self.clients['u1']['cid'])
    def test_either_mode_requires_both_triggers_to_clear_before_return(self):
        self.enable('afk',channel=13,fallback=10,delay=0,trigger='either')
        self.clients['u1'].update(away=True,muted=True);self.tick()
        self.clients['u1']['muted']=False;self.tick(1);self.assertEqual(13,self.clients['u1']['cid'])
        self.clients['u1']['away']=False;self.tick(2);self.assertEqual(10,self.clients['u1']['cid'])
    def test_poke_and_private_flags_are_independent(self):
        for message,poke in ((False,False),(False,True),(True,False),(True,True)):
            with self.subTest(message=message,poke=poke):
                self.store.put('afk',{});self.query.calls.clear();self.clients['u1'].update(cid=10,muted=True)
                self.enable('afk',channel=13,fallback=10,delay=0,send_message=message,send_poke=poke)
                self.tick();self.assertEqual(int(message),len(self.messages()))
                self.assertEqual(int(poke),sum(verb=='clientpoke' for verb,_ in self.query.calls))
    def test_non_clan_group_change_does_not_pull_member_back(self):
        self.enable('clans',routes=[dict(group=49,channel=11,priority=10,name='Orion'),dict(group=50,channel=12,priority=10,name='Nova')])
        self.tick(first=True);self.clients['u1']['cid']=16;self.clients['u1']['groups'].append(99)
        self.tick(1);self.assertEqual([],self.moves())
        self.clients['u1']['groups']=[50,99];self.tick(2);self.assertEqual(12,self.clients['u1']['cid'])
    def test_guest_timeout_stays_in_same_clan_and_respects_exceptions(self):
        self.channels[10].update(pid='20',channel_name='Klan | Misafir')
        self.channels[11].update(pid='20',channel_name='Klan | Game Room')
        self.channels[12].update(pid='21',channel_name='Başka Klan | Game Room')
        self.enable('guest_rooms',duration=2,unit='seconds',ignore_uids=['ignored'])
        self.tick();self.tick(1);self.assertEqual([],self.moves())
        self.tick(2);self.assertEqual(11,self.clients['u1']['cid'])
        self.assertTrue(any(verb=='clientpoke' for verb,_ in self.query.calls))
    def test_away_flag_is_read_from_actual_query_field(self):
        values=normalize([dict(client_type='0',client_unique_identifier='test',clid='1',client_database_id='1',cid='10',client_nickname='Test',client_away='1')])
        self.assertTrue(values['test']['away']);self.assertFalse(values['test']['muted'])


class Web(test_panel.Fixture):
    def setUp(self):
        super().setUp();self.app=create_app(self.config,self.store,self.registry,self.engine)
        self.app.testing=True;self.http=self.app.test_client();self.login(self.http)
    def login(self,client,password='test-password-long'):
        client.get('/login')
        with client.session_transaction() as s:token=s['csrf']
        client.post('/login',data=dict(csrf=token,password=password))
        with client.session_transaction() as s:return s['csrf']
    def test_password_change_invalidates_other_sessions_and_survives_restart(self):
        other=self.app.test_client();self.login(other)
        with self.http.session_transaction() as s:token=s['csrf']
        response=self.http.post('/api/account/password',headers={'X-CSRF-Token':token},json=dict(current='test-password-long',password='new-password-very-long',confirmation='new-password-very-long'))
        self.assertEqual(200,response.status_code);self.assertEqual(401,other.get('/api/state').status_code)
        fresh=create_app(self.config,self.store,self.registry,self.engine).test_client();self.login(fresh,'new-password-very-long')
        self.assertEqual(200,fresh.get('/api/state').status_code)
        self.assertNotIn('new-password-very-long',str(self.store.logs()))
    def test_wrong_current_password_does_not_change_hash(self):
        with self.http.session_transaction() as s:token=s['csrf']
        response=self.http.post('/api/account/password',headers={'X-CSRF-Token':token},json=dict(current='wrong',password='new-password-very-long',confirmation='new-password-very-long'))
        self.assertEqual(400,response.status_code);self.assertIsNone(self.store.get('panel_password_hash'))
    def test_banner_upload_normalizes_portrait_without_cropping(self):
        from PIL import Image
        source=self.path/'input.png';Image.new('RGB',(100,400),'red').save(source)
        result=normalize_banner(source,self.path/'banners')
        with Image.open(self.path/'banners'/result['name']) as image:
            self.assertEqual((921,236),image.size);self.assertEqual(0,image.getpixel((0,0))[3])
            self.assertEqual((255,0,0),image.getpixel((460,118))[:3])
