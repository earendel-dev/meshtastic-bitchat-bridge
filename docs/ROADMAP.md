# Acceptance plan

## Hardware acceptance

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

Keep the project bridge-first. Administrator chats stay independent, with the GUI as the only interactive front end.
