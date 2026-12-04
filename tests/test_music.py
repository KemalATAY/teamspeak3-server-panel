from unittest.mock import Mock, patch
from test_panel import Fixture, client
from ts3panel.audio import AudioError
from ts3panel.music_worker import MusicWorker
from ts3panel.radio import RadioDirectory, FEATURED


class Music(Fixture):
    def setUp(self):
        super().setUp()
        self.enable('music',bots=[dict(id='aka_m1',name='Müzik Botu X',channel=11,enabled=True)],control_groups=[49])
        self.engine.snapshot['clients']=list(self.clients.values())
        self.worker=MusicWorker(self.engine)
        self.api=Mock()
        self.radio=[dict(id='station-a',name='A FM',url='https://a.example/stream'),
                    dict(id='station-b',name='B FM',url='https://b.example/stream')]
    def payload(self,action,value=''):
        return dict(bot='aka_m1',action=action,value=value,caller=dict(uid='u1',clid=1))
    def test_radio_numbers_use_the_displayed_menu_snapshot(self):
        with patch('ts3panel.music_worker.AudioClient',return_value=self.api),patch.object(self.worker.radio,'stations',return_value=self.radio),patch.object(self.worker.radio,'chat_stations',return_value=self.radio):
            self.worker.execute(self.payload('radio_list','1'))
            self.worker.execute(self.payload('radio_pick','2'))
        self.api.action.assert_called_once_with('aka_m1','play','https://b.example/stream')
    def test_radio_selection_requires_a_menu_and_does_not_guess(self):
        with patch('ts3panel.music_worker.AudioClient',return_value=self.api),patch.object(self.worker.radio,'stations',return_value=self.radio),patch.object(self.worker.radio,'chat_stations',return_value=self.radio):
            with self.assertRaises(AudioError):self.worker.execute(self.payload('radio_pick','1'))
        self.api.action.assert_not_called()
    def test_volume_scale_uses_configured_ceiling(self):
        with patch('ts3panel.music_worker.AudioClient',return_value=self.api):
            self.worker.execute(self.payload('level','10'))
            with self.assertRaises(AudioError):self.worker.execute(self.payload('level','11'))
        self.api.action.assert_called_once_with('aka_m1','volume',80)
    def test_revoked_group_cannot_execute_a_queued_music_command(self):
        self.engine.snapshot['clients'][0]['groups']=[]
        with patch('ts3panel.music_worker.AudioClient',return_value=self.api):
            result=self.worker.execute(self.payload('play','song'))
        self.assertIn('yetkiniz yok',result);self.api.action.assert_not_called()
    def test_reconnected_user_cannot_receive_a_previous_session_reply(self):
        self.engine.snapshot['clients'][0]['clid']=9
        with patch('ts3panel.music_worker.AudioClient',return_value=self.api):
            with self.assertRaises(AudioError):self.worker.execute(self.payload('play','song'))
        self.api.action.assert_not_called()
    def test_one_bot_permission_does_not_authorize_another_bot(self):
        settings=self.registry['music'].defaults()
        settings.update(control_uids=['global-user'],bots=[
            dict(id='aka_a',name='A',channel=11,enabled=True,inherit=False,control_groups=[],control_uids=['u1']),
            dict(id='aka_b',name='B',channel=12,enabled=True,inherit=False,control_groups=[],control_uids=['u2','u3'])])
        self.assertTrue(MusicWorker.allowed(client('u1'),settings,'aka_a'))
        self.assertFalse(MusicWorker.allowed(client('u1'),settings,'aka_b'))
        self.assertTrue(MusicWorker.allowed(client('u3'),settings,'aka_b'))
        self.assertFalse(MusicWorker.allowed(client('global-user'),settings,'aka_a'))
    def test_per_bot_csv_and_newline_uids_are_normalized(self):
        settings=self.registry['music'].defaults()
        settings['bots']=[dict(id='aka_a',name='A',channel=11,enabled=True,inherit=False,
                              control_groups=[49,50],control_uids='first, second\nthird,first')]
        result=self.registry['music'].validate(settings)['bots'][0]
        self.assertEqual(['first','second','third'],result['control_uids'])
    def test_chat_menu_has_twelve_named_stations_without_truncating_catalogue(self):
        catalogue=[dict(id='r'+str(i),name=aliases[0],url='https://radio.example/'+str(i))
                   for i,(label,aliases) in enumerate(FEATURED) if label!='Number1 FM']
        catalogue += [dict(id='extra'+str(i),name='Other '+str(i),url='https://radio.example/extra') for i in range(767)]
        directory=RadioDirectory(self.store)
        with patch.object(directory,'stations',return_value=catalogue):
            featured=directory.chat_stations()
            self.assertEqual(778,len(directory.stations()))
        self.assertEqual([label for label,aliases in FEATURED],[s['name'] for s in featured])
        self.assertEqual(12,len(featured));self.assertTrue(all(s['url'] for s in featured))
        self.assertEqual('aka-number1-fm',featured[6]['id'])
        with patch('ts3panel.music_worker.AudioClient',return_value=self.api),patch.object(self.worker.radio,'chat_stations',return_value=featured):
            self.worker.execute(self.payload('radio_list'))
        self.assertEqual(1,self.api.call.call_count)
        self.assertIn('12. Radyo 7',self.api.call.call_args.args[3])
    def test_queue_reply_contains_titles_instead_of_internal_json(self):
        self.api.action.return_value=dict(Items=[dict(Title='Birinci parça'),dict(Title='İkinci parça')],DisplayOffset=0,SongCount=2)
        with patch('ts3panel.music_worker.AudioClient',return_value=self.api):
            reply=self.worker.execute(self.payload('queue'))
        self.assertIn('1. Birinci parça',reply);self.assertIn('2. İkinci parça',reply)
        self.assertNotIn('SongCount',reply)


class AudioDiagnostics(Fixture):
    def api(self):
        path=self.path/'music.json'
        path.write_text('{"key":"private-api-key","port":58913}',encoding='utf-8')
        from ts3panel.audio import AudioClient
        return AudioClient(path)

    def test_native_http_422_includes_real_connection_failure(self):
        import io,json,urllib.error
        body=json.dumps(dict(ErrorCode=1,ErrorMessage='Bot is not connected.')).encode()
        error=urllib.error.HTTPError('http://127.0.0.1/api',422,'error',{},io.BytesIO(body))
        with patch('urllib.request.urlopen',side_effect=error):
            with self.assertRaisesRegex(AudioError,'HTTP 422.*Bot is not connected'):
                self.api().call('play','https://example.com/music',scope='aka_music')

    def test_native_error_detail_redacts_secrets_and_control_characters(self):
        detail=self.api().error_detail(dict(ErrorMessage='private-api-key\npassword=testpass token=test-token'))
        self.assertNotIn('private-api-key',detail)
        self.assertNotIn('testpass',detail)
        self.assertNotIn('test-token',detail)
        self.assertNotIn('\n',detail)
