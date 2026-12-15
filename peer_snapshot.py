"""One immutable neighbor view for all desktop pages; advertisements are hints."""
import safe_text


def is_named_peer(record):
    """Accept only identified participants with a nonempty verified nickname."""
    name = safe_text.plain(record.get('nickname'), limit=64).strip()
    fallback = '@' + str(record.get('peer') or '')[:8]
    return bool(name) and record.get('verified') is not False and record.get('nickname_known', name != fallback)


def neighbors(records, candidates, connected, connecting, now):
    """Return named authenticated nearby participants for the shared rosters."""
    result = {}
    known_addresses = set()
    for peer, record in records.items():
        item = dict(record, verified=True)
        recent = now - record.get('last_seen', 0) < 120
        item['state'] = ('online' if peer in connected else 'connecting' if record.get('target') in connecting
                         else 'detected' if recent else 'offline')
        result[peer] = item
        known_addresses.update(value for value in (record.get('address'), record.get('target')) if value)
    for candidate in candidates:
        address, peer = candidate.get('target'), candidate.get('peer')
        if now - candidate.get('last_seen', 0) > 45 and address not in connecting:
            continue
        if peer in result:
            item = result[peer]
            for key in ('address', 'rssi'):
                if candidate.get(key) is not None:
                    item[key] = candidate[key]
            if item['state'] != 'online':
                item['state'] = 'connecting' if address in connecting else 'detected'
                item['target'] = address
        elif address not in known_addresses:
            result[peer or address] = dict(candidate, verified=False,
                state='connecting' if address in connecting else 'detected')
    order = {'online': 0, 'connecting': 1, 'detected': 2, 'offline': 3}
    return tuple(sorted((item for item in result.values() if is_named_peer(item)), key=lambda item: (
        order.get(item.get('state'), 3), str(item.get('nickname') or item.get('peer') or item.get('target')))))
