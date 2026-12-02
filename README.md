# meshtastic-bitchat-bridge

Connect nearby Bitchat conversations to a Meshtastic radio network through a Windows computer. People join with phones; the gateway supplies the radio. Public and private routes are independent.

**Alpha 0.000 · Windows x64**

[Download](https://github.com/earendel-dev/meshtastic-bitchat-bridge/releases) · [Setup and deployment](docs/DEPLOYMENT.md)

## Connection options

![Bitchat groups, Windows bridges, two additional Meshtastic nodes with native phone clients, and independent public/private routes](docs/images/connections.png)

Bitchat phones reach Meshtastic through the bridge. Native Meshtastic clients connect through a radio node. The diagram illustrates connection options and optional Meshtastic participants.

Use USB/COM or a trusted LAN for the local radio link. Meshtastic Wi-Fi PhoneAPI carries decrypted traffic over the LAN. Anyone using the factory preset channel key can read messages on that channel.

## Internet and Tor

![Verified Bitchat contact through Nostr and Tor, Windows bridge and gateway radio to a selected Meshtastic route](docs/images/bitchat-tor.png)

After enabling Internet with Tor in Settings and explicitly connecting Tor,
previously verified Internet contacts appear with a **Tor** label in the existing
bridge source lists. Select one for the private PKI route, or explicitly select
one as the public channel source. Publishing private contact messages to a channel
changes their audience. Ask the contact before enabling channel forwarding. Geo/location chats never enter these routes.

Only the selected source is forwarded. Stopping Tor pauses its pending work;
there is no automatic fallback to Bluetooth or direct Internet. A Tor label means
the relay transport is available, not that the remote person is online. Contact
verification is still required. The Tor label describes the Windows bridge connection to the Nostr relays. The phone uses its own network settings. Tor needs Internet; nearby Bluetooth does not.
On the phone, add the bridge to favorites after verifying the contact. The bridge
shares its Internet key using Bitchat's official favorite notification format.

## Important limits

- Public RF submissions are at least **15 seconds apart**: at most about **four frames/minute**, before other delays. Long messages use several frames.
- Public forwarding frames are limited to **220 UTF-8 bytes including the envelope**. Cyrillic and emoji use multiple bytes per character.
- Public RF work defers at reported channel utilization of **40% or above**. The public queue is bounded by **200 entries and 512 KiB**.
- **Configure Meshtastic for the actual site:** region, modem preset, frequency slot, channel/PSK, antenna and node placement. Test both directions and expected load. More phone users do not add radio capacity. See [rate examples and the site checklist](docs/DEPLOYMENT.md#speed-capacity-and-setup-for-your-location).
- Delays and losses are possible. Local submission does not prove participant receipt. The Windows gateway reads text before re-encrypting it for the next protocol.

## Start

1. Find the radio and refresh its channels and recipients. Select the PKI recipient, channel, or both on its radio card, then click **Use for bridge**.
2. Select a verified contact for **Private Bridge**, or select signed public BLE chat or a verified Tor contact for **Public Bridge**. Each route has its own direction and automatic, interval or one-shot schedule. A complete route can start while an incomplete route stays inactive.
3. Check the readiness instructions in the header and click **Start bridge**. **Stop bridge** pauses forwarding. Administrator chats operate independently of forwarding.

The Bridge tab lists the applied radio and each complete route with a check mark. Select the public chat explicitly for public BLE forwarding. After changing the radio card, click **Use for bridge** to apply the new choices. A saved running route is shown with its checked participant or public chat and radio destinations after its identities have been verified. Saved drafts need confirmation on the radio card before Start is available. **Auto-start saved bridge** starts the last running route after verification when you reopen the application, without clicking **Use for bridge** again. Stop cancels the saved start.

The source tag is off and the nickname is on by default. Public forwarding uses one selected channel. Private forwarding uses one selected PKI recipient. Updating keeps the existing profile. If the two bridges share a radio, close both applications and update both before reconnecting.

[Detailed setup and build](docs/DEPLOYMENT.md) · [Routing](docs/PUBLIC_BRIDGE.md) · [Recovery](docs/AUTONOMY.md) · [Testing](docs/STABILIZATION.md) · [Image sources](docs/images/SOURCES.md) · [License](LICENSE)

## Desktop settings, updates and diagnostics

**Settings** contains language, theme, Windows sign-in startup, tray behavior,
notification switches and application updates. **Show source tag** adds `[bitchat]`
or `[meshtastic]` to newly queued forwarded text and `[bridge]` to text sent from
the desktop chat views. **Show sender nickname** controls the nickname independently.
The Meshtastic chat allows 200 UTF-8 bytes including any added tag and nickname.
The counter shows the available text budget. If a draft exceeds it, the Send
button is disabled and the draft stays available to edit. Previously queued
text keeps its original presentation. Public forwarding splits long messages
into UTF-8 packets of up to 220 bytes, including enabled attribution.
Meshtastic receives the readable text and can display the parts separately.

**Contacts** includes discovered participants alongside saved contacts. A saved
contact can be deleted while its phone is offline. **Delete contacts by age**
uses the added date and a 1–30 day threshold. An explicit confirmation removes
eligible saved contacts even when a search filter is active. Rows with an
unknown added date remain available for individual deletion.

Only available participants appear as private bridge choices. In **Bridge →
Diagnostics**, **Restart Bluetooth** attempts a Windows adapter restart after
confirmation. **Open Windows Bluetooth settings** gives direct access when
Windows restricts adapter control.

In **Contacts**, choose a
participant or a Meshtastic node ID and use **Block forwarding**. A block removes
its retained public work, including past items that would otherwise become
eligible after unblocking. Starting a public route on an open or preset-key
channel requires confirmation for that source and radio channel. **Review
public queue** on the Bridge tab shows pending, uncertain and size-rejected items.
Discard is explicit. An explicit retry of an uncertain handoff can produce a copy.

**Application updates** reads GitHub Releases over HTTPS when Internet access is
enabled and follows the selected direct or Tor setting. New installations leave
the automatic check on normal exit disabled. For private releases, click **Open
GitHub Releases in browser** and sign in there. The browser uses its own network
settings.

This security refresh keeps the Alpha 0.000 version label. Download the current
EXE and compare its SHA-256 with the current release checksum file, even if
your installed copy already displays Alpha 0.000.

Download the portable EXE to a separate location. If the app retrieves the
release metadata, use **Verify downloaded file** to check the published SHA-256.
For a private release, download `SHA256SUMS.txt` from the same release and compare
it with `Get-FileHash -Algorithm SHA256 .\meshtastic-bitchat-bridge.exe` in PowerShell.
Install the unsigned build manually after its hash matches. Close the bridge,
keep a copy of the previous EXE, and replace it at the original path so Windows
sign-in startup keeps working. Keep the profile directory in place.

**Journal** supports category filters, the existing TXT export and a versioned
UTF-8 JSON export for the selected category. JSON contains diagnostic event
types, levels and timestamps. It omits message text, secrets and contact
identifiers. The in-memory journal rotates its oldest records at capacity.
