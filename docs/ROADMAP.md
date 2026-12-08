# Acceptance plan

## Before making the repository public

- Repeat private delivery, reconnect and Wipe in the packaged EXE with owned phones.
- Verify public Bitchat group A ↔ two dedicated radios/bridges ↔ group B in both directions.
- Verify one private Bitchat peer ↔ one selected radio node, with PKI and no fallback.
- Exercise public/private administrator chats while either relay is active; switch/freeze/resume routes under traffic.
- Run sustained phone background/sleep, rotating-address, adapter-restart and radio-outage tests.
- Physically test Meshtastic BLE/COM only when those transports are connected and authorized.

## Engineering improvements

- Surface finite-buffer eviction and queue expiry without message bodies.
- Define multipart radio text instead of shortening oversized public text.
- Extract codecs and transport orchestration from bridge.py behind narrow interfaces.
- Add anonymized captured fixtures, transitive dependency locking and a hardware compatibility matrix.

Keep the project bridge-first. Administrator chats stay independent, with the GUI as the only interactive front end. Publication stays private until the owner explicitly requests otherwise.

## Completed in preview.4

Continuous discovery; protected persistent identity; bounded private ingress; receipt-driven private retry; dedicated Settings; tray/login/notifications/AC-aware sleep; opt-in encrypted Bluetooth public history; signed QR with live proof; optional Tor/custom relays; independent Nostr geochat and QR-bound private internet contacts; removal of interactive CLI.

## Next acceptance work

Preview.6 adds explicit embedded Tor, signed component updates, progressive DNS-SD discovery, changing PhoneAPI heartbeats, packet/ACK and geochat statistics, dirty-aware Settings and uniform monospace tabs. Continue real network, phone and radio acceptance after the offline and packaged checks. A successful native process/control test does not establish Tor connectivity through every local network.

Validate the new discovery and GATT-cache policy against both owned phones across sleep and adapter restart; exercise QR and private relay compatibility with official phones; run the complete two-site radio path. Then add media, automatic favorites exchange, encrypted durable private outbox and reviewed relay-directory refreshes. Geochat-to-LoRa forwarding remains out of scope.
