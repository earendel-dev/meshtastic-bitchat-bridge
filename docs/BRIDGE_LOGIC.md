# Administrator radio ownership — preview.11

Radio chat and the private bridge lease one SDK connection for the same explicit endpoint. Their message histories and send paths remain separate. An administrator channel send is not a public bridge profile. Tests exercise the actual bridge adapter, shared connection teardown, PKI handoff arguments, stale recipients, encrypted history isolation and radio-card chaos.

# Private-only bridge contract — preview.9

The executable exposes one selected Bitchat participant and one explicit PKI radio recipient. Public forwarding profiles, public radio channel selectors and all-author rules have been removed. Administrator public/private/location chats remain independent.

The desktop runtime rejects public profiles and non-unicast destinations before opening a radio. Policy application cannot revive a public draft. Protected configuration loading and saving remove obsolete public settings without deleting identities or administrator data. The old public worker and its two-column settings page are retired.

Tests cover all nine private direction/timing combinations, exact peer identity, PKI handoff, wrong recipient, changed keys, stale callbacks, frozen private queues, one-shot boundaries, configuration migration and administrator independence. Older generic packet-handler tests are protocol-library checks and do not expose a public route in the application.

## Historical preview.8 audit

The following records the previous implementation and the fixes that preceded removal of the public bridge. Public route combinations described here are no longer supported by the executable.

## Bridge logic verification — preview.8

The checks exercise the actual forwarding handlers and desktop route owner with deterministic transport adapters. They do not transmit public Bluetooth or LoRa messages.

## Direction and timing

| Applied direction | Bitchat → Meshtastic | Meshtastic → Bitchat |
| --- | --- | --- |
| To Bitchat | Disabled | Enabled |
| To Meshtastic | Enabled | Disabled |
| Both | Enabled | Enabled |

Each direction is checked with automatic, interval (`manual` internally) and explicit one-shot synchronization. Automatic forwarding submits new eligible arrivals; interval forwarding waits until due; one-shot forwarding waits for the button and does not submit the same retained item twice.

The public route matrix covers all 27 direction/timing/source-policy combinations. Source policies are the bound phone, exactly the selected phones, and all eligible authenticated authors. The selected-phone set does not implicitly include the bound phone. This source filter controls Bitchat-to-radio admission; a public Bitchat broadcast remains visible to public chat participants.

The private desktop matrix covers all nine direction/timing combinations. Each case checks the exact selected Bitchat peer, Meshtastic destination and use of PKI encryption. Public administrator sends and unrelated private conversations do not enter the route. Existing tests cover public/private frozen buffers, late receipts, wrong peers, changed keys and administrator independence.

## Corrections found by this audit

- Radio airtime pacing previously yielded without rechecking author or direction permission. Pending work is now checked again after pacing and immediately before SDK submission.
- Changing an automatic radio queue to interval or one-shot could retain the previous automatic authorization. Those submissions now return to encrypted history and wait for the newly applied policy. Returning to automatic releases eligible retained work without requiring another phone arrival.
- A direction change during a phone-bound batch could allow remaining entries to continue. Batch loops now stop when their policy changes.
- Incoming direct radio packets were filtered by sender but did not require the connected radio as recipient. DM forwarding now requires the actual local node ID. Rejected packets do not consume the duplicate-cache identity.

A packet already submitted to the SDK cannot be recalled by a later settings change. The tests establish authorization before handoff, not remote delivery or arbitrary-duration physical-link reliability.

## Evidence

The complete offline suite passes 326 tests. Focused cases are in `tests/test_sync_policy.py` and `tests/test_desktop_client.py`, including a stop/restart into one-shot mode with both forwarding queues populated and a button-time snapshot shared by both forwarding directions. Other unchanged tests cover protected storage, route isolation, replay rejection, delivery receipts, radio health, local internet fixtures and GUI interaction. Frozen startup and shutdown are checked separately for the release executable.
