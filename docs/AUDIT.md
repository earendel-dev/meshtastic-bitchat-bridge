## Preview.6 transport verification — 2026-11-16

The offline suite has 318 passing tests. New checks exercise real loopback TCP I/O, the changing heartbeat nonce and wraparound, inbound inactivity, ACK/NACK/timeout/late-response counters, passive DNS-SD cancellation, progressive results without TCP probes, second-radio fallback coverage, pending Settings edits and equal translated tab dimensions. Existing protocol, protected-profile, route-isolation, lifecycle and randomized GUI tests remain included.

Tor verification includes the actual bundled daemon's configuration parser for direct, obfs4, Snowflake and WebTunnel; disabled-network startup, cookie-authenticated control, Windows process-job ownership and work-directory removal; cancellation/restart and failed-wait cleanup. A loopback-only bridge launches the real lyrebird child from a private directory with spaces, verifies process-tree termination and retries cleanup while Windows releases cwd handles. This caught and corrected executable quoting that configuration-only checks had missed. Real RSA/OpenPGP fixture signatures test authorized subkeys, tampering, wrong authority, weak hashes, expiry and historical verification. Fault injection covers signature rejection before extraction, ACL failure, atomic-selector failure/resume and installed-file modification. The reviewed upstream Expert Bundle signature was checked separately against the pinned authority.

Real local TLS/SOCKS fixtures verify remote hostname delivery, explicit routing despite proxy environment variables, failed-proxy no-direct-fallback, response size/content-encoding bounds and redirect policy. A separate live Snowflake check reached 100% bootstrap, completed HTTPS through its actual SOCKS listener (Google HTTP 204, Cloudflare HTTP 404 to HEAD; approximately 4.6 seconds each), accepted NEWNYM and removed the owned runtime directory after shutdown. These results establish one tested network path, not universal transport availability, relay reachability or a guaranteed IP change. Direct Tor did not bootstrap within the deadline in this network. Bridge and local chats remain independent of this optional transport.

The four language layouts were rendered and inspected at the larger startup size and compact fallback size. Function documentation changes were checked for executable AST equivalence. No physical radio connection, pairing, radio text traffic or public chat messages were required by this update. Earlier two-site, phone-background and sustained hardware acceptance limitations remain.

## Preview.5 privacy verification — 2026-11-15

Password protection adds an authenticated AES-256-GCM layer under DPAPI; the password-derived Argon2id key wraps a random profile key. Tests independently unwrap DPAPI, reject incorrect passwords/tampering, verify history protection, migration without downgrade, and rollback after an injected write failure. Wipe blocks stale writers and waits for native search/runtime shutdown; accepted Wipe is terminal. Tests cover a modal dialog, cleanup failure and memory-only history expiry. No device traffic is required by these checks.

The full offline suite has 271 passing tests, including the previous protocol, SDK/SOCKS and chaotic-interaction cases. Packaged checks exercise the actual KDF and Qt Wipe lifecycle using disposable fixtures. This is engineering verification, not a third-party security audit or proof of forensic erasure. SSD/OS copies, backups, exports, native SDK copies and other participants are outside cleanup guarantees. Real-device and two-site reliability limits from preview.4 still apply.

# Code review — 0.0.0-preview.3

Date: 2026-11-14. This is an engineering review and limited hardware verification, not a security certification.

| Area | Assessment | Evidence / remaining work |
| --- | --- | --- |
| Message routing | Improved | Explicit routes, random ownership tokens, frozen per-conversation buffers, no private broadcast fallback; physical two-site acceptance still needed |
| Connection lifecycle | Preliminary | Persistent client, incoming/outgoing roles, bounded retries, serialized writes and explicit cleanup; sustained phone/background tests pending |
| Private security | Standard primitives, limited validation | Noise XX, independent AEAD/handshake counterpart, static-key/ID binding, replay window, PKI radio guard; no independent security audit |
| Architecture | Usable separation, debt remains | Client lifecycle and small protocol modules separated; bridge.py remains a large legacy engine |
| Tests | Behavior-focused | Wrong identities, same names, replay, early receipts, stale callbacks, Wipe, two-way pipelines and native boundaries; mocks are not hardware evidence |
| Usability | Simplified | Bridge-first filing-card tabs; shared ten-row neighbor rosters, local name/ID/MAC filtering, escaped tooltips; public roster is read-only; owner acceptance continues |
| Documentation | Explicit scope | Bridge-first purpose, administrator chat independence, encryption boundaries and finite-buffer limits |
| Packaging | Reproducible local process | Pinned primary dependencies, isolated DLL search path, EXE smoke checks and asset digests; transitive dependency locking remains planned |

## Important corrections

- Client mode no longer stops discovery after its first phone, and relay author selection no longer disconnects other conversations.
- Public chat, private conversations and bridge binding share named authenticated contacts, including retained offline contacts. Unnamed advertisements stay internal until a verified nickname arrives and cannot become private recipients or bindings. Public participants have no selection control.
- Windows scan address type is passed explicitly to the connection API when reported.
- Incoming subscriptions become authenticated links only after a verified announce; a relayed announce cannot rename that endpoint.
- One ID does not retain competing incoming/outgoing links. GATT writes from chat, relay and keepalive tasks are serialized.
- Early valid private receipts are accepted before write completion; UI status cannot regress from delivered/read to sent.
- Private text too large for LoRa is retained intact instead of silently shortened.
- Removed custom process DACL/anti-debug restrictions and an invalid memory-lock routine. The latter emptied the working set rather than implementing its documented protection. Global crash-dump registry changes are absent.

## Hardware evidence

Local preview.2 connected to owned radio 746c over TCP and read its power-saving flag as enabled. A 35-second quiet-link check with five-second local heartbeats retained the SDK connected state. This does not establish wake from deep sleep or sustained uptime. No radio text packets or configuration writes were used.

Phones were detected while GATT connections repeatedly timed out. A real Noise handshake was observed. After one authorized host Bluetooth cycle, a real Qt GUI/worker session authenticated a phone, sent one private test message and received its delivery receipt. No public LoRa chat test spam was sent.

This establishes one delivered private message. Long-term reconnects, both phone roles/models, two full bridge instances and the complete two-site path remain acceptance items. Meshtastic BT/COM pairing was deliberately not physically tested. Do not report a year of uptime or universal device support from this result.

The final repeat on 2026-11-14 again observed GATT timeouts and did not obtain an authenticated link or send a message within 120 seconds. The earlier receipt is real evidence of interoperability, but not evidence that the connection problem is resolved. This remains a release-blocking issue for a stable version; this release is explicitly a preliminary diagnostic preview.

The current offline suite passed 213 tests. Coverage includes shared rosters, same-name identity isolation, Wipe, protected blocklist persistence, blocked public/private relay inputs, anonymous diagnostic export and exception snapshots. The chaotic GUI test exercises all 169 ordered pairs of 13 primary actions, followed by 1,600 deterministic random actions with language rebuilds, repeated starts/stops, accepted/cancelled confirmations and resets. Hardware boundaries are replaced in these tests; they are not radio interoperability evidence. Frozen startup and shutdown are checked separately.

In preview.3, a 90-second real desktop-client retry again ended with GATT timeouts, no authenticated named phone and no private delivery receipt. Both owned radios accepted TCP connections. Two owner-authorized direct LoRa messages, one in each direction, were not observed by the receiver within 20 seconds each. No broadcast chat tests were sent. Read-only checks found matching primary channel names/keys and the same reported custom modulation parameters; one radio uses a preset and the other custom mode. Their node databases are asymmetric. These observations do not identify the cause of the failed exchanges, and radio configuration was not changed.

## Next priorities

Current radio flood controls are a bounded 500-entry queue, a default ten-second send interval, stale-entry expiry and duplicate suppression. The owner can lower the interval. There is no per-author admission quota: a valid noisy participant can monopolize queue capacity. These controls are not complete DoS protection and cannot prevent RF jamming. Chat text is plain text; rich-text details escape user-provided markup.

1. Repeat protected private exchange and reconnect/Wipe with the supported phone matrix.
2. Verify both public-group and one-to-one radio routes using dedicated owned nodes/channels.
3. Run a sustained session with phone sleep, address rotation and radio outages.
4. Track radio acknowledgments, overflow and expiry separately from queue admission.
5. Define multipart LoRa delivery and continue extracting the monolithic engine.

The later owner-assisted preview.3 desktop-backend session obtained a real private delivery receipt; the owner confirmed the test message on their phone. A targeted retry for the other phone still timed out before another assisted attempt. This establishes one successful current-backend delivery, not stable connectivity to both phones. Extending the direct radio observation window to three minutes still produced no receiver observations, and one TCP reader reported a remote connection reset. The radio result remains inconclusive about root cause.

A further owner-assisted session authenticated both owned phones using one unchanged desktop identity. Both produced private delivery/read receipts and two incoming private texts were observed. A host Bluetooth off/on cycle was followed by automatic advertisement recovery without changing the client identity. A controlled active-advertisement refresh then disconnected the current subscriber on this adapter. The final policy therefore renews advertising only without connected/subscribed links; active links are never deliberately cycled. Partial advertisement status is degraded rather than reported as fully started. Idle recovery, active-link deferral, stop/cancellation, aborted service and start-grace behavior have dedicated offline tests. Sustained hardware stability remains unproven.

Apple reference review used the saved official BLEService peripheral/central snapshot from 2026-11-13 after fresh GitHub downloads began failing TLS handshakes. It starts advertising after service creation, resumes stopped advertising after unsubscribe/maintenance, and does not periodically rebuild working connections. The Windows implementation now first uses UpdateAdvertisingParameters when active and available, or resumes a stopped advert on the existing service. Unsupported/failed optional updates retain active links and have no stop/recreate fallback. Dedicated tests cover these cases; native parameter-update behavior is not yet established by a successful repeat.

## Preview.4 review and verification

Witchat reference: BarefootJoey/witchat commit `905f17d322752554e077a5a0e774555c38417e50`. The comparison evaluated our implementation and adopted relevant patterns; it was not a security audit of Witchat. Official NostrProtocol.swift was also reviewed directly.

Three pre-change offline probes reproduced defects: signed day-old public packets could be replayed after cache eviction; a private relay was marked delivered after local transport acceptance without a receipt; private receive work could create an unbounded number of tasks. The fixes add live timestamp checks, receipt-driven delivery and bounded fair private ingress. Regression tests use valid signatures, real Noise sessions and dropped/early/wrong-peer receipts.

An additional defect regenerated signing/Noise keys on every normal restart while preserving the nickname. Identity seeds now persist in the protected per-user profile; Wipe rotates them. No custom anti-debug/process access policy was reintroduced.

The full offline suite passed 252 tests before final packaging. This includes real SDK loopback relay and SOCKS integration, encrypted public-history persistence, signed QR images and live challenge binding, all 32 preference combinations, 300 additional settings edits and 1,600 chaotic actions plus ordered primary-action pairs. Frozen checks and source/asset hashes are verified separately during release.

An initial preview.4 hardware session authenticated both owned phones and obtained private delivery receipts from both. A later three-minute repetition produced no authenticated phones and repeated GATT timeouts. These are separate outcomes: the first proves interoperability, the second prevents a stability claim. The final source additionally uses strict service-UUID matching, uncached Windows GATT discovery and duplicate incoming/outgoing endpoint avoidance. No adapter power cycle is performed automatically, and no public LoRa messages were sent for this review.

Internet private envelopes use the deployed Bitchat construction, not generic NIP-44. OpenSSL provides the ECDH x coordinate; outbound encryption selects the even compressed shared-point representation, while inbound tries both prefixes. The official receiver explicitly tries both ECDH parities. Independent known-point vectors exercise both inbound cases; local relay tests exercise complete signed nested envelopes and receipts. Phone-side internet/QR interoperability remains a hardware acceptance item.

Remaining gaps include voice/files, automatic favorites exchange, internet outbox persistence, dynamic relay-directory updates, broader device testing and a sustained two-site radio run. Optional internet defaults off. The release is a diagnostic preview, not a reliability certification.
