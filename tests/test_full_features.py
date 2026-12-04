from contextlib import closing
import io,json,sqlite3,tarfile,threading,time,unittest
from pathlib import Path
from unittest.mock import patch
from ts3panel.server_backups import ServerBackups
from ts3panel.speech_worker import SpeechWorker,split_text
from ts3panel.bot_calls import request_move,tick
import test_panel

class Backups(test_panel.Fixture):
    def setUp(self):
        super().setUp();self.root=self.path/'ts3';self.root.mkdir();self.private=self.path/'private';self.actions=[]
        with closing(sqlite3.connect(self.root/'ts3server.sqlitedb')) as db, db:db.execute('create table facts(value text)');db.execute("insert into facts values('original')")
        (self.root/'files').mkdir();(self.root/'files/icon.txt').write_text('original-icon')
        (self.root/'ts3server').write_text('binary-must-stay');(self.root/'logs').mkdir();(self.root/'logs/no.txt').write_text('excluded')
        self.manager=ServerBackups(self.root,self.private,server_uid='test-server',service_action=self.actions.append)
    def value(self):
        with closing(sqlite3.connect(self.root/'ts3server.sqlitedb')) as db, db:return db.execute('select value from facts').fetchone()[0]
    def mutate(self):
        with closing(sqlite3.connect(self.root/'ts3server.sqlitedb')) as db, db:db.execute("update facts set value='new'")
        (self.root/'files/icon.txt').write_text('new-icon');(self.root/'files/new.txt').write_text('new-only')
    def test_rotation_keeps_two_completed_and_failed_run_keeps_both(self):
        for stamp in (1000,2000,3000):
            with patch('ts3panel.server_backups.time.time',return_value=stamp):self.manager.create()
        self.assertEqual([3000,2000],[e['created'] for e in self.manager.entries()])
        before=self.manager.entries()
        with patch('ts3panel.server_backups.tarfile.open',side_effect=OSError('disk failed')):
            with self.assertRaises(OSError):self.manager.create()
        self.assertEqual(before,self.manager.entries());self.assertEqual([],list(self.private.glob('database-*')))
    def test_restore_replaces_state_preserves_program_and_takes_safety_backup(self):
        archive=self.manager.create();self.mutate();self.manager.restore(archive)
        self.assertEqual('original',self.value());self.assertEqual('original-icon',(self.root/'files/icon.txt').read_text())
        self.assertFalse((self.root/'files/new.txt').exists());self.assertEqual('binary-must-stay',(self.root/'ts3server').read_text())
        self.assertEqual(['stop','start'],self.actions);self.assertEqual(2,len(self.manager.entries()))
        self.assertFalse(self.manager.state.get('restore_pending'))
    def test_failed_start_restores_previous_database_and_files(self):
        archive=self.manager.create();self.mutate();calls=[]
        def service(action):
            calls.append(action)
            if calls==['stop','start']:raise RuntimeError('cannot start restored server')
        self.manager.service_action=service
        with self.assertRaises(RuntimeError):self.manager.restore(archive)
        self.assertEqual('new',self.value());self.assertTrue((self.root/'files/new.txt').exists());self.assertEqual(['stop','start','stop','start'],calls)
        self.assertFalse(self.manager.state.get('restore_pending'))
    def test_corrupt_and_traversal_archives_never_stop_server(self):
        bad=self.path/'bad.tar.gz';bad.write_bytes(b'not gzip')
        with self.assertRaises((ValueError,tarfile.TarError)):self.manager.restore(bad)
        with tarfile.open(bad,'w:gz') as archive:
            member=tarfile.TarInfo('data/../../escape');member.size=1;archive.addfile(member,io.BytesIO(b'x'))
        with self.assertRaises(ValueError):self.manager.restore(bad)
        self.assertEqual([],self.actions);self.assertEqual('original',self.value())
    def test_digest_mismatch_never_stops_server(self):
        archive=self.manager.create();bad=self.path/'mismatch.tar.gz'
        with tarfile.open(archive,'r:gz') as source,tarfile.open(bad,'w:gz') as target:
            for member in source:
                data=source.extractfile(member).read()
                if member.name.endswith('icon.txt'):data=b'corrupted';member.size=len(data)
                target.addfile(member,io.BytesIO(data))
        with self.assertRaises(ValueError):self.manager.restore(bad)
        self.assertEqual([],self.actions)
    def test_empty_file_tree_is_restored(self):
        (self.root/'files/icon.txt').unlink();archive=self.manager.create();self.mutate();self.manager.restore(archive)
        self.assertTrue((self.root/'files').is_dir());self.assertEqual([],list((self.root/'files').iterdir()))
    def test_scheduler_initial_then_weekly_and_toggle(self):
        class Stop:
            def is_set(self):return False
            def wait(self,seconds):return True
        with patch.object(self.manager,'launch') as launch:
            self.manager.scheduler(Stop(),lambda:False);launch.assert_called_once_with('create')
        self.manager.mark(last_success=time.time(),last_attempt=0)
        with patch.object(self.manager,'launch') as launch:
            self.manager.scheduler(Stop(),lambda:False);launch.assert_not_called()
        self.manager.settings(False);self.manager.mark(last_success=time.time()-8*86400)
        with patch.object(self.manager,'launch') as launch:
            self.manager.scheduler(Stop(),lambda:False);launch.assert_not_called()
    def test_crash_recovery_is_idempotent(self):
        folder=self.root/'yedek';folder.mkdir();rollback=folder/('rollback-'+'a'*32);rollback.mkdir();stage=folder/('restore-'+'b'*32);stage.mkdir()
        (self.root/'ts3server.sqlitedb').replace(rollback/'ts3server.sqlitedb')
        (self.root/'ts3server.sqlitedb').write_bytes(b'partial replacement')
        self.manager.mark(restore_pending=dict(rollback=rollback.name,stage=stage.name,old=['ts3server.sqlitedb'],new=['ts3server.sqlitedb']))
        self.manager.recover();self.manager.recover();self.assertEqual('original',self.value());self.assertFalse(stage.exists());self.assertFalse(rollback.exists())

class Calls(test_panel.Fixture):
    def setUp(self):
        super().setUp();self.enable('music',bots=[dict(id='aka_m1',name='Music',channel=11,enabled=True,control_uids=['u1'],inherit=False)])
        self.enable('bot_calls');self.engine.speech_worker=unittest.mock.Mock()
    def context(self):return test_panel.Context(self.engine,self.query,self.clients,self.channels,self.now)
    def test_per_bot_acl_rechecked_and_empty_room_returns(self):
        caller=dict(uid='u1',clid=1);request_move(self.context(),'aka_m1',caller=caller)
        self.assertEqual(10,self.store.get('bot_calls')['aka_m1']['cid'])
        self.clients['u1']['cid']=12;tick(self.context());self.assertEqual({},self.store.get('bot_calls'))
        self.clients['u1']['uid']='no-access'
        with self.assertRaises(ValueError):request_move(self.context(),'aka_m1',caller=dict(uid='no-access',clid=1))
    def test_other_human_keeps_visit_bots_do_not(self):
        request_move(self.context(),'aka_m1',10)
        self.clients['u1']['cid']=12;self.clients['other']=test_panel.client(uid='other',cid=10,clid=2)
        tick(self.context());self.assertIn('aka_m1',self.store.get('bot_calls'))
        self.clients['other']['is_bot']=True;tick(self.context());self.assertEqual({},self.store.get('bot_calls'))
    def test_home_uses_saved_channel_and_preserves_configuration(self):
        request_move(self.context(),'aka_m1',10);request_move(self.context(),'aka_m1',home=True)
        self.assertEqual(11,self.store.get('bot_calls')['aka_m1']['cid']);self.assertEqual(11,self.store.modules()['music']['config']['bots'][0]['channel'])
    def test_speech_text_bound_and_no_replay_of_interrupted_jobs(self):
        self.enable('speech');worker=SpeechWorker(self.engine);self.engine.speech_worker=worker
        self.assertEqual('Merhaba dünya', ' '.join(split_text('[b]Merhaba[/b] dünya')))
        with self.assertRaises(ValueError):worker.enqueue('aka_missing','x')
        with self.assertRaises(ValueError):worker.enqueue('aka_m1','x'*20001)
        self.assertTrue(worker.enqueue('aka_m1','Merhaba'))
        self.store.pending(kinds=('speech_action',));SpeechWorker(self.engine)
        with self.store.connect() as db:self.assertEqual('failed',db.execute("select status from jobs where kind='speech_action'").fetchone()[0])

class FeatureWeb(test_panel.Fixture):
    def setUp(self):
        super().setUp()
        from ts3panel.web import create_app
        self.app=create_app(self.config,self.store,self.registry,self.engine);self.app.testing=True;self.http=self.app.test_client()
        self.http.get('/login')
        with self.http.session_transaction() as s:self.csrf=s['csrf']
        self.http.post('/login',data=dict(csrf=self.csrf,password='test-password-long'))
        with self.http.session_transaction() as session:self.csrf=session['csrf']
    def test_new_actions_require_csrf_and_backup_restore_explicit_confirmation(self):
        with patch('ts3panel.backup_web.rpc') as rpc:
            for route in ('/api/server-backups','/api/server-backups/restore','/api/bots/move','/api/speech'):
                self.assertEqual(403,self.http.post(route,json={}).status_code)
            response=self.http.post('/api/server-backups/restore',headers={'X-CSRF-Token':self.csrf},json=dict(name='bad'))
            self.assertEqual(400,response.status_code);rpc.assert_not_called()
    def test_clan_guard_enable_requires_new_revision(self):
        response=self.http.put('/api/modules/clan_guard',headers={'X-CSRF-Token':self.csrf},json=dict(enabled=True,config=self.registry['clan_guard'].defaults()))
        self.assertEqual(400,response.status_code);self.config['feature_permissions_revision']=2
        response=self.http.put('/api/modules/clan_guard',headers={'X-CSRF-Token':self.csrf},json=dict(enabled=True,config=self.registry['clan_guard'].defaults()))
        self.assertEqual(200,response.status_code)
    def test_fixed_normal_room_accepts_no_role_selectors(self):
        from ts3panel.channel_manager import validate_create
        result=validate_create(dict(kind='normal',name='Yeni',parent=0,position='last'),self.channels)
        self.assertNotIn('permissions',result)
    def test_voice_welcome_requires_enabled_speech_and_bot(self):
        data=self.registry['voice_welcome'].defaults()
        response=self.http.put('/api/modules/voice_welcome',headers={'X-CSRF-Token':self.csrf},json=dict(enabled=True,config=data))
        self.assertEqual(400,response.status_code)
    def test_media_only_served_locally_with_nonce_and_no_symlink(self):
        folder=self.path/'speech';folder.mkdir();name='f'*48+'.mp3';(folder/name).write_bytes(b'fake audio')
        response=self.http.get('/internal/speech/'+name);self.assertEqual(200,response.status_code);response.close()
        self.assertEqual(404,self.http.get('/internal/speech/'+name,environ_overrides={'REMOTE_ADDR':'203.0.113.7'}).status_code)
        self.assertEqual(404,self.http.get('/internal/speech/not-a-nonce.mp3').status_code)

    def test_backup_download_reads_fragmented_header_and_closes_on_failure(self):
        import array,os,types
        from unittest.mock import MagicMock
        from ts3panel.backup_web import open_download
        path=self.path/'archive.gz';path.write_bytes(b'test archive')
        descriptor=os.open(path,os.O_RDONLY);client=MagicMock();client.__enter__.return_value=client
        client.recvmsg.return_value=(b'{"ok":tr',[(1,2,array.array('i',[descriptor]).tobytes())],0,None)
        client.recv.return_value=b'ue,"result":{"name":"archive.gz","size":12}}\n'
        module=types.SimpleNamespace(AF_UNIX=1,SOCK_STREAM=1,SOL_SOCKET=1,SCM_RIGHTS=2,CMSG_SPACE=lambda size:size,socket=MagicMock(return_value=client))
        with patch('ts3panel.backup_web.socket',module):
            stream,info=open_download('archive.gz')
            with stream:self.assertEqual(b'test archive',stream.read())
        with self.assertRaises(OSError):os.fstat(descriptor)

    def test_old_acl_cleanup_is_scoped_to_owned_grants(self):
        from ts3panel.migrations import retire_access
        self.store.put('room_acl_groups',{'3':40})
        original=self.query.execute
        def execute(verb,*flags,**params):
            if verb=='channelgrouppermlist':return [dict(permsid='i_channel_join_power',permvalue='75'),dict(permsid='i_channel_subscribe_power',permvalue='99'),dict(permsid='i_client_talk_power',permvalue='0'),dict(permsid='i_group_needed_modify_power',permvalue='100')]
            return original(verb,*flags,**params)
        self.query.execute=execute
        retire_access(test_panel.Context(self.engine,self.query,self.clients,self.channels,self.now))
        removed=[p['permsid'] for verb,p in self.query.calls if verb=='channelgroupdelperm']
        self.assertEqual(['i_channel_join_power','i_client_talk_power'],removed)
