import copy
import hashlib
import json
from pathlib import Path
import shutil
import stat
import tempfile
import unittest
import warnings
from unittest.mock import Mock,patch
import zipfile
import test_panel
import install
import update_agent
from ts3panel.update_package import inspect_package,PackageError,REQUIRED,MAX_ZIP
from ts3panel.web import create_app

try:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
except ImportError:
    Ed25519PrivateKey=None

BASE=Path(__file__).resolve().parents[2]


@unittest.skipUnless(Ed25519PrivateKey,'Optional signature test dependency unavailable')
class SignedPackages(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=BASE,prefix='update-test-');self.path=Path(self.temp.name)
        self.addCleanup(self.temp.cleanup)
        self.key=Ed25519PrivateKey.generate();self.public=self.path/'public.pem'
        self.public.write_bytes(self.key.public_key().public_bytes(Encoding.PEM,PublicFormat.SubjectPublicKeyInfo))
        self.files={name:b'value=1\n' for name in REQUIRED}
        self.files.update(VERSION=b'2.0.0\n',**{'permissions.json':b'{"i_client_move_power":100}'})

    def manifest(self,files=None):
        return dict(schema=1,version='2.0.0',release_notes='Test release',files={name:hashlib.sha256(raw).hexdigest() for name,raw in (files or self.files).items()})

    def archive(self,files=None,manifest=None,signature=None,modes=None,unsigned=False):
        files=files or self.files;manifest=manifest or self.manifest(files)
        raw=json.dumps(manifest,sort_keys=True).encode();signature=signature if signature is not None else self.key.sign(raw)
        target=self.path/'update.zip'
        with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('manifest.json',raw)
            if not unsigned:archive.writestr('manifest.sig',signature)
            for name,value in files.items():
                entry=zipfile.ZipInfo(name);entry.external_attr=(modes or {}).get(name,0o100644)<<16
                archive.writestr(entry,value)
        return target

    def test_valid_signature_and_all_hashes_are_verified_before_extraction(self):
        folder=self.path/'source'
        result=inspect_package(self.archive(),self.public,folder)
        self.assertEqual('2.0.0',result['version']);self.assertTrue((folder/'app.py').is_file())
        self.assertFalse((folder/'inner-folder').exists())

    def test_unsigned_archive_is_rejected(self):
        with self.assertRaises(PackageError):inspect_package(self.archive(unsigned=True),self.public)

    def test_changed_manifest_is_rejected_without_extracting_any_payload(self):
        manifest=self.manifest();original=json.dumps(manifest,sort_keys=True).encode();manifest['version']='9.0.0'
        folder=self.path/'source'
        with self.assertRaises(PackageError):inspect_package(self.archive(manifest=manifest,signature=self.key.sign(original)),self.public,folder)
        self.assertFalse(folder.exists())

    def test_changed_file_is_rejected_even_with_a_valid_manifest_signature(self):
        manifest=self.manifest();files=dict(self.files);files['app.py']=b'changed'
        with self.assertRaises(PackageError):inspect_package(self.archive(files,manifest),self.public)

    def test_signature_from_another_key_is_rejected(self):
        signature=Ed25519PrivateKey.generate().sign(json.dumps(self.manifest(),sort_keys=True).encode())
        with self.assertRaises(PackageError):inspect_package(self.archive(signature=signature),self.public)

    def test_traversal_paths_are_rejected(self):
        files=dict(self.files);files['../escape']=b'forbidden'
        with self.assertRaises(PackageError):inspect_package(self.archive(files),self.public,self.path/'source')
        self.assertFalse((self.path/'escape').exists())

    def test_symlink_entries_are_rejected(self):
        with self.assertRaises(PackageError):inspect_package(self.archive(modes={'app.py':stat.S_IFLNK|0o777}),self.public)

    def test_duplicate_entries_are_rejected(self):
        target=self.archive()
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            with zipfile.ZipFile(target,'a') as archive:archive.writestr('app.py',b'duplicate')
        with self.assertRaises(PackageError):inspect_package(target,self.public)

    def test_unlisted_extra_payload_is_rejected(self):
        target=self.archive()
        with zipfile.ZipFile(target,'a') as archive:archive.writestr('unlisted.py',b'forbidden')
        with self.assertRaises(PackageError):inspect_package(target,self.public)

    def test_different_version_file_is_rejected(self):
        files=dict(self.files);files['VERSION']=b'3.0.0'
        with self.assertRaises(PackageError):inspect_package(self.archive(files),self.public)

    def controller(self,installed=100):
        root=self.path/'root';(root/'current').mkdir(parents=True,exist_ok=True);(root/'current/VERSION').write_text('1.1.0')
        config=self.path/'config.json';config.write_text(json.dumps(dict(voice_group=77,installed_permissions={'i_client_move_power':installed})))
        patcher=patch.multiple(update_agent,ROOT=root,PRIVATE=self.path/'private',PUBLIC_KEY=self.public,CONFIG=config,BACKUPS=self.path/'backups')
        patcher.start();self.addCleanup(patcher.stop)
        controller=update_agent.Controller()
        controller.copy_upload=lambda ticket,destination:shutil.copyfile(self.path/'update.zip',destination)
        return controller

    def test_helper_copies_and_verifies_package_before_marking_it_ready(self):
        self.archive();controller=self.controller()
        result=controller.inspect('a'*32)
        self.assertTrue(result['can_apply']);self.assertEqual([],result['missing_permissions'])
        self.assertTrue((self.path/'private/staged'/('a'*32)/'source/app.py').exists())

    def test_new_query_permissions_are_rejected_before_background_install(self):
        self.archive();controller=self.controller(installed=75)
        with self.assertRaisesRegex(PackageError,'TeamSpeak yetkileri'):
            controller.launch('apply','a'*32)
        self.assertFalse(controller.busy)

    def test_helper_rejects_downgrades(self):
        files=dict(self.files);files['VERSION']=b'1.0.0';manifest=self.manifest(files);manifest['version']='1.0.0'
        self.archive(files,manifest);controller=self.controller()
        with self.assertRaises(PackageError):controller.inspect('a'*32)

    def test_helper_accepts_only_fixed_actions(self):
        controller=self.controller()
        with self.assertRaises(PackageError):controller.handle(dict(action='execute',command='arbitrary'))

    def test_second_update_is_rejected_while_one_is_running(self):
        controller=self.controller();controller.busy=True
        with self.assertRaises(PackageError):controller.launch('apply','a'*32)

    def test_interrupted_rollback_recovers_its_selected_backup(self):
        controller=self.controller()
        backup=self.path/'backups'/'older-backup';backup.mkdir(parents=True)
        (backup/'backup.json').write_text(json.dumps(dict(previous='older-release')))
        controller.state=dict(phase='rollback',rollback_backup=str(backup),started=99999999999,previous='current-release')
        trusted=Mock()
        with patch.object(controller,'installer',return_value=trusted):controller.recover()
        trusted.restore.assert_called_once_with(backup.resolve())
        self.assertEqual('failed',controller.state['phase'])


class UpdateAPI(test_panel.Fixture):
    def setUp(self):
        super().setUp()
        self.engine.snapshot=dict(connected=True,clients=list(self.clients.values()),channels=list(self.channels.values()),groups=self.engine.groups,error='',updated=None)
        self.app=create_app(self.config,self.store,self.registry,self.engine)
        self.app.testing=True;self.http=self.app.test_client()
        patcher=patch('ts3panel.updates.UPLOADS',self.path/'uploads');patcher.start();self.addCleanup(patcher.stop)
        self.http.get('/login')
        with self.http.session_transaction() as session:csrf=session['csrf']
        self.http.post('/login',data=dict(csrf=csrf,password='test-password-long'))
        with self.http.session_transaction() as session:self.token=session['csrf']
        self.headers={'X-CSRF-Token':self.token}

    def begin(self,size):
        return self.http.post('/api/updates/uploads',json=dict(size=size,name='update.zip'),headers=self.headers)

    def test_update_actions_require_owner_and_csrf(self):
        self.assertEqual(403,self.http.post('/api/updates/apply',json={}).status_code)
        self.http.post('/api/logout',headers=self.headers)
        self.assertEqual(401,self.http.get('/api/updates/status').status_code)

    def test_large_zip_uses_ordered_small_chunks_without_raising_general_request_limit(self):
        raw=b'a'*128000+b'b'*128000;observed=[]
        def rpc(action,**values):
            if action=='status':return dict(available=True,running=False)
            if action=='inspect':
                observed.append((self.path/'uploads'/values['ticket']/'package.zip').read_bytes())
                return dict(version='2.0.0',can_apply=True)
        with patch('ts3panel.updates.rpc',side_effect=rpc):
            ticket=self.begin(len(raw)).json['ticket']
            for offset in (0,128000):
                result=self.http.put(f'/api/updates/uploads/{ticket}/chunk',data=raw[offset:offset+128000],headers=dict(self.headers,**{'X-Upload-Offset':str(offset)}))
                self.assertEqual(200,result.status_code)
            result=self.http.post(f'/api/updates/uploads/{ticket}/finish',json={},headers=self.headers)
        self.assertEqual(200,result.status_code);self.assertEqual([raw],observed)
        self.assertEqual(200000,self.app.config['MAX_CONTENT_LENGTH'])
        self.assertFalse((self.path/'uploads'/ticket/'package.zip').exists())

    def test_incorrect_chunk_offset_does_not_modify_the_upload(self):
        with patch('ts3panel.updates.rpc',return_value=dict(running=False)):
            ticket=self.begin(100).json['ticket']
        response=self.http.put(f'/api/updates/uploads/{ticket}/chunk',data=b'bad',headers=dict(self.headers,**{'X-Upload-Offset':'20'}))
        self.assertEqual(400,response.status_code)
        self.assertEqual(0,(self.path/'uploads'/ticket/'package.zip').stat().st_size)

    def test_incomplete_upload_is_not_sent_to_privileged_helper(self):
        with patch('ts3panel.updates.rpc',return_value=dict(running=False)):
            ticket=self.begin(100).json['ticket']
        with patch('ts3panel.updates.rpc') as call:
            result=self.http.post(f'/api/updates/uploads/{ticket}/finish',json={},headers=self.headers)
        self.assertEqual(400,result.status_code);call.assert_not_called()

    def test_update_api_cannot_send_arbitrary_commands_to_helper(self):
        with patch('ts3panel.updates.rpc',return_value=dict(accepted=True)) as call:
            result=self.http.post('/api/updates/apply',json=dict(ticket='a'*32,command='arbitrary'),headers=self.headers)
        self.assertEqual(200,result.status_code);call.assert_called_once_with('apply',ticket='a'*32)

    def test_demo_never_starts_an_update(self):
        self.engine.demo=True
        with patch('ts3panel.updates.rpc') as call:
            self.assertEqual(400,self.begin(100).status_code)
        call.assert_not_called()


class UnattendedInstall(unittest.TestCase):
    def test_sufficient_existing_powers_do_not_prompt_for_admin_password(self):
        wanted=json.loads((install.SOURCE/'permissions.json').read_text())
        config=dict(installed_permissions={k:(-1 if v==-1 else v+100) for k,v in wanted.items()},voice_group=77)
        with patch('getpass.getpass') as password:
            install.expand_permissions(config,install.SOURCE,non_interactive=True)
        password.assert_not_called()

    def test_new_permissions_do_not_block_waiting_for_stdin(self):
        with patch('getpass.getpass') as password:
            with self.assertRaisesRegex(RuntimeError,'TeamSpeak yetkileri'):
                install.expand_permissions(dict(installed_permissions={},voice_group=77),install.SOURCE,non_interactive=True)
        password.assert_not_called()
