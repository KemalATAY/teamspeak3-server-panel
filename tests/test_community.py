import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from tools.registry import create_app
from ts3panel import usage
from ts3panel.db import Store

class CommunityTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.reader=secrets.token_hex(32)
        self.client=create_app(str(Path(self.tmp.name)/'registry.sqlite'),self.reader).test_client()
        self.store=Store(Path(self.tmp.name)/'panel.db')
    def test_english_command_alias_keeps_custom_text(self):
        from ts3panel.engine import chat_command
        self.assertEqual('!oda ad My Room',chat_command('!room name My Room'))
        self.assertEqual('!seslendir Say !home now',chat_command('!say Say !home now'))
        self.assertEqual('!sira',chat_command('!queue'))

    def test_private_reader_and_voluntary_address(self):
        writer=secrets.token_hex(32)
        def auth(t):return {'Authorization':'Bearer '+t}
        endpoint='/v1/report'
        self.assertEqual(self.client.get('/v1/summary').status_code,401)
        self.assertEqual(self.client.put(endpoint,headers=auth(writer),json={'version':'1.3.3','voice':''}).status_code,204)
        self.assertEqual(self.client.get('/v1/summary',headers=auth(writer)).status_code,403)
        for addr in ['http://panel.example','127.0.0.1','voice.local','10.0.0.4:9987']:
            self.assertEqual(self.client.put(endpoint,headers=auth(writer),json={'version':'1.3.3','voice':addr}).status_code,400)
        self.assertEqual(self.client.put(endpoint,headers=auth(writer),json={'version':'1.3.3','voice':'voice.example.org:9987'}).status_code,204)
        record=self.client.get('/v1/summary',headers=auth(self.reader)).json
        self.assertEqual(record['active'],1)
        self.assertEqual(record['installations'][0]['voice'],'voice.example.org:9987')
        self.client.delete(endpoint,headers=auth(secrets.token_hex(32)))
        self.assertEqual(self.client.get('/v1/summary',headers=auth(self.reader)).json['active'],1)
        self.assertEqual(self.client.delete(endpoint,headers=auth(writer)).status_code,204)
        self.assertEqual(self.client.get('/v1/summary',headers=auth(self.reader)).json['active'],0)
    @patch('ts3panel.usage.call')
    def test_no_default_contact_and_withdrawal_retries(self,call):
        target='https://registry.example.org'
        usage.sync(self.store,target)
        call.assert_not_called()
        self.store.put('usage_consent',{'key':'a'*64,'origin':target,'enabled':False})
        call.side_effect=OSError()
        with self.assertRaises(OSError):usage.sync(self.store,target)
        self.assertFalse(self.store.get('usage_consent')['enabled'])
        call.side_effect=None
        usage.sync(self.store,target)
        self.assertEqual(self.store.get('usage_consent'),{})
    def test_refuses_an_unrelated_existing_install(self):
        import install
        config=Path(self.tmp.name)/'existing.json'
        config.write_text('{"schema":1}')
        with patch.object(install,'CONFIG',config),patch.object(install,'stage') as stage:
            with self.assertRaisesRegex(RuntimeError,'separate panel'):install.install(update=True)
            stage.assert_not_called()

