"""Display saved contacts and observed participants without assigning them trust."""
import re

import bridge
from i18n import tr
from PySide6.QtCore import Signal
from .base import Page
from .blocklist import BlocklistPage
from relay_blocklist import RelayBlocklist
from ..contact_book import ContactBook, radio_contact_rows
from ..core import events as ev


def contact_rows(contacts, live=(), blocked=()):
    """Combine saved identity records; enrich endpoints only when the signing identity still matches."""
    records = {peer: dict(item) for peer, item in contacts.items()
               if isinstance(item, dict) and re.fullmatch('[0-9a-fA-F]{16}', str(peer))}
    observed = {item.get('peer'): item for item in live if isinstance(item, dict)
                and re.fullmatch('[0-9a-fA-F]{16}', str(item.get('peer')))
                and item.get('verified') is not False}
    also_visible = {item['peer']: item for item in blocked}
    also_visible.update(observed)
    rows = []
    for peer, saved in {**also_visible, **records}.items():
        is_saved = peer in records
        current = observed.get(peer, {})
        signing = saved.get('signing_pub')
        if isinstance(signing, bytes) and current.get('signing_pub') == signing:
            record = dict(saved, **{key: current[key] for key in ('address', 'target', 'state') if current.get(key)})
        else:
            record = saved
        address = record.get('address') or record.get('target') or ''
        if not re.fullmatch(r'(?i)([0-9a-f]{2}:){5}[0-9a-f]{2}', address):
            address = None
        rows.append(dict(key=peer, name=record.get('nickname') or '@' + peer[:8],
            added_at=saved.get('added_at'), device=None, address=address,
            verified=bool(saved.get('identity_verified')), connected=current.get('state') == 'online',
            fingerprint=bridge.peer_fingerprint(signing) if isinstance(signing, bytes) else '',
            signing_key=signing.hex() if isinstance(signing, bytes) else '',
            blockable=isinstance(signing, bytes) and len(signing) == 32, note=saved.get('note', ''),
            saved=is_saved,
            deletable=is_saved or (bool(current) and current.get('state') == 'offline'
                                   and not any(item['peer'] == peer for item in blocked))))
    return rows


class ContactsPage(Page):
    """Show saved participants with explicit identity-bound deletion requests."""
    title = 'Contacts'
    radioBlockRequested = Signal(str, bool)

    def __init__(self, session, runtime, choices, radio_nodes=lambda: ()):
        """Read saved choices from the window without initiating discovery or marking peers verified."""
        super().__init__(session)
        self.runtime = runtime
        self.choices = choices
        self.radio_nodes = radio_nodes
        self.live = ()
        self.book = ContactBook(tr)
        self.book.layout().setContentsMargins(0, 0, 0, 0)
        self.book.refreshRequested.connect(self.refresh_contacts)
        self.body.addWidget(self.book, 1)
        self.blocklist = BlocklistPage(runtime)
        self.blocklist.hide()
        self.body.addWidget(self.blocklist)
        self.book.blockRequested.connect(self._block)
        self.book.saveNoteRequested.connect(self._save_note)
        self.refresh_contacts()

    def _observed(self):
        """Combine the current bridge picker and authenticated nearby snapshots."""
        rows = self.choices()
        if isinstance(rows, dict):
            rows = rows.get('known_phones', ())
        return (*rows, *self.live)

    def refresh_contacts(self):
        """Reconcile saved contacts and current observed Bluetooth metadata."""
        if not self.book.pending:
            policy = RelayBlocklist(self.runtime.cfg.relay_blocklist)
            rows = contact_rows(self.runtime.cfg.contact_book or {}, self._observed(), policy.entries())
            participants = [dict(row, blocked=policy.blocked(row['key'],
                bytes.fromhex(row['signing_key']) if row['signing_key'] else None)) for row in rows]
            participants.extend(radio_contact_rows(self.radio_nodes(), self.runtime.cfg.relay_radio_blocks))
            self.book.set_rows(participants)

    def _block(self, contact):
        """Publish the same identity/key-bound forwarding block formerly edited in Blocklist."""
        peer = contact['key']
        if peer.startswith('!'):
            self.radioBlockRequested.emit(peer, not contact.get('blocked'))
            return
        signing_key = contact.get('signing_key')
        if not signing_key:
            return
        current = [*self.runtime.cfg.relay_blocklist, *self._observed()]
        record = self.runtime.cfg.contact_book.get(peer)
        if record:
            current.append(dict(record, peer=peer))
        signing = bytes.fromhex(signing_key)
        record = next((item for item in current
                       if item.get('peer') == peer and item.get('signing_pub') == signing), None)
        if record is None:
            return
        matching = RelayBlocklist([record])
        entries = [row for row in self.runtime.cfg.relay_blocklist
                   if not matching.blocked(row['peer'], row['signing_pub'], row.get('addresses', ()))]
        if not contact.get('blocked'):
            entries.append(record)
        self.blocklist.changed.emit(RelayBlocklist(entries).entries())
        self.refresh_contacts()

    def _save_note(self, contact, note):
        """Persist notes in the existing protected profile, with memory-only sessions kept in RAM."""
        if len(note.encode('utf-8')) > 4096:
            return
        record = self.runtime.cfg.contact_book.get(contact['key'])
        if record is None or (record.get('signing_pub') or b'').hex() != contact['signing_key']:
            self.book.note.setText(tr('Contact identity changed'))
            return
        previous = record.get('note', '')
        record['note'] = note
        try:
            path = self.runtime.cfg.config_path
            if path and not self.runtime.cfg.privacy_mode:
                cfg = bridge.load_config(path)
                cfg['contact_book'] = self.runtime.cfg.contact_book
                bridge.save_config(path, cfg)
        except (OSError, ValueError, bridge.secure_config.ConfigError):
            record['note'] = previous
            self.book.note.setText(tr('Unable to save notes'))
            return
        self.book.note_saved(contact['key'], note)
        self.book.note.setText(tr('Notes saved'))

    def on_event(self, event):
        """Use current identity-bound snapshots without retaining broadcast discovery candidates."""
        if isinstance(event, ev.ClientStateEvent):
            self.live = (*event.peers, *event.neighbors)
            self.blocklist.on_event(event)
            self.refresh_contacts()

    def clear_profile(self):
        """Drop cached names and addresses during Wipe or a privacy-mode identity replacement."""
        self.live = ()
        self.book.set_rows([])
