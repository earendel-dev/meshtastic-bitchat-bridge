"""Check unapplied preferences, stable tab geometry and text-only runtime status."""
import copy
from concurrent.futures import Future
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import bridge
import i18n
from gui.core.events import ChatMessageEvent, ClientStateEvent, InternetEvent, StateEvent
from gui.core.search import Finder
from gui.core.session import EngineConfig
from gui.meshtastic_chat import MeshtasticChatPage
from gui.pages.chat import ChatPage
from gui.pages.location import LocationPage
from gui.window import MainWindow
from gui.widgets.tor_panel import TorPanel
from qt_test_app import APP


class SettingsRuntimeTests(unittest.TestCase):
    def setUp(self):
        """Build an offline window with no client or device workers."""
        self.language = i18n.language()
        i18n.set_language('en')
        self.window = MainWindow(EngineConfig(), autostart=False, finder=Finder())
        self.settings = self.window.settings

    def tearDown(self):
        """Close timers and restore the process-wide UI language."""
        self.window._quitting = True
        self.window.close()
        self.window.deleteLater()
        APP.processEvents()
        i18n.set_language(self.language)

    def test_apply_is_disabled_until_edits_and_disables_after_revert(self):
        """A clean form never suggests that an unapplied action is pending."""
        page = self.settings
        self.assertFalse(page.apply_button.isEnabled())
        self.assertEqual(page.pending_status.text(), '')
        page.no_storage.toggle()
        self.assertTrue(page.apply_button.isEnabled())
        self.assertIn('Apply', page.pending_status.text())
        page.no_storage.toggle()
        self.assertFalse(page.apply_button.isEnabled())
        self.assertEqual(page.pending_status.text(), '')
        page.tor_panel.exit_country.setText('de')
        self.assertTrue(page.apply_button.isEnabled())
        page.tor_panel.exit_country.clear()
        self.assertFalse(page.apply_button.isEnabled())

    def test_edits_during_apply_remain_pending_after_submitted_values_complete(self):
        """Async completion must not mark later user edits as already saved."""
        page = self.settings
        page.internet_enabled.toggle()
        submitted = copy.deepcopy(page.values())
        page.set_applying(True)
        self.assertFalse(page.apply_button.isEnabled())
        page.tor_panel.exit_country.setText('de')
        page.mark_applied(submitted)
        self.assertTrue(page.apply_button.isEnabled())
        self.assertIn('Unsaved', page.pending_status.text())
        page.tor_panel.exit_country.clear()
        self.assertFalse(page.apply_button.isEnabled())

    def test_bridge_origin_tag_updates_all_chat_composers_and_send_intent(self):
        """One Settings switch updates real composers and sends with per-transport byte limits."""
        controls = self.window.devices.sync.public
        controls.show_nickname.setChecked(False)
        chats = [page for page in self.window.pages if isinstance(page, ChatPage)]
        location = next(page for page in self.window.pages if isinstance(page, LocationPage))
        radio = next(page for page in self.window.pages if isinstance(page, MeshtasticChatPage))
        body = '\U0001f642'
        for page in (*chats, location):
            page.composer.setPlainText(body)
        radio.compose.setPlainText(body)
        controls.show_tag.click()
        for chat in chats:
            self.assertEqual(chat.counter.text(), 'Text 4/246 UTF-8 bytes · tag and nickname 9 bytes')
            chat._runtime = Mock()
            sent = Future()
            sent.set_result(None)
            chat._runtime.send_chat.return_value = sent
            chat._ready = True
            if chat.mode == 'private':
                chat.recipient.addItem('Fixture peer', 'fixture-peer')
                chat.recipient.setCurrentIndex(chat.recipient.count() - 1)
                chat.composer.setPlainText(body)
            chat.composer.setPlainText('a' * 247)
            self.assertFalse(chat.btn_send.isEnabled())
            chat.composer.submit.emit()
            chat._runtime.send_chat.assert_not_called()
            chat.composer.setPlainText(body)
            self.assertTrue(chat.btn_send.isEnabled())
            chat.btn_send.click()
            self.assertEqual(bridge.open_text(chat._runtime.send_chat.call_args.args[0]), '[bridge] ' + body)
        self.assertEqual(location.counter.text(), 'Text 4/4087 UTF-8 bytes · tag and nickname 9 bytes')
        self.assertEqual(radio.count.text(), 'Text 4/191 UTF-8 bytes · tag and nickname 9 bytes')
        location.composer.setPlainText('\u00e9' * 2048)
        self.assertEqual(location.counter.text(),
                         'Text 4096/4087 UTF-8 bytes · tag and nickname 9 bytes\nShorten text by 9 B')
        body = '\u00e9' * 95 + 'a'
        radio.state = dict(connected=True, radio_id='fixture', nodes=[dict(id='!fixture', key='key')])
        with patch.object(radio, '_submit') as submit:
            for target, key in ((dict(kind='channel', index=0), ''),
                                (dict(kind='dm', node='!fixture'), 'key')):
                radio.target = target
                radio.compose.setPlainText(body + 'a')
                self.assertFalse(radio.send.isEnabled())
                self.assertEqual(radio.count.text(),
                                 'Text 192/191 UTF-8 bytes · tag and nickname 9 bytes\nShorten text by 1 B')
                radio._send()
                submit.assert_not_called()
                self.assertEqual(radio.compose.toPlainText(), body + 'a')
                radio.compose.setPlainText(body)
                self.assertTrue(radio.send.isEnabled())
                radio.send.click()
                submit.assert_called_once_with('send', target, '[bridge] ' + body, 'fixture', key)
                submit.reset_mock()
        controls.show_tag.click()
        radio.compose.setPlainText('\U0001f642')
        self.assertEqual(radio.count.text(), 'Text 4/200 UTF-8 bytes · tag and nickname 0 bytes')

    def test_public_transcript_hides_another_gateway_origin_but_keeps_visible_attribution(self):
        chat = next(page for page in self.window.pages if isinstance(page, ChatPage) and page.mode == 'public')
        wrapped = '[MB1:' + 'a' * 24 + ':1/1] [meshtastic] Remote: 👍'
        message = ChatMessageEvent('fixture-public-post', 'fixture-peer', 'Gateway',
                                   bridge.seal_text(wrapped), False, False, 1)
        chat.on_event(message)
        self.assertIn('[meshtastic] Remote: 👍', chat.messages.toPlainText())
        self.assertNotIn('[MB1:', chat.messages.toPlainText())
        self.assertEqual(bridge.open_text(message.sealed), wrapped)

    def test_private_chat_draft_and_completion_stay_with_exact_recipient(self):
        chat = self.window.chat
        chat._runtime = Mock()
        sending = Future()
        chat._runtime.send_chat.return_value = sending
        alice, bob = 'a' * 16, 'b' * 16
        peers = (dict(peer=alice, nickname='Same name'), dict(peer=bob, nickname='Same name'))
        chat.on_event(ClientStateEvent('Test', 'c' * 16, True, peers=peers))
        chat._select_peer(alice)
        chat.composer.setPlainText('Draft for the first contact')
        chat.btn_send.click()
        self.assertEqual(chat._runtime.send_chat.call_args.args[1], alice)

        chat._select_peer(bob)
        self.assertEqual(chat.composer.toPlainText(), '')
        chat.composer.setPlainText('New draft for the second contact')
        sending.set_result(None)
        APP.processEvents()
        self.assertEqual(chat.composer.toPlainText(), 'New draft for the second contact')
        self.assertTrue(chat.btn_send.isEnabled())

        chat.on_event(ClientStateEvent('Test', 'c' * 16, True, peers=peers[:1]))
        self.assertEqual(chat.composer.toPlainText(), '')
        self.assertFalse(chat.btn_send.isEnabled())

    def test_canceled_chat_send_reenables_send_and_keeps_draft(self):
        chat = self.window.public_chat
        runtime = Mock(generation=0, _last_client_state=None)
        runtime.chat_snapshot.return_value = []
        chat.attach_runtime(runtime)
        chat.on_event(ClientStateEvent('Test', 'c' * 16, True))
        sending = Future()
        runtime.send_chat.return_value = sending
        chat.composer.setPlainText('First draft')
        chat.btn_send.click()
        chat.composer.setPlainText('Edited while waiting')
        sending.cancel()
        APP.processEvents()
        self.assertEqual(chat.composer.toPlainText(), 'Edited while waiting')
        self.assertTrue(chat.btn_send.isEnabled())
        self.assertEqual(chat.notice.text(), 'Failed')

        sending = Future()
        runtime.send_chat.return_value = sending
        chat.btn_send.click()
        chat.composer.setPlainText('Next message')
        sending.set_result(None)
        APP.processEvents()
        self.assertEqual(chat.composer.toPlainText(), 'Next message')
        sending = Future()
        runtime.send_chat.return_value = sending
        chat.btn_send.click()
        sending.set_result(None)
        APP.processEvents()
        self.assertEqual(chat.composer.toPlainText(), '')

    def test_location_send_completion_and_cancellation_keep_newer_draft(self):
        page = next(page for page in self.window.pages if isinstance(page, LocationPage))
        page.runtime = Mock()
        page.on_event(InternetEvent('cell', dict(cell='9q8yy')))
        for cancel in (False, True):
            with self.subTest(cancel=cancel):
                future = Future()
                page.runtime.call.return_value = future
                page.composer.setPlainText('Current draft')
                page.send.click()
                self.assertFalse(page.send.isEnabled())
                page.composer.setPlainText('Newer draft')
                if cancel:
                    future.cancel()
                else:
                    future.set_result(None)
                page._poll()
                self.assertEqual(page.composer.toPlainText(), 'Newer draft')
                self.assertTrue(page.send.isEnabled())

    def test_location_draft_and_send_belong_to_the_selected_cell(self):
        """Crossing location audiences drops the old draft, not a later edit."""
        page = next(page for page in self.window.pages if isinstance(page, LocationPage))
        page.runtime = Mock()
        completed = Future()
        page.runtime.call.return_value = completed
        page.on_event(InternetEvent('cell', dict(cell='9q8yy')))
        page.composer.setPlainText('First location draft')
        page.send.click()
        method, cell, sealed = page.runtime.call.call_args.args
        self.assertIs(method, page.runtime.send_location)
        self.assertEqual(cell, '9q8yy')
        self.assertIn('First location draft', bridge.open_text(sealed))

        page.on_event(InternetEvent('cell', dict(cell='9q8yz')))
        self.assertEqual(page.composer.toPlainText(), '')
        page.composer.setPlainText('Second location draft')
        page.on_event(InternetEvent('cell', dict(cell='9q8yz')))
        completed.set_result(None)
        page._poll()
        self.assertEqual(page.composer.toPlainText(), 'Second location draft')
        page.on_event(InternetEvent('cell', dict(cell='')))
        self.assertEqual(page.composer.toPlainText(), '')
        self.assertFalse(page.send.isEnabled())

    def test_canceled_settings_operations_restore_retry_state(self):
        self.settings.internet_enabled.toggle()
        self.settings.set_applying(True)
        self.window._preferences_future = Future()
        self.window._preferences_future.cancel()
        self.window._preferences_applied()
        self.assertTrue(self.settings.apply_button.isEnabled())
        self.assertEqual(self.settings.result.text(), 'Unable to apply application settings.')
        self.settings._verification_future = Future()
        self.settings._verification_future.cancel()
        self.settings._verify_done()
        self.assertIsNone(self.settings._verification_future)
        self.assertEqual(self.settings.verification_result.text(), 'Unable to verify contact')

    def test_discovered_participants_can_be_blocked_without_saving_contacts(self):
        """Drive cached picker phones and radio participants through actual Contacts buttons."""
        page = self.window.contacts_page
        peer = 'a' * 16
        self.window.devices._phone_items = [dict(peer=peer, nickname='Nearby', signing_pub=b'a' * 32, verified=True)]
        self.window.devices._node_items = [dict(label='Radio', target=dict(kind='dm', node=0xa1b2))]
        page.refresh_contacts()
        for key in (peer, '!0000a1b2'):
            page.book.search.setText(key)
            item = next(page.book.list.item(index) for index in range(page.book.list.count())
                        if not page.book.list.item(index).isHidden())
            page.book.list.setCurrentItem(item)
            self.assertTrue(page.book.block.isEnabled())
            self.assertFalse(page.book.delete.isEnabled())
            page.book.block.click()
            self.assertTrue(self.window._bridge._public_author_blocked(key))
        self.assertEqual(self.window._bridge.cfg.contact_book, {})
        self.assertEqual(self.window._bridge.cfg.relay_radio_blocks, ['!0000a1b2'])

    def test_tor_controls_keep_bootstrap_pending_while_check_and_stop_run(self):
        state = dict(status='stopped', running=False)
        methods = {name: Mock() for name in
            ('start_tor', 'stop_tor', 'new_tor_circuit', 'update_tor', 'check_network')}
        futures = {name: Future() for name in methods}
        requests = []

        def call(method, **kwargs):
            name = next(name for name, candidate in methods.items() if candidate is method)
            requests.append((name, kwargs))
            return futures[name]

        runtime = SimpleNamespace(cfg=EngineConfig(internet_settings=dict(enabled=True, tor=True, embedded_tor=True)),
                                  loop=Mock(), _tor=SimpleNamespace(snapshot=lambda: dict(state)),
                                  call=call, **methods)
        panel = TorPanel(runtime)
        self.addCleanup(panel.deleteLater)
        panel.set_applied(False)
        self.assertFalse(panel.start.isEnabled())
        panel.set_applied(True)
        panel.start.click()
        self.assertTrue(panel.stop.isEnabled())
        panel.check_route.setCurrentIndex(panel.check_route.findData('direct'))
        panel.check.click()
        futures['check_network'].set_result(None)
        panel._poll()
        self.assertFalse(panel.start.isEnabled())
        self.assertFalse(panel.update.isEnabled())
        self.assertTrue(panel.stop.isEnabled())
        panel.stop.click()
        self.assertFalse(panel.stop.isEnabled())
        futures['stop_tor'].set_result(None)
        panel._poll()
        self.assertFalse(panel.start.isEnabled())
        futures['start_tor'].cancel()
        panel._poll()
        self.assertTrue(panel.start.isEnabled())
        self.assertFalse(panel._completion_timer.isActive())
        state.update(status='ready', running=True)
        panel._refresh()
        panel.circuit.click()
        futures['new_tor_circuit'].set_result(None)
        panel._poll()
        panel.update.click()
        self.assertEqual(requests, [('start_tor', {}), ('check_network', {'route': 'direct'}),
                                   ('stop_tor', {}), ('new_tor_circuit', {}), ('update_tor', {})])


    def test_tor_button_waits_for_the_client_then_retries_after_a_failed_start(self):
        """The user sees why the button is disabled and can retry a completed failure."""
        start = Mock()
        future = Future()
        runtime = SimpleNamespace(cfg=EngineConfig(internet_settings=dict(enabled=True, tor=True, embedded_tor=True)),
                                  loop=None, start_tor=start, call=Mock(return_value=future))
        panel = TorPanel(runtime)
        self.addCleanup(panel.deleteLater)
        self.assertFalse(panel.start.isEnabled())
        panel.start.click()
        runtime.call.assert_not_called()
        runtime.loop = Mock(is_running=Mock(return_value=True))
        panel._refresh()
        panel.start.click()
        runtime.call.assert_called_once_with(start)
        future.set_exception(RuntimeError('fixture failure'))
        panel._poll()
        self.assertTrue(panel.start.isEnabled())
        self.assertIn('operation failed', panel.status.text())

    def test_all_tor_transports_and_provider_switch_feed_the_applied_settings(self):
        page = self.settings
        panel = page.tor_panel
        self.assertFalse(page.proxy.isEnabled())
        panel.embedded.click()
        self.assertTrue(page.proxy.isEnabled())
        self.assertFalse(panel.transport.isEnabled())
        panel.embedded.click()
        self.assertFalse(page.proxy.isEnabled())
        self.assertTrue(panel.transport.isEnabled())
        for transport in ('auto', 'direct', 'obfs4', 'snowflake', 'webtunnel'):
            panel.transport.setCurrentIndex(panel.transport.findData(transport))
            self.assertEqual(page.values()['internet']['tor_options']['transport'], transport)
        panel.exit_country.setText('DE')
        panel.bridges.setPlainText('webtunnel example.invalid:443')
        panel.auto_update.click()
        self.assertTrue(page.apply_button.isEnabled())
        self.assertEqual(panel.values(), dict(transport='webtunnel', exit_country='DE',
                                              bridges=['webtunnel example.invalid:443'], auto_update=False))

    def test_footer_is_outside_settings_scroll_area(self):
        """Apply and its pending note remain visible when the long form scrolls."""
        page = self.settings
        self.window.show()
        self.window.tabs.setCurrentIndex(self.window.tabs.count() - 1)
        APP.processEvents()
        self.assertTrue(page.fixed_footer.isVisible())
        self.assertTrue(page.fixed_footer.isAncestorOf(page.apply_button))
        self.assertFalse(page.isAncestorOf(page.apply_button))

    def test_all_tabs_keep_readable_titles_and_equal_height_in_each_language(self):
        """Translated titles stay fully readable with consistent clickable tab heights."""
        for language in ('en', 'ru', 'zh', 'fa'):
            i18n.set_language(language)
            self.window._relabel()
            bar = self.window.tabs.tabBar()
            sizes = [bar.tabSizeHint(index) for index in range(bar.count())]
            self.assertEqual(len({size.height() for size in sizes}), 1)
            for index, size in enumerate(sizes):
                self.assertGreaterEqual(size.width(), bar.fontMetrics().horizontalAdvance(bar.tabText(index)) + 20)

    def test_stopped_bridge_shows_only_state_and_geo_stats_have_own_section(self):
        """A stopped bridge cannot expose stale route settings as active state."""
        status = self.window.bit
        status.on_state(StateEvent(radio_detail='test radio', chat_target='test route', radio_metrics={'attempts': 7}))
        status.set_engine_state('stopped')
        self.assertEqual(status.sections['bridge'].text(), 'Stopped')
        status.on_event(InternetEvent('stats', dict(status='online', cell='9q8yy', connected=2, total=5,
                                                  sent=3, received=4, failed=1)))
        self.assertIn('9q8yy', status.sections['geo'].text())
        self.assertIn('2/5', status.sections['geo'].text())
        self.assertIn('3 / 4', status.sections['geo'].text())
        status.set_engine_state('running')
        self.assertIn('test radio', status.sections['bridge'].text())
        self.assertIn('Packet attempts: 7', status.sections['bridge'].text())
        self.assertIn('No data', status.sections['bridge'].text())

    def test_partial_radio_results_do_not_choose_device_or_end_search(self):
        """Passive service announcements can populate the list while scanning continues."""
        page = self.window.radio
        page._radio_busy = page._busy_now = True
        page.on_radios_partial([dict(kind='tcp', target='192.0.2.1', port=4403, label='Test radio')])
        self.assertIsNone(page.transport)
        self.assertTrue(page._radio_busy)
        self.assertTrue(page._busy_now)
        self.assertEqual(len(page._radio_items), 1)
        page.on_radios(page._radio_items)
        self.assertFalse(page._radio_busy)
        self.assertIsNone(page.transport)
