# Compatibility

Target: Windows 10/11 x64. Windows 7 is unsupported. A Bluetooth adapter must support BLE; incoming connections additionally require its Windows peripheral role. Device models are not hard-coded as an allowlist.

| Path | Implemented / automated evidence | Physical evidence |
| --- | --- | --- |
| Public Bitchat v1/v2 | Independent signed fixtures, lengths, compression, fragments and stream assembly | Full two-site delivery pending |
| Private Noise text | XX handshake, independent AEAD, replay/key binding and TLV tests | One real private message delivery receipt |
| Multiple BLE links | Continued discovery, per-endpoint write serialization, duplicate-ID role handling | Sustained multi-phone run pending |
| Incoming Windows role | Adapter capability, service publication, bounded request lifecycle and MTU handling | Service active in real GUI; successful phone exchange observed |
| Radio Wi-Fi | Recovery/queue tests; a real node channel query previously completed | Dedicated message-route acceptance remains pending |
| Radio BLE/COM | Transport code reviewed | Pairing/physical testing excluded by owner |

Acceptance must include older/current Android and iOS, small MTU, duplicate service instances, address rotation, foreground/background transitions, Wipe, both directions and radio outages. A passing synthetic codec or a short service session does not certify every phone or annual uptime.
