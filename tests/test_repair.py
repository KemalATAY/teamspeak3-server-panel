import copy
import datetime as dt
import json
import csv
from pathlib import Path
import install
from unittest.mock import Mock, patch
from test_panel import Fixture, FakeQuery, client
from ts3panel.engine import Context
from ts3panel.query import QueryError
from ts3panel.audio import AudioError
from ts3panel.voice import sync
from ts3panel.provision import prepare
from ts3panel.access import required_powers, verify_effective,verify_grant_limits,set_group_permissions


class ReplayQuery(FakeQuery):
    def execute(self,verb,*flags,**params):
        if verb=='channellist':
            return list(self.channels.values())
        return super().execute(verb,*flags,**params)


class Repair(Fixture):
    def context(self,seconds=0):
        return Context(self.engine,self.query,self.clients,self.channels,self.now+dt.timedelta(seconds=seconds))

    def test_support_helper_follows_visitor_and_returns_when_visitor_leaves(self):
        settings=self.registry['helper'].defaults();settings['channel']=16
        self.clients['u1']['cid']=11
        self.store.put('support_sessions',{'u1':11})
        with patch('ts3panel.modules.helper.sync',return_value=dict(connected=True)) as call:
            self.registry['helper'].process(self.context(),settings)
            self.assertEqual(11,call.call_args.args[1]['channel'])
            self.clients['u1']['cid']=10
            self.registry['helper'].process(self.context(2),settings)
            self.assertEqual(16,call.call_args.args[1]['channel'])
        self.assertEqual({},self.store.get('support_sessions'))

    def test_connecting_music_bot_is_not_moved_or_reconfigured_in_a_loop(self):
        bot=dict(id='aka_music',name='Müzik Botu 1',channel=11,enabled=True)
        live=dict(Id=1,Name=bot['id'],Status=1)
        api=Mock()
        api.call.side_effect=lambda *parts,**kwargs: [live] if parts==('bot','list') else dict(live) if parts[:3]==('bot','connect','template') else None
        self.config['clock']['voice_port']=9987
        with patch('ts3panel.voice.AudioClient',return_value=api):
            self.assertFalse(sync(self.context(),bot)['connected'])
            configured=sum(c.args[:3]==('settings','bot','set') for c in api.call.call_args_list)
            self.assertFalse(sync(self.context(6),bot)['connected'])
        self.assertEqual(configured,sum(c.args[:3]==('settings','bot','set') for c in api.call.call_args_list))
        self.assertFalse(any(c.args[:2]==('bot','move') for c in api.call.call_args_list))
        self.assertEqual([],self.moves())

    def test_voice_error_remains_visible_during_retry_backoff(self):
        self.config['clock']['voice_port']=9987
        bot=dict(id='aka_music',name='Müzik Botu 1',channel=11,enabled=True)
        api=Mock();api.call.side_effect=AudioError('Connection refused')
        with patch('ts3panel.voice.AudioClient',return_value=api):
            with self.assertRaisesRegex(AudioError,'Connection refused'):sync(self.context(),bot)
            with self.assertRaisesRegex(AudioError,'Connection refused'):sync(self.context(6),bot)
        self.assertEqual(1,api.call.call_count)

    def test_only_authenticated_native_identity_receives_voice_group_and_target_room(self):
        self.config.update(voice_group=77);self.config['clock']['voice_port']=9987
        bot=dict(id='aka_music',name='Müzik Botu 1',channel=11,enabled=True)
        api=Mock()
        def call(*parts,**kwargs):
            if parts==('bot','list'):return [dict(Id=1,Name=bot['id'],Status=2)]
            if parts==('bot','info','client'):return dict(Uid='u1',Id=1)
        api.call.side_effect=call
        with patch('ts3panel.voice.AudioClient',return_value=api):sync(self.context(),bot)
        self.assertEqual(11,self.clients['u1']['cid'])
        self.assertIn(('servergroupaddclient',dict(sgid=77,cldbid=1)),self.query.calls)
        self.assertTrue(self.clients['u1']['is_bot'])

    def test_same_nickname_cannot_impersonate_a_native_bot_to_receive_permissions(self):
        self.config.update(voice_group=77);self.config['clock']['voice_port']=9987
        self.clients['u1']['name']='Müzik Botu 1'
        bot=dict(id='aka_music',name='Müzik Botu 1',channel=11,enabled=True)
        api=Mock()
        api.call.side_effect=lambda *parts,**kwargs: [dict(Id=1,Name=bot['id'],Status=2)] if parts==('bot','list') else dict(Uid='different-native-uid',Id=1) if parts==('bot','info','client') else None
        with patch('ts3panel.voice.AudioClient',return_value=api):sync(self.context(),bot)
        self.assertFalse(any(v=='servergroupaddclient' for v,p in self.query.calls))
        self.assertEqual([],self.moves())

    def test_a_broken_music_bot_does_not_prevent_the_other_bot_from_connecting(self):
        settings=self.registry['music'].defaults()
        settings['bots']=[dict(id='aka_a',name='A',channel=11,enabled=True),dict(id='aka_b',name='B',channel=12,enabled=True)]
        api=Mock();api.call.return_value=[]
        with patch('ts3panel.modules.music.AudioClient',return_value=api),patch('ts3panel.modules.music.sync',side_effect=[AudioError('A failed'),dict(id='aka_b',connected=True)]) as call:
            with self.assertRaises(AudioError):self.registry['music'].process(self.context(),settings)
        self.assertEqual(2,call.call_count)

    def test_setup_creates_missing_rooms_once_and_activates_features(self):
        query=ReplayQuery(self.channels)
        self.channels[10]['channel_flag_default']='1'
        prepare(query,self.config,self.store,self.registry,audio_ready=True,activate=True)
        states=self.store.modules()
        for name in ('clock','helper','music','afk','clans','rooms','support','welcome'):
            self.assertTrue(states[name]['enabled'],name)
        self.assertNotEqual(states['support']['config']['waiting'],states['support']['config']['destination'])
        self.assertEqual(5,states['rooms']['config']['empty_seconds'])
        self.assertEqual(1,len(states['music']['config']['bots']))
        count=sum(v=='channelcreate' for v,p in query.calls)
        prepare(query,self.config,self.store,self.registry,audio_ready=True,activate=True)
        self.assertEqual(count,sum(v=='channelcreate' for v,p in query.calls))

    def test_setup_preserves_user_rooms_bot_names_and_control_lists(self):
        query=ReplayQuery(self.channels)
        self.enable('support',waiting=15,destination=16)
        self.enable('helper',channel=16,name='Özel Destek')
        self.enable('afk',channel=13,fallback=10)
        self.enable('rooms',lobby=14)
        self.enable('music',bots=[dict(id='aka_custom',name='Benim Botum',channel=11,enabled=True,control_uids=['my-uid'],inherit=False)])
        before=copy.deepcopy(self.store.modules()['music']['config']['bots'])
        prepare(query,self.config,self.store,self.registry,audio_ready=True,activate=True)
        self.assertEqual(before,self.store.modules()['music']['config']['bots'])
        self.assertEqual('Özel Destek',self.store.modules()['helper']['config']['name'])
        self.assertFalse(any(v=='channelcreate' for v,p in query.calls))

    def test_install_never_adds_an_owner_and_preserves_configured_exemptions(self):
        self.store.put('general',dict(ignore_uids=[],ignore_groups=[]))
        query=ReplayQuery(self.channels)
        prepare(query,self.config,self.store,self.registry,activate=True)
        self.assertEqual([],self.store.get('general')['ignore_uids'])
        self.store.put('general',dict(ignore_uids=['example-local-owner'],ignore_groups=[]))
        self.store.log('settings','Genel istisnalar güncellendi.')
        prepare(query,self.config,self.store,self.registry,activate=True)
        self.assertEqual(['example-local-owner'],self.store.get('general')['ignore_uids'])

    def test_personal_room_lobby_does_not_inherit_afk_and_clan_exemptions(self):
        self.store.put('general',dict(ignore_uids=['u1'],ignore_groups=[]))
        self.enable('rooms',lobby=14)
        self.clients['u1']['cid']=14;self.tick()
        self.assertGreaterEqual(self.clients['u1']['cid'],500)

    def test_welcome_retries_failed_delivery_without_counting_the_visit_twice(self):
        self.enable('welcome');self.tick(first=True)
        self.clients={};self.tick(1);self.clients={'u1':client()}
        original=self.query.execute;failed=[True]
        def execute(verb,*flags,**params):
            if verb=='sendtextmessage' and failed[0]:
                failed[0]=False
                raise QueryError(verb,dict(id='2568',msg='insufficient client permissions',failed_permid='204'))
            return original(verb,*flags,**params)
        self.query.execute=execute
        self.tick(2)
        self.assertIn('u1',self.store.get('welcome_pending'))
        self.assertEqual(1,self.store.get('visit:u1')['count'])
        self.tick(12)
        self.assertEqual({},self.store.get('welcome_pending'))
        self.assertEqual(1,self.store.get('visit:u1')['count'])
        self.assertIn('[b]',''.join(self.messages()))

    def test_helper_message_failure_falls_back_to_query(self):
        self.engine.helper_connected=True
        api=Mock();api.call.side_effect=AudioError('native client not ready')
        with patch('ts3panel.audio.AudioClient',return_value=api):
            self.assertTrue(self.context().private(self.clients['u1'],'Hoş geldiniz'))
        self.assertEqual(['Hoş geldiniz'],self.messages())

    def test_clan_move_retries_after_permission_failure_without_rejoining(self):
        self.enable('clans',routes=[dict(group=49,channel=11,priority=10,name='Orion')])
        self.tick(first=True);self.clients={};self.tick(1);self.clients={'u1':client()}
        original=self.query.execute;failed=[True]
        def execute(verb,*flags,**params):
            if verb=='clientmove' and failed[0]:
                failed[0]=False
                raise QueryError(verb,dict(id='2568',msg='insufficient client permissions'))
            return original(verb,*flags,**params)
        self.query.execute=execute;self.tick(2)
        self.assertIn('u1',self.store.get('clan_pending'))
        self.tick(3);self.assertEqual(11,self.clients['u1']['cid'])
        self.assertEqual({},self.store.get('clan_pending'))

    def test_actual_permissions_are_checked_instead_of_trusting_config(self):
        query=Mock();query.execute.return_value=[dict(permvalue='75')]
        with self.assertRaisesRegex(ValueError,'i_client_move_power: 75, gereken 100'):
            verify_effective(query,dict(i_client_move_power=100))

    def test_permissions_adapt_to_custom_protected_users_and_channels(self):
        query=Mock()
        def execute(verb,*flags,**params):
            return {'servergrouplist':[dict(sgid='49')],
                    'channelgrouplist':[dict(cgid='9')],
                    'channelgrouppermlist':[dict(permsid='i_channel_needed_delete_power',permvalue='450')],
                    'servergrouppermlist':[dict(permsid='i_client_needed_move_power',permvalue='700')],
                    'channellist':[dict(cid='11')],
                    'channelpermlist':[dict(permsid='i_channel_needed_join_power',permvalue='350'),dict(permsid='i_channel_needed_delete_power',permvalue='450')],
                    'clientlist':[dict(client_type='0',client_database_id='1')],
                    'clientpermlist':[dict(permsid='i_client_needed_private_textmessage_power',permvalue='800')]}[verb]
        query.execute.side_effect=execute
        powers=required_powers(query,[],dict(managed={11},joined={11},deletable={11}),budget=1000)
        self.assertEqual(700,powers['i_client_move_power'])
        self.assertEqual(350,powers['i_channel_join_power'])
        self.assertEqual(800,powers['i_client_private_textmessage_power'])
        self.assertEqual(450,powers['i_channel_delete_power'])

    def test_admin_repair_grants_sufficient_powers_without_admin_access_for_voice_bots(self):
        declared=json.loads((Path(install.SOURCE)/'permissions.json').read_text(encoding='utf-8'))
        voice_names={'i_group_needed_member_add_power','i_group_needed_member_remove_power','i_group_needed_modify_power',
                     'i_client_talk_power','i_channel_subscribe_power','i_client_max_channel_subscriptions',
                     'b_client_modify_own_description','b_virtualserver_client_list','b_client_info_view','b_client_ignore_antiflood'}
        rows=[dict(permid=str(i+1),permname=name) for i,name in enumerate(sorted(declared.keys()|voice_names))]
        query=Mock()
        query.__enter__=Mock(return_value=query);query.__exit__=Mock(return_value=False)
        def execute(verb,*flags,**params):
            if verb=='permissionlist':return rows
            if verb=='servergrouplist':return [dict(sgid='49',type='1',name='Protected users')]
            if verb=='servergrouppermlist':return [dict(permsid='i_client_needed_move_power',permvalue='700')]
            if verb=='servergroupadd':return [dict(sgid='77')]
            if verb=='permget':return [dict(permvalue='1000')]
            return []
        query.execute.side_effect=execute
        self.config['clock'].update(query_port=10011,group_id=9,credentials=dict(username='existing_bot',password='existing-secret',dbid=33))
        self.config['installed_permissions']={'i_client_move_power':999999999}
        before=copy.deepcopy(self.config['clock']['credentials'])
        with patch('ts3panel.query.Query',return_value=query),patch('ts3panel.legacy_clock.select_server'), \
             patch('builtins.input',return_value='serveradmin'),patch('getpass.getpass',return_value='transient-admin-secret'), \
             patch.object(install,'atomic'),patch.object(install,'ownership'),patch.object(install,'DATA',self.path):
            install.expand_permissions(self.config,Path(install.SOURCE),force=True)
        assignments=[call.kwargs for call in query.execute.call_args_list if call.args[0]=='servergroupaddperm']
        self.assertTrue(any(p['sgid']==9 and p['permsid']=='i_client_move_power' and p['permvalue']==700 for p in assignments))
        self.assertTrue(any(p['sgid']==9 and p['permsid']=='i_group_member_add_power' and p['permvalue']==1 for p in assignments))
        self.assertTrue(any(p['sgid']==77 and p['permsid']=='i_group_needed_member_add_power' and p['permvalue']==100 for p in assignments))
        self.assertFalse(any(p['sgid']==77 and p['permsid'] in ('i_group_member_add_power','i_permission_modify_power','b_permission_modify_power_ignore') for p in assignments))
        self.assertEqual(before,self.config['clock']['credentials'])
        self.assertNotIn('transient-admin-secret',json.dumps(self.config))

    def test_unrelated_protected_channels_and_query_groups_do_not_inflate_bot_powers(self):
        query=Mock()
        def execute(verb,*flags,**params):
            if verb=='servergrouplist':return [dict(sgid='2',type='2')]
            if verb in ('channelgrouplist','clientlist'):return []
            if verb=='channellist':return [dict(cid='10'),dict(cid='11'),dict(cid='99')]
            if verb=='channelpermlist':
                return [dict(permsid='i_channel_needed_delete_power',permvalue='999999999'),
                        dict(permsid='i_channel_needed_join_power',permvalue='75'),
                        dict(permsid='i_channel_needed_modify_power',permvalue='1')]
            raise AssertionError((verb,params))
        query.execute.side_effect=execute
        powers=required_powers(query,[],dict(managed={10},joined={11},deletable=set()))
        self.assertEqual(100,powers['i_channel_modify_power'])
        self.assertEqual(100,powers['i_channel_delete_power'])
        self.assertEqual(100,powers['i_channel_join_power'])
        self.assertFalse(any(call.args[0]=='channelpermlist' and call.kwargs['cid']==99 for call in query.execute.call_args_list))

    def test_selected_channel_above_admin_limit_stops_before_any_mutation(self):
        query=Mock();query.execute.return_value=[dict(permvalue='100')]
        with self.assertRaisesRegex(RuntimeError,'i_channel_join_power'):
            verify_grant_limits(query,dict(i_channel_join_power=999999999))
        self.assertTrue(all(call.args[0]=='permget' for call in query.execute.call_args_list))

    def test_effective_unlimited_admin_depth_allows_a_finite_depth(self):
        query=Mock()
        query.execute.side_effect=lambda verb,**params:[dict(permvalue='100' if params['permsid']=='i_permission_modify_power' else '-1')]
        verify_grant_limits(query,dict(i_channel_max_depth=10))

    def test_query_with_zero_talk_power_can_grant_voice_permissions(self):
        query=Mock()
        query.execute.side_effect=lambda verb,**params:[dict(permvalue='100' if params['permsid']=='i_permission_modify_power' else '0')]
        verify_grant_limits(query,dict(i_client_talk_power=100))
        self.assertEqual([('permget',)], [call.args for call in query.execute.call_args_list])
        self.assertEqual('i_permission_modify_power',query.execute.call_args.kwargs['permsid'])

    def test_protected_people_do_not_block_setup_for_everyone_else(self):
        query=Mock()
        def execute(verb,*flags,**params):
            if verb=='servergrouplist':return [dict(sgid='61',type='1',name='Korumalı hesaplar')]
            if verb=='servergrouppermlist':return [dict(permsid='i_client_needed_move_power',permvalue='999999999'),dict(permsid='i_client_needed_poke_power',permvalue='999999999')]
            if verb=='channellist':return [dict(cid='11',channel_needed_talk_power='999999')]
            if verb=='channelpermlist':return [dict(permsid='i_client_needed_talk_power',permvalue='999999')]
            return []
        query.execute.side_effect=execute;notices=[]
        powers=required_powers(query,[],dict(managed=set(),joined={11},audible={11}),budget=100,notices=notices)
        self.assertEqual(100,powers['i_client_move_power'])
        self.assertEqual(100,powers['i_client_poke_power'])
        self.assertEqual(100,powers['i_client_talk_power'])
        self.assertEqual(2,len(notices))
        self.assertIn('61 (Korumalı hesaplar)',notices[0])
        self.assertFalse(any(call.args[0] in ('servergroupaddperm','channeladdperm','clientaddperm') for call in query.execute.call_args_list))

    def test_music_talker_grant_is_applied_only_after_identity_verification_and_move(self):
        self.config.update(voice_group=77);self.config['clock']['voice_port']=9987
        self.channels[11]['channel_needed_talk_power']='200'
        bot=dict(id='aka_music',name='Müzik Botu 1',channel=11,enabled=True)
        api=Mock()
        api.call.side_effect=lambda *parts,**kwargs:[dict(Id=1,Name=bot['id'],Status=2)] if parts==('bot','list') else dict(Uid='u1',Id=1) if parts==('bot','info','client') else None
        with patch('ts3panel.voice.AudioClient',return_value=api):
            sync(self.context(),bot,ensure_talk=True)
            sync(self.context(6),bot,ensure_talk=True)
        move=self.query.calls.index(('clientmove',dict(clid=1,cid=11)))
        grant=self.query.calls.index(('clientedit',dict(clid=1,client_is_talker=1)))
        self.assertLess(move,grant)
        self.assertEqual(1,sum(verb=='clientedit' for verb,p in self.query.calls))

    def test_unverified_client_cannot_receive_music_talker_grant(self):
        self.config['clock']['voice_port']=9987
        bot=dict(id='aka_music',name='Müzik Botu 1',channel=11,enabled=True)
        api=Mock()
        api.call.side_effect=lambda *parts,**kwargs:[dict(Id=1,Name=bot['id'],Status=2)] if parts==('bot','list') else dict(Uid='different-uid',Id=1) if parts==('bot','info','client') else None
        with patch('ts3panel.voice.AudioClient',return_value=api):sync(self.context(),bot,ensure_talk=True)
        self.assertFalse(any(verb=='clientedit' for verb,p in self.query.calls))

    def test_authenticated_admin_bot_can_move_itself_when_query_move_is_protected(self):
        self.config.update(voice_group=77);self.config['clock']['voice_port']=9987
        bot=dict(id='aka_music',name='Müzik Botu 1',channel=11,enabled=True)
        api=Mock()
        api.call.side_effect=lambda *parts,**kwargs:[dict(Id=1,Name=bot['id'],Status=2)] if parts==('bot','list') else dict(Uid='u1',Id=1) if parts==('bot','info','client') else None
        original=self.query.execute
        def execute(verb,*flags,**params):
            if verb=='clientmove':raise QueryError(verb,dict(id='2568',msg='insufficient client permissions',failed_permid='204'))
            return original(verb,*flags,**params)
        self.query.execute=execute
        with patch('ts3panel.voice.AudioClient',return_value=api):sync(self.context(),bot,ensure_talk=True)
        self.assertIn(77,self.clients['u1']['groups'])
        api.call.assert_any_call('bot','move',11,scope='aka_music')
        self.assertEqual(11,self.clients['u1']['cid'])

    def test_connected_query_does_not_hide_a_disconnected_visible_bot(self):
        from ts3panel.web import create_app
        self.enable('helper',channel=16)
        self.enable('music',bots=[dict(id='aka_music',name='Müzik Botu 1',channel=11,enabled=True)])
        self.engine.snapshot['connected']=True
        app=create_app(self.config,self.store,self.registry,self.engine)
        app.testing=True
        web=app.test_client()
        status=web.get('/health').json
        self.assertTrue(status['connected']);self.assertFalse(status['voice_ready'])
        self.assertEqual(2,status['voices_expected']);self.assertEqual(0,status['voices_connected'])
        self.engine.helper_connected=True
        self.store.put('music_status',dict(bots=[dict(id='aka_music',connected=True)]))
        self.assertTrue(web.get('/health').json['voice_ready'])

    def test_one_protected_person_does_not_stop_afk_for_other_people(self):
        self.enable('afk',channel=13,fallback=10,delay=0)
        self.clients={'u1':client(muted=True),'u2':client(uid='u2',clid=2,muted=True)}
        original=self.query.execute
        def execute(verb,*flags,**params):
            if verb=='clientmove' and params['clid']==1:
                raise QueryError(verb,dict(id='2568',msg='insufficient client permissions',failed_permid='204'))
            return original(verb,*flags,**params)
        self.query.execute=execute
        self.tick()
        self.assertEqual(10,self.clients['u1']['cid'])
        self.assertEqual(13,self.clients['u2']['cid'])
        self.assertIn('u1',self.store.get('movement_blocks'))
        self.assertEqual({},self.store.get('module_error:afk',{}))
        self.query.execute=original
        self.tick(1)
        self.assertEqual(13,self.clients['u1']['cid'])
        self.assertEqual({},self.store.get('movement_blocks'))

    def test_unchanged_permissions_are_not_rewritten(self):
        query=Mock();query.execute.return_value=[dict(permsid='i_client_move_power',permvalue='100',permnegated='0',permskip='1')]
        set_group_permissions(query,55,dict(i_client_move_power=100),'Bot')
        self.assertEqual(1,query.execute.call_count)

    def test_permission_failure_names_the_exact_permission_and_value(self):
        query=Mock()
        def execute(verb,*flags,**params):
            if verb=='servergrouppermlist':return []
            raise QueryError(verb,dict(id='2570',msg='insufficient permission modify power'))
        query.execute.side_effect=execute
        with self.assertRaisesRegex(RuntimeError,'i_channel_join_power=100'):
            set_group_permissions(query,55,dict(i_channel_join_power=100),'Bot')
