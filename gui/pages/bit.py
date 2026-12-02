"""Text status for the two independent chat views and the optional relay."""
from collections import deque
import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QSizePolicy

from i18n import tr
from ..core import events as ev
from ..status_text import status_text
from .base import Page


class BitPage(Page):
    title = 'Status'
    subtitle = ''

    def __init__(self, session, parent=None):
        """Initialize Bit Page state and its owned resources."""
        super().__init__(session, parent)
        self.head.hide()
        self._client = None
        self._bridge_state = 'stopped'
        self._bridge_snapshot = None
        self._profile = 'public'
        self._peer = ''
        self._private_at = self._public_at = None
        self._last_error = ''
        runtime = getattr(session, 'session', None)
        self._geo = dict(getattr(runtime, '_last_internet_stats', {}) or {})
        self._lines = deque(maxlen=6)
        self.sections = {}
        for key, title in [('private', 'Private conversations'), ('public', 'Public chat'),
                           ('geo', 'Location channels'), ('bridge', 'Bridge')]:
            heading = QLabel(tr(title))
            heading.setStyleSheet('font-weight: 600;')
            self.body.addWidget(heading)
            text = QLabel()
            text.setTextFormat(Qt.TextFormat.PlainText)
            text.setWordWrap(True)
            text.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            text.setObjectName('Muted')
            self.sections[key] = text
            self.body.addWidget(text)
            self.body.addSpacing(12)
        self._render()

    @property
    def is_busy(self):
        """Report the current is busy condition for Bit Page."""
        return False

    def set_profile(self, kind, peer=''):
        """Update profile and synchronize dependent Bit Page state."""
        self._profile, self._peer = kind, peer
        self._render()

    def set_engine_state(self, name):
        """Update engine state and synchronize dependent Bit Page state."""
        self._bridge_state = name
        self._render()

    def on_core_state(self, name):
        """Update controls for the engine lifecycle transition."""
        self.set_engine_state(name)

    def on_state(self, state):
        """Render the current engine snapshot without changing routing."""
        self._bridge_snapshot = state
        self._render()

    def on_event(self, event):
        """Consume a runtime event and update this view on the Qt thread."""
        if isinstance(event, ev.InternetEvent) and event.kind == 'stats':
            self._geo = dict(event.values)
        elif isinstance(event, ev.ClientStateEvent):
            self._client = event
        elif isinstance(event, ev.ChatMessageEvent):
            if event.private:
                self._private_at = event.timestamp
            else:
                self._public_at = event.timestamp
        elif isinstance(event, ev.LogEvent):
            self._lines.append(event.text)
            if event.level == ev.Level.ERROR:
                self._last_error = event.text
        elif isinstance(event, ev.ForwardedEvent):
            self._lines.append(tr('Submitted to transport: {count}', count=event.count))
        self._render()

    @staticmethod
    def _activity(stamp):
        """Format a session timestamp or the localized no-activity state."""
        return time.strftime('%H:%M:%S', time.localtime(stamp)) if stamp else tr('No activity yet')

    def _render(self):
        """Render the current state for Bit Page."""
        client = self._client
        connected = bool(client and client.connected)
        state = status_text('online' if connected else 'offline')
        peer_count = len(client.peers) if client else 0
        private = [tr('Bluetooth: {state}', state=state),
                   tr('Known participants: {count}', count=peer_count),
                   tr('Secure sessions: {count}', count=client.private_sessions if client else 0),
                   tr('Pending messages: {count}', count=client.private_pending if client else 0),
                   tr('Last activity: {time}', time=self._activity(self._private_at))]
        public = [tr('Bluetooth: {state}', state=state),
                  tr('Connected phones: {count}', count=len(client.phones) if client else 0),
                  tr('Incoming Bluetooth: {state}', state=tr('enabled') if client and client.advertising else tr('disabled')),
                  tr('Pending messages: {count}', count=client.public_pending if client else 0),
                  tr('Last activity: {time}', time=self._activity(self._public_at))]
        if client and client.client_error:
            private.append(tr('Last error: {error}', error=client.client_error))
            public.append(tr('Last error: {error}', error=client.client_error))
        states = {'running': 'running', 'starting': 'connecting', 'stopping': 'stopping', 'stopped': 'stopped'}
        relay = [status_text(states.get(self._bridge_state, 'stopped'))]
        snapshot = self._bridge_snapshot
        active = self._bridge_state in ('running', 'starting')
        if snapshot and active:
            direction = dict(to_bitchat=tr('To Bitchat'), to_meshtastic=tr('To Meshtastic'), both=tr('Both directions'))
            mode = dict(automatic=tr('Automatic'), manual=tr('Manual'), once=tr('Once'))
            labels = {peer.peer_id: peer.label for peer in snapshot.peers}
            sources = tr('All participants') if snapshot.forward_mode == 'all' else (
                snapshot.bound_label if snapshot.forward_mode == 'bound' else
                ', '.join(labels.get(peer, '@' + peer[:8]) for peer in snapshot.sources))
            relay.extend([tr('Private conversation') if self._profile == 'private' else tr('Public chat'),
                          snapshot.radio_detail, snapshot.chat_target,
                          direction.get(snapshot.sync_direction, snapshot.sync_direction),
                          mode.get(snapshot.sync_mode, snapshot.sync_mode) +
                          (f' · {snapshot.sync_interval} s' if snapshot.sync_mode == 'manual' else ''),
                          tr('Sources: {sources}', sources=sources or tr('Not selected'))])
            relay.extend([tr('Radio: {state}', state=status_text('online' if snapshot.radio_connected else 'offline')),
                          tr('To LoRa: {count}', count=snapshot.counts.bitchat_to_lora),
                          tr('To Bitchat: {count}', count=snapshot.counts.lora_to_bitchat)])
            if self._profile == 'private' and self._peer:
                relay.append(self._peer)
            metrics = snapshot.radio_metrics
            if metrics:
                relay.extend([tr('Packet attempts: {count}', count=metrics.get('attempts', 0)),
                              tr('Submitted to radio: {count}', count=metrics.get('submitted', 0)),
                              tr('Confirmed by ACK: {count}', count=metrics.get('confirmed', 0)),
                              tr('Errors / no ACK: {failed} / {unconfirmed}', failed=metrics.get('failed', 0), unconfirmed=metrics.get('unconfirmed', 0)),
                              tr('Pending ACK: {count}', count=metrics.get('pending', 0)),
                              tr('Last send: {time}', time=self._activity(metrics.get('last_sent_at')))])
                elapsed = metrics.get('last_send_ms')
                relay.append(tr('Radio handoff: {value}', value=f'{elapsed:.0f} ms' if elapsed is not None else tr('No data')))
                load = metrics.get('channel_utilization')
                relay.append(tr('Reported channel utilization: {value}', value=f'{load:.1f}%' if load is not None else tr('No data')))
        if self._last_error and active:
            relay.append(tr('Last error: {error}', error=self._last_error))
        geo = self._geo
        geo_state = dict(disabled=tr('Disabled'), online=tr('Online'), connecting=tr('Connecting'),
                         waiting_tor=tr('Waiting for Tor'), not_joined=tr('Not selected'))
        geo_lines = [geo_state.get(geo.get('status', 'disabled'), tr('Not ready')),
                     tr('Channel: {channel}', channel=geo.get('cell') or tr('Not selected')),
                     tr('Relay connections: {connected}/{total}', connected=geo.get('connected', 0), total=geo.get('total', 0)),
                     tr('Messages sent / received: {sent} / {received}', sent=geo.get('sent', 0), received=geo.get('received', 0)),
                     tr('Send errors: {count}', count=geo.get('failed', 0)),
                     tr('Last activity: {time}', time=self._activity(geo.get('last_activity')))]
        if geo.get('last_error'):
            geo_lines.append(tr('Location channel operation failed. Check internet and relay settings.'))
        self.sections['private'].setText('\n'.join(private))
        self.sections['public'].setText('\n'.join(public))
        self.sections['bridge'].setText('\n'.join(filter(None, relay)))
        self.sections['geo'].setText('\n'.join(geo_lines))
