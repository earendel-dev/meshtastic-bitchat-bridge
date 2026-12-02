# Official Android interoperability fixture

`android_nostr_v2_2_0.json` was produced by unchanged Kotlin source from the
official `permissionlesstech/bitchat-android` v2.2.0 release. It contains public
test identities only: secp256k1 secrets 1 and 2. Never use these identities for
actual accounts. Its source URL and SHA-256 hashes are embedded in the fixture.

The JVM harness compiled `NostrCrypto`, `NostrEvent`, `NostrProtocol`,
`NostrEmbeddedBitChat`, `NoiseEncrypted` and the official binary codec,
compression, padding, limits and constants. Android logging, Base64 and parcel
annotations were replaced by JVM shims. Identity storage and unused geochat
helpers were stubbed; the cryptographic, envelope and packet algorithms were not.
Dependencies matched the release: Bouncy Castle 1.85, Tink Android 1.23.0,
Gson 2.14.0. No Android device, public relay or radio was involved.

The separate JVM acceptance ran both directions: the bridge decrypted the
official gift wrap; official Kotlin decrypted the bridge's gift wrap and decoded
its private packet/message ID. `test_tor_bridge` replays the captured official
envelope through the desktop ingress and selected PKI SDK boundary. The clock is
fixed to capture time so the normal freshness limit remains enabled in production.
