# meshtastic-bitchat-bridge

## Tor contact forwarding

First verify the phone's signed contact QR over a live authenticated Bluetooth
session. The bridge then shares its Nostr key using the official `[FAVORITED]:npub`
control. Add the bridge to favorites on the phone: Android requires mutual
favorites and the recipient's Nostr key before using its Internet private route.
These service controls are consumed locally and never forwarded to Meshtastic.
Removing the favorite pauses the selected Tor route; a changed key needs renewed
verification. A working local Bluetooth session takes priority on the official
phone, so disconnect that local path when testing the Internet route.

Enable Internet in Tor mode, apply it, and explicitly connect Tor. A previously
verified Internet contact becomes a Tor-labeled choice in the existing bridge
lists. Select it for Private Bridge to a PKI node, or explicitly choose it as the
Public Bridge source for a channel. Incoming private text is forwarded only while
that exact source route is enabled. Channel publication changes its audience.
Radio replies return to that contact through Tor. Geochats remain outside forwarding.
No new contact is discovered merely by enabling Tor. Offline/readiness labels do
not prove that the person is online. Stopping Tor freezes its work with no automatic
BLE/direct fallback. See [route details](PUBLIC_BRIDGE.md).

A Windows desktop bridge between BitChat and Meshtastic, with independent administrator chats. It uses the existing signed BitChat BLE and private Noise message paths.

**Alpha 0.000 · Windows 10/11 x64 · experimental testing release**

**Before deployment: read [speed limits and site-specific radio setup](#speed-capacity-and-setup-for-your-location).**

## Why this bridge exists

People already have phones, but not everyone has a radio. A group may be able to
talk nearby through BitChat while another group is reachable through Meshtastic.
This bridge gives those groups a shared text path through a Windows computer and
an attached radio. Internet access is not required for the nearby BLE-to-radio
path. A phone remains a phone; the gateway supplies the radio connection.

Think of a campsite, a neighborhood meeting point or a field coordination desk.
Nearby participants exchange short messages in BitChat. The operator chooses
which conversation may leave that group and reach a Meshtastic channel or one
selected private recipient. A second gateway can connect a distant group's local
conversation to the same radio network, subject to radio coverage and matching
channel settings.

The guiding idea is deliberate sharing. A public conversation and a private
conversation have separate controls, identities and queues. The operator's own
chats stay available independently. Choosing a bridge source is an explicit
decision about who can publish across the boundary.

## Intended deployment

```text
Nearby BitChat phones -- BLE --> Windows bridge -- USB/COM --> Meshtastic radio
                                                                  |
                                                            radio network
                                                                  |
                                              radio users / another gateway
```

For a shared local conversation, enable **Public Bridge**, choose the public
BitChat source and select the intended Meshtastic channel. Phones join the local
BitChat conversation; they do not each need a USB radio or a copy of this Windows
application. For a person-to-person route, enable **Private Bridge** and explicitly
select and confirm the phone identity and the radio recipient. Both routes can
run together, with independent direction and scheduling.

Keep the computer powered and the nearby phones within working BLE reach.
Meshtastic carries short, paced messages: a busy local chat can produce more text
than the radio link can move promptly. Use a focused coordination conversation,
choose a suitable direction or interval, and check the queue rather than treating
the link as broadband. There is no established maximum participant count for this
preview.

In **Settings**, forwarded message presentation has two independent switches:
source tag is **off** by default and sender nickname is **on**. Examples are
`anon7077: hello`, `[bitchat] anon7077: hello`, `[bitchat] hello` and `hello`.
The reverse direction can use `[meshtastic]`. These labels help readers understand
where a message came from; they are gateway-supplied attribution. Public frames include a visible origin marker for duplicate suppression. Changes affect new messages.

The gateway is a trusted participant: it handles plaintext while translating
between the two networks. A private BitChat exchange forwarded onto a public
radio channel would change its audience, so public and private destinations are
kept separate. Agree with participants on what is being forwarded.

## Speed, capacity and setup for your location

**Configure and test Meshtastic for the actual deployment site before relying on
this bridge.** A working USB connection only proves that the computer can reach
its radio. It does not establish coverage, capacity or delivery to another site.

### Radio rate is not delivered chat speed

The [official Meshtastic rate table](https://meshtastic.org/docs/overview/radio-settings/#data-rates)
lists these example modem rates, where supported by the hardware and region:

| Preset | Nominal radio rate |
| --- | --- |
| Long Fast | 1.07 kbit/s |
| Medium Fast | 3.52 kbit/s |
| Short Fast | 10.94 kbit/s |

These are theoretical radio rates, not application throughput or a guaranteed
per-user speed. Packet overhead, relaying, other traffic and retransmissions
reduce useful capacity. A faster preset changes the range/link-budget tradeoff;
select it through on-site measurements rather than assuming it is better.

This bridge adds its own limits, visible in `public_bridge.py`, `radio_shared.py`
and `public_queue_store.py`:

- Public RF submissions are spaced by **at least 15 seconds**: at most roughly
  **four public frames per minute per shared radio owner**, under ideal conditions.
  Private traffic has priority and can delay them further.
- Each internal public frame is capped at **220 UTF-8 bytes including its internal
  envelope**. The visible message body has less room. A long message is split into
  several frames, each consuming a send opportunity. Bytes are not characters;
  Cyrillic and emoji use more than one byte per character.
- If the reported channel utilization is **40% or higher**, the public route
  defers RF work. Lower utilization still does not guarantee delivery.
- The public queue holds at most **200 entries**, with a **512 KiB text bound**
  across retained scopes. It can fill; this is not unlimited storage. Interval
  mode batches work but does not bypass radio pacing or add bandwidth.
- Radio broadcasts have no universal receiver acknowledgement. Delays can grow
  from seconds to minutes or longer under load, and packets can be lost. A local
  send confirmation is not confirmation that every participant received it.

A large local Wi-Fi group or a busy phone chat can therefore overwhelm the radio
path. Keep the forwarded conversation focused on short updates. Files, voice and
video are not carried by this public text route. There is no validated maximum
number of users, fixed coverage radius or guaranteed end-to-end latency.

### Prepare each site, not just the application

- Set the radio's region for where it is actually used. Agree on modem preset and
  frequency slot with the intended mesh. The factory preset PSK is public. For a restricted audience, share a fresh random channel key
  with its participants. The software's chat-channel index is not the LoRa
  frequency slot. See [LoRa configuration](https://meshtastic.org/docs/configuration/radio/lora/).
- Choose an antenna for the radio band and a suitable installation position.
  Assess terrain, buildings, antenna height, interference and the intended route.
  Test the actual endpoints rather than extrapolating from a desk test.
- Coordinate roles, hop limits and background position/telemetry traffic. More
  repeaters, hops or transmit power do not automatically improve a crowded mesh.
  Follow [Meshtastic configuration guidance](https://meshtastic.org/docs/configuration/tips/)
  and local spectrum/power/airtime requirements.
- Measure delivery in both directions with representative short messages, then
  test the expected busy period. Observe signal quality, channel utilization,
  queue growth and actual receipt. Reassess after moving a node or changing the
  antenna, preset, channel or number of participants.

The bridge preserves existing radio settings during ordinary startup. It does
not automatically survey the site or tune the mesh for you. Use the Meshtastic
client to prepare the radio configuration, then select and verify it in Bridge.
## Features

- A private route from one explicitly selected BitChat identity over BLE or Tor to one explicit Meshtastic PKI recipient.
- A separate public route from signed public BLE chat or an explicitly selected, verified Tor contact to one Meshtastic channel, including PRIMARY 0. Publishing contact messages to that channel changes their audience.
- Independent direction, automatic/interval/one-shot scheduling and queues for each route.
- A shared authenticated Windows radio owner for both bridge applications using the same explicit COM, BLE or Wi-Fi endpoint.
- Manual primary/reserve radio configurations, local connection recovery, protected exact-identity resume and passive diagnostics.
- Optional application PING/PONG, disabled by default, with a minimum 30-minute interval.
- English by default, with Russian, Simplified Chinese and Persian UI choices. An explicit saved language is retained.

## Installation

[Download the current Windows x64 release](https://github.com/earendel-dev/meshtastic-bitchat-bridge/releases). For a private repository, sign in to GitHub first. The portable EXE runs without Python.

Close the previous instance normally before opening the new EXE. Updating does not require **Wipe** or account recreation. Existing profile directories, cryptographic identities, contacts, notes and saved settings retain their original storage and protection identifiers. Only public product names and distribution filenames changed.

## Getting started

1. Open BitChat on the nearby phone. Select and confirm the participant identity in the private route.
2. On **Bridge**, find the intended Meshtastic radio using COM, Wi-Fi or Bluetooth. Refresh its channels and recipients, then explicitly use that configuration.
3. Select a private recipient or a public channel on the node card and click Use for bridge. The matching source controls become available. Start requires one complete route. Select PRIMARY 0 or another enabled channel for public forwarding.
4. Read the header's specific missing requirements. **Start bridge** becomes available when the same requirements used by startup are satisfied.
5. Start the bridge. **Stop bridge** pauses forwarding while administrator clients remain available. A one-shot action applies only to its running route in once mode.

Participant names are display values, not authorization identifiers. Reordered lists preserve stable identities. Administrator chat composers do not automatically become forwarding sources.

## Radio and channel configuration

Primary and reserve cards own independent endpoints, private recipients and public channels. Reserve is off by default and remains visible with disabled fields. Stop, refresh and explicitly use a configuration before switching. Old or uncertain work is never reassigned to another node.

Create suggests an editable `MeshNNNN` name and a random channel PSK in one free secondary slot. Delete confirms the actual radio and secondary channel, disables only that slot, requests readback and verifies the other slots. Primary channels cannot be deleted here. No channel is created merely by enabling reserve.

Prefer USB/COM or Wi-Fi for continuous operation. BLE availability depends on radio firmware, pairing and power settings; discovery alone is not connection evidence. The local Wi-Fi PhoneAPI connection is unencrypted and belongs on a trusted network. The application does not silently change radio power, firmware, transport or security settings.

## Diagnostics and recovery

The header lists all unmet requirements independently for each enabled mode and reports startup failures. Technical diagnostics use English event codes, bounded counters, channel indices and masked identity fields. They omit private messages, passwords, tokens and keys. User-facing messages follow the selected language.

Watchdog controls local reconnection. Resume requires a previously started route and the same local node, recipient key and channel fingerprint; explicit Stop cancels it. Remote PING/PONG is a separate opt-in PKI service and never retries user messages.

Unsent public work is protected in a bounded per-profile journal. Before either external handoff, an uncertain state is committed. Uncertain work is never automatically replayed after a crash. Private BitChat relay buffers remain in encrypted RAM. They are lost on process or power failure. Memory-only sessions do not persist public queues or resume intent.

## Building from source

Windows release builds require Python 3.14.10 or later. Use a maintained
interpreter from the official Python distribution. Add new release source files
to the Git index before building. The fingerprint and source archive use the
tracked file set.

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install --only-binary=:all: --upgrade pip==26.3
.venv\Scripts\python.exe -m pip install -r requirements-build.txt
python -X utf8 tools/build_release.py
python -X utf8 -m unittest discover -s tests
python -X utf8 tools/check_language.py --history
```

Build from the repository root with the activated environment, or use its Python path explicitly. Build tools verify pinned public dependencies and use controlled DLL paths. `tools/package_release.py` rejects source changes after compilation and checks source/history language. Release source archives include tests and required notices; the Briar archive also includes the corresponding pinned Core source. Owner-only AI guides and runtime profiles are excluded.

## Testing and known limitations

See [stabilization checks](STABILIZATION.md), [public routing](PUBLIC_BRIDGE.md) and [recovery and storage boundaries](AUTONOMY.md). Source tests, real native Core synchronization, frozen executable checks, SDK handoff, radio ACK and phone receipt are different evidence levels.

This preview does not guarantee a particular range, battery saving, large-user capacity, 24/7 stability, universal broadcast ACK or exactly-once delivery. Encryption terminates at the trusted bridge. An uncertain handoff can require manual investigation; it does not prove delivery or failure.

## License

See [LICENSE](../LICENSE) and the retained third-party notices and license files. Upstream authorship and corresponding-source requirements remain unchanged.
