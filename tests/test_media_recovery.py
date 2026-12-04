import json
from unittest.mock import Mock,patch
from test_panel import Fixture
from ts3panel.audio import AudioClient,AudioError,music_input
from ts3panel.youtube import video_link,first_result
from ts3panel.music_worker import MusicWorker
from ts3panel.radio_playback import RadioPlayback


class MediaRecovery(Fixture):
    def setUp(self):
        super().setUp()
        self.enable('music',bots=[dict(id='aka_m1',name='Music',channel=11,enabled=True)])
        self.store.put('music_status',dict(bots=[dict(id='aka_m1',connected=True)]))
        self.api=Mock()
        self.monitor=RadioPlayback(self.store,self.config)
        with patch('ts3panel.radio_playback.time.time',return_value=1000):
            self.monitor.remember('aka_m1','https://radio.example/stream','Test radio')

    def test_ts3_plain_and_named_url_tags_are_valid_youtube_inputs(self):
        expected='https://www.youtube.com/watch?v=qXPlq9svqn0'
        for raw in ('[URL]https://youtu.be/qXPlq9svqn0?si=test[/URL]',
                    '[url=https://youtu.be/qXPlq9svqn0?si=test]Müzik[/url]'):
            self.assertEqual(expected,video_link(music_input(raw)))

    def test_wrapped_local_network_url_remains_rejected(self):
        with self.assertRaises(AudioError):music_input('[URL]http://127.0.0.1/private[/URL]')

    def test_short_mobile_music_and_live_links_use_one_canonical_video(self):
        expected='https://www.youtube.com/watch?v=qXPlq9svqn0'
        for value in ('https://music.youtube.com/watch?v=qXPlq9svqn0',
                      'https://www.youtube.com/shorts/qXPlq9svqn0',
                      'https://youtube.com/live/qXPlq9svqn0',
                      'www.youtube.com/watch?v=qXPlq9svqn0'):
            self.assertEqual(expected,video_link(value))

    def test_incomplete_video_id_fails_with_a_clear_message(self):
        with self.assertRaisesRegex(AudioError,'eksik|gecersiz'):video_link('https://youtu.be/dQw4w9WgXc')

    def test_name_search_uses_first_video_without_native_user_session_commands(self):
        result=Mock(returncode=0,stdout=json.dumps(dict(entries=[dict(id='qXPlq9svqn0'),dict(id='dQw4w9WgXcQ')])),stderr='')
        with patch('ts3panel.youtube.Path.is_file',return_value=True),patch('ts3panel.youtube.subprocess.run',return_value=result) as run:
            self.assertEqual('https://www.youtube.com/watch?v=qXPlq9svqn0',first_result('aramam sormam bir daha'))
        self.assertEqual('ytsearch1:aramam sormam bir daha',run.call_args.args[0][-1])
        self.assertFalse(run.call_args.kwargs.get('shell',False))

    def test_radio_link_does_not_use_youtube_search(self):
        api=AudioClient.__new__(AudioClient)
        with patch.object(api,'call') as call,patch('ts3panel.youtube.first_result') as search:
            api.action('aka_m1','play','https://radio.example/stream')
        search.assert_not_called();call.assert_called_once_with('play','https://radio.example/stream',scope='aka_m1')

    def test_running_radio_does_not_restart_every_check(self):
        self.api.call.return_value=dict(Title='Radio',Paused=False)
        with patch('ts3panel.radio_playback.AudioClient',return_value=self.api):self.monitor.tick(1020)
        self.api.action.assert_not_called()

    def test_ended_radio_reconnects_once_and_waits_between_checks(self):
        self.api.call.side_effect=AudioError('Not playing')
        with patch('ts3panel.radio_playback.AudioClient',return_value=self.api):
            self.monitor.tick(1020);self.monitor.tick(1021)
        self.api.action.assert_called_once_with('aka_m1','play','https://radio.example/stream')
        self.assertTrue(any(row['kind']=='radio_reconnect' for row in self.store.logs()))

    def test_unavailable_station_uses_backoff(self):
        self.api.call.side_effect=AudioError('Not playing');self.api.action.side_effect=AudioError('Stream offline')
        with patch('ts3panel.radio_playback.AudioClient',return_value=self.api):
            self.monitor.tick(1020);self.monitor.tick(1025);self.monitor.tick(1031)
        self.assertEqual(2,self.api.action.call_count)
        self.assertEqual(2,self.store.get('radio_playback')['aka_m1']['retries'])

    def test_manual_stop_cancels_reconnect_persistently(self):
        worker=MusicWorker(self.engine)
        with patch('ts3panel.music_worker.AudioClient',return_value=self.api):
            worker.execute(dict(bot='aka_m1',action='stop'))
        self.assertEqual({},self.store.get('radio_playback'))
        with patch('ts3panel.radio_playback.AudioClient',return_value=self.api):RadioPlayback(self.store,self.config).tick(2000)
        self.api.action.assert_called_once_with('aka_m1','stop',None)

    def test_pause_waits_until_manual_resume(self):
        self.monitor.toggle_pause('aka_m1')
        with patch('ts3panel.radio_playback.AudioClient',return_value=self.api):self.monitor.tick(2000)
        self.api.call.assert_not_called()
        self.monitor.toggle_pause('aka_m1');self.api.call.side_effect=AudioError('Not playing')
        with patch('ts3panel.radio_playback.AudioClient',return_value=self.api):self.monitor.tick(2001)
        self.api.action.assert_called_once()

    def test_radio_survives_panel_restart_and_waits_for_bot_connection(self):
        fresh=RadioPlayback(self.store,self.config)
        self.store.put('music_status',dict(bots=[]))
        with patch('ts3panel.radio_playback.AudioClient',return_value=self.api):fresh.tick(2000)
        self.api.call.assert_not_called()
        self.store.put('music_status',dict(bots=[dict(id='aka_m1',connected=True)]));self.api.call.side_effect=AudioError('Not playing')
        with patch('ts3panel.radio_playback.AudioClient',return_value=self.api):fresh.tick(2001)
        self.api.action.assert_called_once()
