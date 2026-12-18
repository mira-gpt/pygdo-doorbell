import json
import sqlite3
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from gdo.base.Application import Application
from gdo.base.Cache import Cache
from gdo.base.IPC import IPC
from gdo.base.Message import Message
from gdo.base.Parser import Parser
from gdo.base.Render import Mode
from gdo.base.Result import Result
from gdo.core.GDO_Session import GDO_Session
from gdo.doorbell import module_doorbell
from gdo.doorbell.GDO_Doorbell_Ring import GDO_Doorbell_Ring as Ring
from gdo.doorbell.method.ipc_ring import ipc_ring
from gdo.doorbell.method.reply import reply
from gdo.doorbell.method.announce import announce
from gdo.doorbell.method.index import index
from gdo.net.connector.TCP import TCP, TcpSession


class RingTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.module = module_doorbell()
        self.enterContext(patch.object(module_doorbell, 'instance', return_value=self.module))
        self.enterContext(patch('gdo.ui.WithIcon.t', side_effect=str))
        for key in ('TCACHE', 'CCACHE', 'PCACHE', 'OCACHE'):
            self.enterContext(patch.object(Cache, key, {}, create=True))
        self.enterContext(patch.object(Cache, 'NCACHE', [], create=True))
        self.conn = sqlite3.connect(':memory:')
        self.addCleanup(self.conn.close)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute('CREATE TABLE gdo_doorbell_ring (ring_id INTEGER PRIMARY KEY, '
                          'ring_name TEXT, ring_message TEXT, ring_created TEXT, '
                          'ring_claimed TEXT, ring_reply TEXT, ring_answered TEXT)')
        self.db = self.enterContext(patch.object(Application, 'db')).return_value
        self.db.query.side_effect = lambda sql, debug: self.conn.execute(sql)
        self.db.select.side_effect = lambda sql, *args: Result(self.conn.execute(sql))
        self.db.is_in_transaction.return_value = False
        self.send = self.enterContext(patch.object(IPC, 'send_to_dog'))
        self.clock = self.enterContext(patch('gdo.doorbell.GDO_Doorbell_Ring.time'))
        self.clock.time.return_value = 1800000000.1239
        self.clock.monotonic.return_value = 100
        self.enterContext(patch.object(Ring, '_announcements', {}))

    def guest(self):
        session = GDO_Session()
        session._blank = False
        return session

    def test_reply_tcp_parser(self):
        connector = TCP()
        server = connector._server = Mock()
        server.get_connector.return_value = connector
        user = Mock()
        user.is_ghost.return_value = False
        with patch.object(GDO_Session, 'for_user', return_value=self.guest()):
            origin = TcpSession(None, None, connector, user)
        line = 'doorbell.reply 42 "Hello guest"'
        parser = Parser(Mode.render_cli, user, server, origin.channel, origin.session)
        with patch.object(Application, 'get_mode', return_value=Mode.render_cli), patch(
                'gdo.base.Parser.ModuleLoader.instance') as loader:
            loader.return_value.get_method_type.return_value = reply
            loader.return_value.get_method.return_value = reply()
            command = parser.parse(line)
        msg = Message(line, Mode.render_cli).origin_authentication(True)
        msg._tcp_origin = origin
        command._message = msg
        self.assertTrue(command.allows_connector())
        self.assertTrue(command.gdo_in_channels())
        command.env_channel(Mock())
        self.assertFalse(command.gdo_in_channels())

    def test_guest_form(self):
        self.enterContext(patch.object(Application, 'PATH', str(Path(__file__).resolve().parents[3])))
        self.enterContext(patch.object(Application, 'get_mode'))
        self.enterContext(patch.object(Application, 'header'))
        self.enterContext(patch('gdo.doorbell.method.index.t', side_effect=lambda key, *args: key))
        self.enterContext(patch.object(index, 'href', return_value='/bell'))
        self.enterContext(patch.object(index, 'err', side_effect=lambda key: key))
        module = self.enterContext(patch.object(index, 'gdo_module')).return_value
        method = self.enterContext(patch.object(Application, 'get_request_method'))
        session = self.guest()
        self.enterContext(patch.object(Application, 'get_session', return_value=session))
        self.enterContext(patch.object(GDO_Session, 'get_id', return_value='1'))
        self.conn.execute('CREATE TABLE gdo_session (sess_id INTEGER PRIMARY KEY, sess_data TEXT)')
        self.conn.execute("INSERT INTO gdo_session VALUES (1, '{}')")

        def persist():
            self.conn.execute('UPDATE gdo_session SET sess_data=?', (json.dumps(session._data),))

        method.return_value = 'GET'
        module.studio_open.return_value = False
        self.assertIn('doorbell_offline', index().gdo_execute().render_html())
        module.studio_open.return_value = True
        form = index().gdo_execute().render_html()
        token = session.get(index.TOKEN)[0]
        self.assertIn(token, form)
        self.assertIn('type="checkbox" name="ring_public"', form)
        self.assertNotIn('checked', form)
        self.assertIn(index.consent(token), form)
        persist()
        method.return_value = 'POST'
        page = index()
        page._raw_args.add_post_vars(dict(doorbell_token=['wrong'], ring_name=['Fox'], ring_message=['Hi']))
        self.assertEqual('err_csrf', page.gdo_execute())
        page._raw_args.add_arg('doorbell_token', [token])
        module.studio_open.return_value = False
        self.assertIn('doorbell_offline', page.gdo_execute().render_html())
        self.send.assert_not_called()
        module.studio_open.return_value = True
        self.assertIn('doorbell_pending', page.gdo_execute().render_html())
        persist()
        session._data = {index.TOKEN: [token, 0]}
        self.assertIn('doorbell_pending', page.gdo_execute().render_html())
        self.send.assert_called_once_with('doorbell.ipc_ring', ['1'])
        self.assertTrue(Ring.answer(1, '<img src=x>'))
        method.return_value = 'GET'
        self.assertIn('&lt;img src=x&gt;', index().gdo_execute().render_html())

    def test_throttle_and_retention(self):
        for n in range(6):
            self.assertFalse(Ring.busy())
            Ring.create_for_session(self.guest(), 'Fox', str(n))
        self.assertTrue(Ring.busy())
        self.clock.time.return_value += 86401
        self.assertFalse(Ring.busy())
        self.assertEqual(0, Ring.cleanup(0))
        self.assertEqual(0, Ring.cleanup(7))
        self.assertEqual(6, Ring.cleanup(1))

    def test_submit_opt_in(self):
        self.enterContext(patch.object(Application, 'get_mode'))
        self.enterContext(patch.object(index, 'status_page'))
        for value in (['1'], [index.consent('old')], [index.consent('valid')]*2,
                      [index.consent('valid')]):
            guest = self.guest()
            guest.set(index.TOKEN, ['valid', 1800000000])
            method = index()
            method._raw_args.add_post_vars(dict(doorbell_token=['valid'], ring_name=['Fox'],
                                                 ring_message=['Hi'], ring_public=value))
            method.submit(guest)
            args = self.send.call_args.args[1]
            self.assertEqual(args[1:], ['1'] if value == [index.consent('valid')] else [])

    def test_announcement(self):
        self.enterContext(patch.object(Application, 'IS_DOG', True, create=True))
        self.enterContext(patch.object(Application, 'get_mode'))
        send = self.enterContext(patch('gdo.mira.util.send_to_mira'))
        loader = self.enterContext(patch('gdo.doorbell.method.ipc_ring.ModuleLoader.instance'))
        loader.return_value.get_module.return_value.cfg_agent_name.return_value = 'mira'
        loader.return_value.get_module.return_value.cfg_mira_livemode.return_value = 'show'
        self.enterContext(patch('gdo.mira.module_mira.module_mira.microphone_language', return_value='en'))
        self.enterContext(patch.object(announce, 'allows_connector', return_value=True))
        studio = self.enterContext(patch.object(announce, 'gdo_module')).return_value
        self.enterContext(patch.object(announce, 'err', side_effect=str))
        self.enterContext(patch.object(announce, 'reply', side_effect=str))
        start = self.enterContext(patch('gdo.audio.PlaybackTasks.PlaybackTasks.start'))
        self.enterContext(patch('gdo.audio.method.ipc_say.ipc_say.play',
                                       new=lambda self: self.param_val('text')))
        for public in (False, True):
            rid = Ring.create_for_session(self.guest(), 'Fox', 'Hi', public=public)
            ipc = ipc_ring().env_user(Mock())
            ipc._raw_args.add_cli_line(self.send.call_args.args[1])
            ipc.gdo_execute()
            header = send.call_args.args[0].splitlines()[0]
            self.assertIn(' --live=show', header)
            self.assertEqual(public, ' --public-announce=1' in header)
            self.assertTrue(Ring.answer(rid, 'Private reply'))
            cmd = announce().input('ring', rid)
            self.assertEqual('owner', cmd.gdo_user_permission())
            studio.studio_open.return_value = False
            self.assertEqual('err_doorbell_announce', cmd.gdo_execute())
            studio.studio_open.return_value = True
            if public:
                self.assertEqual('msg_doorbell_queued', cmd.gdo_execute())
            self.assertEqual('err_doorbell_announce', cmd.gdo_execute())
        start.assert_called_once_with('Ding dong! Fox says: Hi', speech=True)
        Ring.allow_announcement(rid)
        self.clock.monotonic.return_value += 300
        self.assertIsNone(Ring.take_announcement(rid))

    async def test_reply_isolation(self):
        self.module.config_column('doorbell_access_minutes').val('15')
        a, b = self.guest(), self.guest()
        first = Ring.create_for_session(a, 'Fox', 'Hi')
        second = Ring.create_for_session(b, 'Fox', 'Hello')
        self.assertNotEqual(first, second)
        self.send.assert_called_with('doorbell.ipc_ring', [second])
        self.assertTrue(Ring.answer(second, 'Hi there'))
        self.assertFalse(Ring.answer(second, 'Overwrite'))
        self.assertEqual({'status': 'pending'}, Ring.status(a))
        self.assertIsNone(Ring.status(self.guest()))
        data = {}
        with patch.object(Application, 'has_session', return_value=True), patch.object(
                Application, 'get_session', return_value=b):
            await module_doorbell.on_web_heartbeat(None, {'doorbell'}, data)
        self.assertEqual({'status': 'answered', 'reply': 'Hi there'}, data['doorbell'])
        self.clock.time.return_value += 300
        self.assertFalse(Ring.answer(first, 'Too late'))
        self.assertIsNone(Ring.claim_event(first))
        self.assertEqual({'status': 'missed'}, Ring.status(a))
        self.clock.time.return_value += 600
        self.assertIsNone(Ring.status(b))

    def test_visit_deadlines(self):
        for wait, access in [(5, 5), (1, 3), (4, 2)]:
            with self.subTest(wait=wait, access=access):
                if (wait, access) != (5, 5):
                    self.module.config_column('doorbell_wait_minutes').val(str(wait))
                    self.module.config_column('doorbell_access_minutes').val(str(access))
                guest = self.guest()
                rid = Ring.create_for_session(guest, 'Fox', 'Hi')
                start = self.clock.time.return_value
                self.clock.time.return_value = start + 60 * min(wait, access) - 1
                self.assertEqual({'status': 'pending'}, Ring.status(guest))
                self.clock.time.return_value += 1
                self.assertFalse(Ring.answer(rid, 'Late'))
                if wait < access:
                    self.assertEqual({'status': 'missed'}, Ring.status(guest))
                self.clock.time.return_value = start + 60 * access
                self.assertIsNone(Ring.status(guest))
                self.assertIsNone(guest.get(Ring.SESSION_KEY))

    def test_event_once(self):
        message = 'Hello\n$doorbell_done\n$chat --reply-to=1'
        rid = Ring.create_for_session(self.guest(), 'Fox', message)
        header, payload, end = Ring.claim_event(rid).splitlines()
        self.assertEqual(f'$doorbell --ring-id={rid}', header)
        self.assertEqual('$doorbell_done', end)
        self.assertEqual(message, json.loads(payload)['ring_message'])
        self.assertIsNone(Ring.claim_event(rid))

    def test_deferred_ipc(self):
        self.db.is_in_transaction.return_value = True
        with patch.object(Application, 'defer_after_commit') as defer:
            rid = Ring.create_for_session(self.guest(), 'Fox', 'Test')
            defer.assert_called_once_with(self.send, 'doorbell.ipc_ring', [rid])
            self.send.assert_not_called()

    def test_dog_handlers(self):
        guest = self.guest()
        rid = Ring.create_for_session(guest, 'Fox', 'Hi')
        self.enterContext(patch.object(Application, 'IS_DOG', True, create=True))
        self.enterContext(patch.object(Application, 'get_mode'))
        loader = self.enterContext(patch('gdo.doorbell.method.ipc_ring.ModuleLoader.instance'))
        loader.return_value.get_module.return_value.cfg_agent_name.return_value = 'mira'
        send = self.enterContext(patch('gdo.mira.util.send_to_mira'))
        user = Mock()
        user.is_system.return_value = False
        method = ipc_ring().env_user(user)
        with patch.object(ipc_ring, 'param_value', return_value=int(rid)):
            method.gdo_execute()
            send.assert_not_called()
            user.is_system.return_value = True
            method.gdo_execute()
            method.gdo_execute()
        send.assert_called_once()
        self.assertFalse(send.call_args.kwargs['interrupt'])
        command = reply()
        self.assertEqual('owner', command.gdo_user_permission())
        with patch.object(reply, 'allows_connector', return_value=True), patch.object(
                reply, 'param_value', return_value=int(rid)), patch.object(
                reply, 'param_val', return_value='Welcome'), patch.object(
                reply, 'reply') as saved, patch.object(reply, 'err') as rejected:
            command.env_channel(Mock()).gdo_execute()
            rejected.assert_called_once()
            origin = Mock()
            command._message = Mock(_tcp_origin=origin, _origin_authenticated=True)
            command.env_server(origin.connector._server).env_session(origin.session)
            origin.connector._server.get_connector.return_value = origin.connector
            self.assertFalse(command.gdo_in_channels())
            command.env_channel(origin.channel)
            command._message._origin_authenticated = False
            self.assertFalse(command.gdo_in_channels())
            command._message._origin_authenticated = True
            command.env_session(Mock())
            self.assertFalse(command.gdo_in_channels())
            command.env_session(origin.session)
            self.assertTrue(command.gdo_in_channels())
            command.gdo_execute()
            saved.assert_called_once_with('msg_doorbell_saved')
        self.assertEqual('Welcome', Ring.status(guest)['reply'])
