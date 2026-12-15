# Bitchat ↔ Meshtastic

## 1. Security first

> [!WARNING]
> **No end-to-end encryption across the bridge, even in private mode.**
> The bridge handles plaintext during forwarding. An optional password protects the saved profile. An unlocked session can display private messages.

- [Radio headers](https://meshtastic.org/docs/overview/mesh-algo/) reveal sender and recipient node IDs or a broadcast address. Radio direction finding can locate the transmitter.
- Anyone with the channel key can read channel messages. The default key is public. Nicknames are included by default.

## 2. Backup messaging for households and small communities

The bridge provides a backup text messaging link between households or small communities when internet and cellular service are unavailable.

Each community uses one shared Meshtastic node with its antenna mounted as high as practicable. The bridge runs on a Windows PC and relays messages between the local Bitchat network over Bluetooth Low Energy (BLE) and the Meshtastic radio network over LoRa.

Participants use the standard Bitchat app on their phones. They do not need individual Meshtastic nodes.

## 3. How it works

![Bitchat phones and a Windows bridge at each site, linked by Meshtastic radios](docs/images/connections.png)

*The middle nodes are optional if the two sites have direct radio contact.*

| Mode | Bitchat | Meshtastic |
| --- | --- | --- |
| **Private Bridge** | One verified contact | One remote node (PKI) |
| **Public Bridge** | Open chat for nearby Bitchat users | One channel |
| **Both enabled** | Independent routes | Separate destinations |

## 4. Start

1. [Download the Windows x64 alpha](https://github.com/earendel-dev/meshtastic-bitchat-bridge/releases/download/v0.0.0-alpha.0/meshtastic-bitchat-bridge.exe). Run it and connect your [configured radio](docs/DEPLOYMENT.md) by USB or over a trusted LAN.
2. Enable Bluetooth on the PC and phones. The open chat needs no invitation. For private messages, verify the contact.
3. Select the recipient, channel or both. Click **Use for bridge**. Enable one or both routes, select their sources and click **Start bridge**.

## 5. Administrator controls

Administrators can send messages even when forwarding is stopped.

- **Bitchat.** Send a private message to a verified contact or post in the open chat for nearby users.
- **Meshtastic.** Use the bridge radio or another available radio to message one node directly or broadcast to a channel.
- **Contacts.** Add or remove local contacts. Block or unblock forwarding through this bridge for individual users or nodes.
- **Bridge.** Start or stop forwarding, choose the direction for each route and [switch manually to a reserve radio](docs/AUTONOMY.md#primary-and-reserve).
- **Journal.** View and filter connection events, forwarding activity and errors.
