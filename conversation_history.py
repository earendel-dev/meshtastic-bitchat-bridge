"""Bounded, ID-addressed conversation histories containing sealed events only."""
from collections import OrderedDict, deque
from dataclasses import replace


class ConversationHistory:
    def __init__(self, per_conversation=1000, conversations=64):
        """Initialize Conversation History state and its owned resources."""
        self.limit = per_conversation
        self.conversations = conversations
        self._items = OrderedDict()

    def append(self, event):
        """Append one sealed message while enforcing per-conversation retention limits."""
        key = event.peer if event.private else None
        if key not in self._items:
            self._items[key] = deque(maxlen=self.limit)
        self._items.move_to_end(key)
        self._items[key].append(event)
        if len(self._items) > self.conversations:
            self._items.popitem(last=False)

    def extend(self, events):
        """Restore message entries through the same bounded append path."""
        for event in events:
            self.append(event)

    def conversation(self, peer=None):
        """Return only entries belonging to the specified cryptographic peer."""
        return tuple(self._items.get(peer, ()))

    def update_status(self, message_id, peer, status):
        """Advance the matching message status without regressing a receipt."""
        events = self._items.get(peer, ())
        ranks = {'pending': 0, 'sent': 1, 'delivered': 2, 'read': 3}
        for index in range(len(events) - 1, -1, -1):
            event = events[index]
            if event.message_id != message_id or not event.outgoing:
                continue
            current = event.status
            if (current in ('delivered', 'read') and status == 'failed'
                    or current in ranks and status in ranks and ranks[status] < ranks[current]):
                return current
            events[index] = replace(event, status=status)
            return status
        return None

    def __iter__(self):
        """Iterate retained entries in their stored order."""
        return iter(sorted((event for events in self._items.values() for event in events),
                           key=lambda event: event.timestamp))

    def clear(self):
        """Discard retained entries for the selected scope."""
        self._items.clear()

    def expire_before(self, timestamp):
        """Remove message entries older than the session retention cutoff."""
        for key, items in list(self._items.items()):
            kept = [event for event in items if event.timestamp >= timestamp]
            if kept:
                self._items[key] = deque(kept, maxlen=self.limit)
            else:
                del self._items[key]

    def __bool__(self):
        """Report whether retained entries are available."""
        return bool(self._items)
