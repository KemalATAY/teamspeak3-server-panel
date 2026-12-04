from unittest.mock import Mock
from test_panel import Fixture
from ts3panel.channel_manager import preflight_codecs

class CodecPermissions(Fixture):
    def test_opus_music_is_checked_before_mutating_any_room(self):
        query=Mock();query.execute.side_effect=lambda command,**params: [dict(permvalue='1' if params.get('permsid','').endswith('opusvoice') else '0')]
        from types import SimpleNamespace
        ctx=SimpleNamespace(query=query)
        with self.assertRaisesRegex(ValueError,'Opus Music'):
            preflight_codecs(ctx,[dict(channel_codec='4'),dict(channel_codec='5')])
        self.assertEqual(['permget','permget'],[call.args[0] for call in query.execute.call_args_list])
    def test_shared_codec_is_checked_once_and_success_has_no_mutations(self):
        query=Mock();query.execute.return_value=[dict(permvalue='1')]
        from types import SimpleNamespace
        preflight_codecs(SimpleNamespace(query=query),[dict(channel_codec='5')]*6)
        query.execute.assert_called_once_with('permget',permsid='b_channel_create_modify_with_codec_opusmusic')
