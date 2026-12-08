# Illustration sources

These independent project diagrams were composed with image_gen.imagegen using official brand references and reviewed against the current source. They are not official upstream architecture diagrams or endorsements. Radio enclosures are schematic illustrations, not photographs of a particular hardware model.

- Briar diagram reference: https://briarproject.org/img/howitworks3.svg, linked from https://briarproject.org/how-it-works/.
- Bitchat app icon: https://github.com/permissionlesstech/bitchat/blob/main/bitchat/Assets.xcassets/AppIcon.appiconset/icon_1024x1024.png, from the repository linked by https://bitchat.free/.
- Meshtastic app icon: https://github.com/meshtastic/design/blob/master/logo/png/play_store_icon.png. See upstream licensing and trademark guidance in https://github.com/meshtastic/design.

Brand marks remain the property of their respective owners. The transport matrix describes supported choices, not a hardware acceptance matrix. Nearby Bluetooth depends on platform, device and pairing support.

The Bitchat Internet diagram shows explicit verified-contact forwarding.
Current InternetClient uses configured Nostr relays through a Tor SOCKS proxy for
the explicitly selected forwarding source; geochats and unselected administrator
messages remain outside the LoRa route. See ../PUBLIC_BRIDGE.md.

The Internet illustration was revised on 2026-11-29 using ImageGen and the
owner-provided connection-diagram references. It shows one gateway radio and
one remote radio with a native Meshtastic phone client. White radio enclosures
and the phone styling follow the project's connection diagram.
