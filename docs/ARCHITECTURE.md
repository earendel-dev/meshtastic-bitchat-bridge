# Architecture

meshtastic-bitchat-bridge's primary responsibility is relay between two Bitchat groups. Administrator chats are independent views of its local Bitchat endpoint.

```mermaid
flowchart LR
  Phones[Bitchat phones] <-->|BLE central / peripheral| Client[One Bitchat runtime]
  Client <--> Private[Private administrator conversations]
  Client <--> Public[Public administrator chat]
  Client <-->|One selected route| Relay[Relay policy and route buffers]
  Relay <--> Radio[Meshtastic transport]
  Client --> Status[Three text status sections]
  Relay --> Status
```

One asyncio worker owns the Bitchat runtime, device identities, Noise sessions and queues. Qt receives immutable events on its own thread. Starting/stopping a relay attaches/detaches the radio without recreating the client. Both chat views remain available under either route.

`peer_snapshot.py` merges retained authenticated contacts with expiring Bluetooth hints internally; only contacts with a verified nickname enter the shared neighbor view. All three participant lists use `PeerRoster`, with ten visible rows, local filtering and escaped details. The public roster is read-only. A private checkbox chooses the viewed conversation; bridge binding has its own identity confirmation. Advertisements alone do not authorize either operation.

`bridge.py` contains the shared public wire/LoRa engine and transport adapters. `gui/core/desktop.py` owns the persistent desktop lifecycle. `windows_peripheral.py` adapts incoming Windows subscriptions to the same packet pipeline; outgoing connections use Bleak. Writes are serialized per endpoint. Each identity has one preferred logical link, avoiding duplicate-role Noise races.

`bitchat_noise.py` handles authenticated sessions/replay checks; `bitchat_stream.py` bounds encrypted partial streams; `bitchat_wire.py` bounds compression; `private_route.py` checks radio PKI prerequisites; `conversation_history.py` isolates sealed chat events by full ID; `sync_policy.py` defines direction and timing.

Only the active route forwards. Route signatures include kind, peer, radio endpoint and selected node/channel. Inactive queues are frozen. Random route tokens reject delayed callbacks; profile changes are serialized; stop/Wipe invalidate pending transitions. Wipe also invalidates event generations.

Native callbacks capture bounded requests and deferrals, then post work to the owner loop. WinRT requests complete on success, failure, cancellation or capacity rejection. Shutdown stops advertising, unregisters callbacks, closes sessions and clears queues/keys. Unsupported incoming roles leave outgoing discovery available.

The trusted computer administrator can inspect the process. Process ACL/anti-debug tricks are intentionally absent. File protection and protocol encryption have explicit, separate roles.

Administrator chat sends use the Bitchat outbox only, independently of the bridge route. Relay profiles are selected on the Bridge tab; private conversation views have no LoRa switch. Radio health sends local zero-nonce heartbeats immediately and every five seconds while the relay is running. Stream startup uses the SDK wake sequence; disconnected sleeping hardware cannot be guaranteed remotely reachable.

`RelayBlocklist` contains immutable identity/key/MAC lookup sets built from the DPAPI-protected configuration. `may_forward` and `_buffer_text` reject blocked authors independently of synchronization mode. The radio sender checks again immediately before writing a previously queued entry. Private relay delivery uses the same policy; administrator chat/control messages do not. Active and frozen Bitchat relay histories are pruned when the policy changes. Global Wipe resets the policy.

`AnonymousJournal` is a thread-safe 5,000-event/2 MiB ring containing sanitized strings only. The build generates a literal logging call-site allowlist from the AST. Arbitrary free-form and third-party messages retain only component/call-site metadata; dynamic values become per-process HMAC aliases. Exception capture excludes messages, locals and full paths. Qt renders the ring as plain text. Explicit export writes a snapshot; uncaught Python errors and GUI stalls may overwrite one anonymous error file. There is no periodic disk journal or forced-exit checkpoint.

## Preview.4 services

`phone_discovery.py` maintains native scanning independently of serialized attachment, caps routing hints and keeps per-address failure backoff. Signed announcements alone create named roster entries. `private_ingress.py` bounds private work and fairly serializes each peer. Pending private deliveries require receipts and survive transient writes with a stable message ID.

`client_identity.py` persists both key seeds only inside the protected profile. The default per-user path and `gui/instance.py` share identity across executable locations and reject concurrent use of one profile. Wipe changes the profile generation and rejects stale chat/settings requests.

`app_preferences.py`, `desktop_integration.py` and `public_history.py` implement desktop behavior independently of bridge routes. `identity_verification.py` implements signed QR plus live Noise proof. Camera/image decoding stays separate from device transport.

`internet_settings.py`, `location_channels.py`, `nostr_envelope.py` and `internet_client.py` implement optional internet transport using the native Nostr SDK. Tor applies to every relay connection with no direct fallback. Geo identities are per-cell. Neither internet transport nor its chat view has a Meshtastic reference. Administrator private internet messages also bypass bridge queues. The internet service starts separately so a network failure does not prevent BLE startup.
