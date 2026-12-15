# Third-party notices

MeshBridge's own code is MIT-licensed. Dependencies retain their own licenses.

- Original bridge: [GigaProjects/meshtastic-bitchat-bridge](https://github.com/GigaProjects/meshtastic-bitchat-bridge).
- Protocol reference: [permissionlesstech/bitchat](https://github.com/permissionlesstech/bitchat), Unlicense.
- Implementation reference: [BarefootJoey/witchat](https://github.com/BarefootJoey/witchat), MIT, Copyright (c) 2026 witchat contributors. Reference commit: `905f17d322752554e077a5a0e774555c38417e50`. Discovery/backoff, QR and internet envelope/geochat behavior informed this implementation.
- `data/online_relays_gps.csv` is the official Bitchat Unlicense relay-directory snapshot distributed in that Witchat tree. Original reviewed directory: https://github.com/permissionlesstech/bitchat/blob/main/relays/online_relays_gps.csv . This release uses a bundled snapshot and does not silently fetch updates.
- [nostr-sdk](https://github.com/nostrdevkit/nostr-sdk-ffi): MIT.
- [qrcode](https://github.com/lincolnloop/python-qrcode): BSD.
- [zxing-cpp](https://github.com/zxing-cpp/zxing-cpp): Apache-2.0.
- [PySide6 / Qt](https://www.qt.io/licensing/open-source-lgpl-obligations): LGPL-3.0/GPL/commercial licensing as distributed by Qt; it is not relicensed by this repository.
- [cryptography](https://github.com/pyca/cryptography): Apache-2.0/BSD.
- [PyNaCl](https://github.com/pyca/pynacl): Apache-2.0; bundled libsodium retains its license.
- The [Tor Expert Bundle 16.0.3](https://dist.torproject.org/torbrowser/16.0.3/) includes Tor 0.4.9.17, lyrebird transports, GeoIP resources and upstream notices. The archive, file hashes and signing authority are recorded in `data/tor_bundle.json`. The Windows Tor executable reports GPL-3.0 for its build. Component notices are included under `tor/docs` in the frozen resources. See the [Tor 0.4.9.17 source](https://dist.torproject.org/tor-0.4.9.17.tar.gz) and the [corresponding build recipes](https://gitlab.torproject.org/tpo/applications/tor-browser-build/-/tree/39daa983dc1326f50905bca856ab273a4bb0c7ca).
- [PGPy](https://github.com/SecurityInnovation/PGPy): BSD-3-Clause. Used for OpenPGP packet parsing and cryptographic signature verification; MeshBridge separately validates pinned signing authority and subkey authorization.
- [HTTPX](https://github.com/encode/httpx), [httpcore](https://github.com/encode/httpcore), [socksio](https://github.com/sethmlarson/socksio): BSD-3-Clause/ISC/MIT respectively.
- [python-zeroconf](https://github.com/python-zeroconf/python-zeroconf): LGPL-2.1-or-later; used for bounded DNS-SD browsing.
- Other runtime packages are pinned in `requirements.txt`; build/test dependencies are in `requirements-build.txt`.

## Witchat MIT notice

Copyright (c) 2026 witchat contributors

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

The Windows startup indicator uses PyInstaller and the Tcl/Tk libraries supplied with Python. Their license.terms files are embedded in the Tcl/Tk 9 runtime.
