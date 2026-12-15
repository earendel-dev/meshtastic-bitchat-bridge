# Bluetooth implementation

The desktop starts Bitchat before the radio relay. Outgoing central-role connections use Bleak; incoming peripheral-role connections use Windows GattServiceProvider when supported. Both share one identity, codec, Noise manager and history layer. The interactive CLI has been removed; all user routing is configured in the GUI.

Service and characteristic match the official Bitchat UUIDs. Incoming characteristic properties are Read, Write, WriteWithoutResponse and Notify. The legacy advertising payload prioritizes the 128-bit service UUID; duplicating it in service data exceeds the Windows advertising budget. An advertising status is not proof of a subscribed phone.

Addresses and scan service data are hints. A signed announce and derived ID establish identity. Windows address type is preserved from fresh scan metadata. Duplicate service instances use concrete characteristic objects. Multiple neighbors remain discoverable, with bounded connection counts and retries.

Notifications may contain partial or coalesced frames. Encrypted stream buffering is bounded; partial data expires. Protocol fragments are separated by source and message ID and revalidated after assembly. Notifications never exceed the subscribed client's payload limit; native writes are serialized.

GATT operations, probes and cleanup have deadlines. Keepalive uses service announcements rather than LoRa chat text. Incoming service faults retry; an unsupported peripheral role leaves central-role discovery available. Closing/Wipe unregisters native callbacks, stops advertising and closes owned sessions.

Process access rights are left to Windows. The former custom ACL/anti-debug code has been removed. A process-local WER no-heap request is best effort and does not edit system registry settings.

One private phone message has an observed delivery receipt after a host Bluetooth restart. Continued stability, background behavior and adapter/model coverage are pending. See [compatibility](COMPATIBILITY.md).

References: official Apple Bitchat at commit `04995f68e470a18d1fc99f86fa326c2a87bab4f2`, official Android BluetoothGattClientManager/BinaryProtocol, installed Bleak 3.0.2 and [Microsoft GATT server documentation](https://learn.microsoft.com/en-us/windows/apps/develop/devices-sensors/gatt-server).
