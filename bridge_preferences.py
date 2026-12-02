"""Discard obsolete public-route preferences without changing administrator identity or chats."""
import copy


def private_chat(value):
    """Accept only an explicit numeric unicast radio recipient."""
    node = value.get('node') if isinstance(value, dict) and value.get('kind') == 'dm' else None
    return dict(kind='dm', node=node) if type(node) is int and 0 < node < 0xffffffff else None


def private_choices(values):
    """Remove public drafts and require fresh endpoint choice for an obsolete profile."""
    result = copy.deepcopy(values) if isinstance(values, dict) else {}
    settings = result.get('sync') if isinstance(result.get('sync'), dict) else {}
    old_public = settings.get('bridge_kind') not in (None, 'private')
    private = settings.get('private') if isinstance(settings.get('private'), dict) else settings
    policy = {key: private[key] for key in ('direction', 'mode', 'interval') if key in private}
    policy['bridge_kind'] = 'private'
    policy['private_enabled'] = settings.get('private_enabled', True) is True
    if settings.get('version') == 2:
        from public_bridge import PublicSettings
        from dataclasses import asdict
        policy.update(version=2, public=asdict(PublicSettings.read(settings.get('public'))))
    result['sync'] = policy
    if old_public:
        for key in ('phone', 'phone_confirmed', 'confirmed_phones', 'chat'):
            result.pop(key, None)
    else:
        result['chat'] = private_chat(result.get('chat'))
    return result


def normalize_config(values):
    """Return supported configuration with no public bridge policy or broadcast target."""
    result = copy.deepcopy(values)
    for key in ('bitchat_forward', 'bitchat_sources', 'forward_sources', 'full_sync', 'meshtastic_channel'):
        result.pop(key, None)
    result['chat'] = private_chat(result.get('chat'))
    if result.get('gui_session'):
        session = result['gui_session'] if isinstance(result['gui_session'], dict) else {}
        policy = session.get('sync') if isinstance(session.get('sync'), dict) else {}
        if policy.get('bridge_kind') == 'public':
            result['chat'] = None
        result['gui_session'] = private_choices(session)
    return result
