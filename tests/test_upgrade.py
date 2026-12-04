import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import install
from ts3panel.db import Store

BASE=Path(__file__).resolve().parents[2]


class Upgrade(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=BASE,prefix='upgrade-test-')
        self.path=Path(self.temp.name).resolve();assert self.path.parent==BASE.resolve()
    def tearDown(self):self.temp.cleanup()
    def manifest(self):
        names=['app.py','install.py','requirements.txt','permissions.json','VERSION','ts3-panel.service']
        for name in names:(self.path/name).write_text('1.2.3' if name=='VERSION' else 'test',encoding='utf-8')
        value=dict(schema=1,version='1.2.3',files={name:hashlib.sha256((self.path/name).read_bytes()).hexdigest() for name in names})
        (self.path/'manifest.json').write_text(json.dumps(value),encoding='utf-8')
        return value
    def test_modified_release_is_rejected_before_install(self):
        self.manifest();install.verify_release(self.path)
        (self.path/'app.py').write_text('modified',encoding='utf-8')
        with self.assertRaises(RuntimeError):install.verify_release(self.path)
    def test_manifest_cannot_escape_package_directory(self):
        value=self.manifest();value['files']['../outside.py']='0'*64
        (self.path/'manifest.json').write_text(json.dumps(value),encoding='utf-8')
        with self.assertRaises(RuntimeError):install.verify_release(self.path)
    def test_interrupted_preparation_can_be_retried_without_terminal_cleanup(self):
        self.manifest();root=self.path/'installed'
        with patch.object(install,'ROOT',root),patch.object(install,'run',side_effect=RuntimeError('network interrupted')):
            with self.assertRaises(RuntimeError):install.stage(self.path)
        with patch.object(install,'ROOT',root),patch.object(install,'run'):
            target=install.stage(self.path)
        self.assertTrue((target/'.ready').exists())
        self.assertEqual(1,len(list((root/'releases').glob('.incomplete-*'))))
    def staging_package(self, folder, valid=True):
        package=folder/'ts3panel';package.mkdir(parents=True)
        (package/'__init__.py').write_text('VERSION="1.2.3"\n',encoding='utf-8')
        (package/'registry.py').write_text('def load_modules(): return {"new": True}\n' if valid else
                                          'raise RuntimeError("broken new release")\n',encoding='utf-8')
        (package/'web.py').write_text('def create_app(): pass\n',encoding='utf-8')
    def stage_from_helper(self):
        self.manifest();root=self.path/'installed';helper=self.path/'updater';helper.mkdir()
        # A valid old package must not conceal a broken new package during validation.
        self.staging_package(helper)
        real_run=install.run
        def execute(*args,**kwargs):
            if '-c' in args:
                kwargs.setdefault('cwd',helper)
                return real_run(sys.executable,*args[1:],**kwargs)
            # The regression concerns import resolution, not venv/pip installation.
        return root,execute
    def include_staging_package(self):
        value=json.loads((self.path/'manifest.json').read_text())
        for path in (self.path/'ts3panel').glob('*.py'):
            value['files'][path.relative_to(self.path).as_posix()]=hashlib.sha256(path.read_bytes()).hexdigest()
        (self.path/'manifest.json').write_text(json.dumps(value),encoding='utf-8')
    def test_web_stage_imports_the_new_package_outside_the_source_directory(self):
        root,execute=self.stage_from_helper()
        # With no package in the helper's working directory this reproduced the VPS failure.
        import shutil
        shutil.rmtree(self.path/'updater/ts3panel')
        self.staging_package(self.path);self.include_staging_package()
        with patch.object(install,'ROOT',root),patch.object(install,'run',side_effect=execute):
            target=install.stage(self.path)
        self.assertTrue((target/'.ready').exists())
    def test_web_stage_cannot_validate_a_broken_new_release_using_the_old_package(self):
        root,execute=self.stage_from_helper()
        self.staging_package(self.path,valid=False);self.include_staging_package()
        with patch.object(install,'ROOT',root),patch.object(install,'run',side_effect=execute):
            with self.assertRaises(subprocess.CalledProcessError):install.stage(self.path)
        self.assertFalse(any((root/'releases').glob('*/.ready')))
    def test_retired_clock_files_can_be_restored_without_deleting_shared_rooms(self):
        previous={'code':self.path/'opt-clock','settings':self.path/'etc-clock','service':self.path/'clock.service'}
        previous['code'].mkdir();(previous['code']/'bot.py').write_text('old clock')
        previous['settings'].mkdir();(previous['settings']/'config.json').write_text('same identity')
        previous['service'].write_text('old service')
        backup=self.path/'backup';backup.mkdir()
        with patch.object(install,'LEGACY_PATHS',previous),patch.object(install,'service',return_value=False),patch.object(install,'run'):
            install.retire_clock(backup)
            self.assertTrue(all(not p.exists() for p in previous.values()))
            self.assertEqual('old clock',(backup/'previous-clock/code/bot.py').read_text())
            install.restore_clock_files(backup)
            self.assertTrue(all(p.exists() for p in previous.values()))
            self.assertEqual('same identity',(previous['settings']/'config.json').read_text())
    def test_failed_cutover_restores_settings_and_restarts_previous_clock(self):
        root=self.path/'opt';data=self.path/'data';config=self.path/'etc/config.json';backups=self.path/'backups';unit=self.path/'unit.service'
        root.mkdir();data.mkdir();config.parent.mkdir()
        original=dict(schema=1,community_edition=True,port=8098,clock=dict(exclude_uids=[]),password_hash='same-hash',session_secret='same-secret')
        config.write_text(json.dumps(original),encoding='utf-8')
        store=Store(data/'panel.db');store.put('clan_preserve',dict(group=49,room=123))
        release=root/'releases/1.0.0';release.mkdir(parents=True)
        (release/'VERSION').write_text('1.0.0');(release/'ts3-panel.service').write_text('new unit')
        calls=[]
        def service(action,name='ts3-panel.service',required=True):
            calls.append((action,name));return action=='is-active' and name=='ts3-saat-botu.service'
        with patch.multiple(install,ROOT=root,CONFIG=config,DATA=data,BACKUPS=backups,UNIT=unit), \
             patch.object(install,'stage',return_value=release),patch.object(install,'expand_permissions'), \
             patch.object(install,'run'),patch.object(install,'ownership'),patch.object(install,'link_release'),patch.object(install,'prepare_modules'), \
             patch.object(install,'service',side_effect=service),patch.object(install,'health',side_effect=RuntimeError('health failed')):
            with self.assertRaisesRegex(RuntimeError,'health failed'):install.install(update=True)
        self.assertEqual(original,json.loads(config.read_text()))
        self.assertEqual(dict(group=49,room=123),Store(data/'panel.db').get('clan_preserve'))
        self.assertIn(('start','ts3-saat-botu.service'),calls)
        self.assertIn(('disable','ts3-panel.service'),calls)
        self.assertEqual(1,len(list(backups.glob('*/panel.db'))))
