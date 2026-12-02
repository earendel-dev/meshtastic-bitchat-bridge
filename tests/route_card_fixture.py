"""Build checked radio cards without a radio connection or network traffic."""
from base64 import b64encode


def apply_radio_card(page, *, peer=None, channel=None):
    """Read a synthetic radio and click the same Use button as the desktop operator."""
    card = page.dashboard.nodes['primary']
    selection = page.transport or dict(kind='tcp', target='192.0.2.1', label='Test radio')
    card.add_devices([selection])
    card.endpoint.setCurrentIndex(card.endpoint_index(selection))
    state = dict(connected=True, radio_id=10, radio_name='Test radio',
        nodes=[] if peer is None else [dict(id=peer, name='Test recipient', key=b64encode(b'k' * 32).decode())],
        channels=[] if channel is None else [dict(index=channel, name='PRIMARY', fingerprint='fixture')])
    card.result(state)
    card.peer.setCurrentIndex(card.peer.findData(peer))
    card.channel.setCurrentIndex(card.channel.findData(channel))
    card.use.click()
    return card
