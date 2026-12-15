#!/usr/bin/env python3
"""Meshtastic relay, Bitchat wire codec and transport adapters.

The desktop owns a persistent Bitchat client and attaches a single public or
private relay route. Device identities, sealed histories and synchronization
policies are shared by the protocol handlers; the GUI owns no routing rules.
Based on https://github.com/GigaProjects/meshtastic-bitchat-bridge.
"""

from __future__ import annotations

import asyncio
import contextlib
import ctypes
import hashlib
import ipaddress
import json
import logging
import os
import re
from i18n_aliases import CHANNEL_TARGET_PATTERN, DM_TARGET_PATTERN, CHAT_COMMANDS, CHANNEL_COMMANDS
import random
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
import unicodedata
import zlib
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Optional, Tuple

import nacl.bindings
import nacl.encoding
import nacl.signing

from bleak import BleakClient, BleakScanner
from bleak.exc import BleakError

from pubsub import pub

# The UI text lives in ``i18n.py``; this module and the window share it.
import i18n
from i18n import tr

# Every name and every line that comes from a phone or a radio goes through
# this module: it drops control and bidi characters and limits the length.
import safe_text

# Helper processes (a short PowerShell call for adapter names) must not open
# a black window over the owner's window in the windowed build.  The switch
# is off unless ``gui.main`` turns it on; the console keeps its helpers
# visible.
from pathlib import Path
import quiet_spawn
import secure_config
from connection_health import SystemAwake, tcp_keepalive
import math
from relay_blocklist import RelayBlocklist
from sync_policy import SyncPolicy, BOTH_DIRECTIONS_WARNING
from bitchat_wire import MAX_ANNOUNCE_PAYLOAD, PRIVATE_PAYLOAD_BOUNDS, decode_payload

try:  # optional, only for very old Bitchat clients
    import lz4.block  # type: ignore
except Exception:  # pragma: no cover
    lz4 = None  # type: ignore

APP_NAME = "mesh-bitchat-bridge"
# Pre-release numbering: 0.1.0-alpha.1 is the first downloadable build; the
# engineering number after '+' is bumped on every published file.
APP_VERSION = "0.0.0-alpha.0"
APP_NAME = 'meshtastic-bitchat-bridge'
VERSION = '0.0.0-alpha.0'

# --- Bitchat protocol (BitFoundation / MessageType.swift) ---
BITCHAT_SERVICE_UUID = "f47b5e2d-4a9e-4c5a-9b3f-8e1d2c3a4b5c"  # mainnet
BITCHAT_TEST_SERVICE_UUID = "f47b5e2d-4a9e-4c5a-9b3f-8e1d2c3a4b5a"
BITCHAT_SERVICES = (BITCHAT_SERVICE_UUID, BITCHAT_TEST_SERVICE_UUID)
BITCHAT_CHAR_UUID = "a1b2c3d4-e5f6-4a5b-8c9d-0e1f2a3b4c5d"

# --- Bitchat link upkeep ---
# Bitchat and the Windows BLE stack drop idle links, so the bridge keeps the
# link warm and rebuilds it when the phone goes quiet.
GATT_TIMEOUT = 10.0
DISCONNECT_TIMEOUT = 5.0
KEEPALIVE_SECONDS = 15.0     # send a short announce this often
LINK_TIMEOUT = 90.0          # rebuild the link after this much silence

# --- Meshtastic BLE service ---
MESHTASTIC_BLE_SERVICE = "6ba1b218-15a8-461f-9fa8-5dcae273eafd"
MESHTASTIC_TCP_PORT = 4403
BROADCAST_NUM = 0xFFFFFFFF

PACKET_VERSION = 0x01
TYPE_ANNOUNCE = 0x01
TYPE_MESSAGE = 0x02
TYPE_FRAGMENT = 0x20

# Every other type the client defines.  They are dropped before their payload
# is decoded - several of them (group, noise, voice, file) carry ciphertext or
# binary data that would never become a LoRa message, so decoding them was
# pure waste.  Types not listed here are unknown and refused as well.
OTHER_PACKET_TYPES = frozenset({
    0x03,  # leave
    0x04,  # courier envelope
    0x05,  # request sync
    0x10,  # noise handshake
    0x11,  # noise encrypted (private chat)
    0x12,  # v2 link handshake
    0x1F,  # reserved, sits right below the fragment type
    0x21,  # request sync (extended)
    0x22,  # file transfer
    0x23,  # board post
    0x25,  # group message (ChaCha20-Poly1305)
    0x28,  # Nostr carrier
    0x29,  # voice
    0x2A,  # prekey bundle
    0x2C,  # prekey request
})
FORWARDABLE_PACKET_TYPES = frozenset({TYPE_ANNOUNCE, TYPE_MESSAGE,
                                      TYPE_FRAGMENT})

TTL = 0x07
FLAG_HAS_RECIPIENT = 0x01
FLAG_HAS_SIGNATURE = 0x02
FLAG_IS_COMPRESSED = 0x04
FLAG_IS_RSR = 0x10
PACKET_CLOCK_SKEW_SECONDS = 120


def packet_is_fresh(timestamp: int) -> bool:
    """History-sync flags are unsigned and cannot waive the live-message bound."""
    return abs(time.time() * 1000 - timestamp) <= PACKET_CLOCK_SKEW_SECONDS * 1000

HEADER_SIZE_V1 = 14
SENDER_ID_SIZE = 8
RECIPIENT_ID_SIZE = 8
SIGNATURE_SIZE = 64
BROADCAST_ID = b"\xff" * 8

PAD_BLOCK_SIZES = (256, 512, 1024, 2048)
MAX_QUEUE = 500

# Address prefixes understood in Bitchat public messages:
#   "#2 hello"         -> Meshtastic channel index 2
#   "/c2 hello"        -> same
#   "/dm <node> hello" -> direct message to a node
RE_CHANNEL_TARGET = re.compile(
    CHANNEL_TARGET_PATTERN, re.IGNORECASE | re.DOTALL
)
RE_DM_TARGET = re.compile(
    DM_TARGET_PATTERN, re.IGNORECASE | re.DOTALL
)

# --- Bitchat identity helpers ---------------------------------------------
# A phone's Bitchat identity is sha256(noise_public)[:8].  Because the id is
# only a hash prefix, it can be copied into a packet by anyone, so it is never
# used alone as proof: every packet is checked against the sender's Ed25519
# signing key, which is published inside a self-signed announce.


def _packet_layout(data: bytes) -> Optional[Tuple[int, int, int]]:
    """Validate fixed headers, optional routing and the complete wire body."""
    if len(data) < HEADER_SIZE_V1 or data[0] not in (1, 2):
        return None
    header_size = HEADER_SIZE_V1 if data[0] == 1 else 16
    if len(data) < header_size + SENDER_ID_SIZE:
        return None
    flags = data[11]
    payload_size = int.from_bytes(data[12:header_size], "big")
    if payload_size > 65536:
        return None
    offset = header_size + SENDER_ID_SIZE
    if flags & FLAG_HAS_RECIPIENT:
        offset += RECIPIENT_ID_SIZE
    if data[0] == 2 and flags & 0x08:
        if offset >= len(data):
            return None
        offset += 1 + data[offset] * SENDER_ID_SIZE
    payload_end = offset + payload_size
    required = payload_end + (SIGNATURE_SIZE if flags & FLAG_HAS_SIGNATURE else 0)
    if required > len(data):
        return None
    return header_size, offset, payload_end


def _packet_signed_blobs(data: bytes):
    """Return (signature, candidate signed blobs) for a Bitchat packet.

    The header is rebuilt the way the protocol signs it (TTL zero, signature
    flag cleared).  A few header variants are tried as well, because clients
    on different builds disagree about those two fields; accepting any of
    them still requires a valid Ed25519 signature over the exact bytes.
    """
    layout = _packet_layout(data)
    if layout is None or not (data[11] & FLAG_HAS_SIGNATURE):
        return None
    flags = data[11]
    _header_size, _payload_offset, sig_start = layout
    signature = bytes(data[sig_start:sig_start + SIGNATURE_SIZE])

    blobs = []
    for ttl in (0x00, data[2]):
        for flag_value in dict.fromkeys((flags & ~(FLAG_HAS_SIGNATURE | FLAG_IS_RSR),
                                        flags & ~FLAG_HAS_SIGNATURE, flags & ~FLAG_IS_RSR, flags)):
            header = bytearray(data[:sig_start])
            header[2] = ttl
            header[11] = flag_value
            unsigned = bytes(header)
            blobs.append(unsigned)
            for block in PAD_BLOCK_SIZES:
                need = block - len(unsigned)
                if 0 < need <= 255:
                    blobs.append(unsigned + bytes([need]) * need)
    return signature, blobs


def verify_packet_signature(data: bytes, signing_pub: bytes) -> bool:
    """True when this packet carries a valid signature from *signing_pub*."""
    if not signing_pub:
        return False
    parsed = _packet_signed_blobs(data)
    if not parsed or not signing_pub:
        return False
    signature, blobs = parsed
    try:
        key = nacl.signing.VerifyKey(signing_pub)
    except Exception:  # noqa: BLE001
        return False
    for blob in blobs:
        try:
            key.verify(blob, signature)
            return True
        except Exception:  # noqa: BLE001
            continue
    return False


def parse_announce_fields(payload: bytes) -> dict:
    """Tag/value fields of an announce: 1 nickname, 2 noise key, 3 signing key."""
    if len(payload) > MAX_ANNOUNCE_PAYLOAD:
        return {}
    fields: dict = {}
    offset = 0
    while offset + 2 <= len(payload):
        tag = payload[offset]
        length = payload[offset + 1]
        offset += 2
        if offset + length > len(payload):
            break
        fields[tag] = payload[offset:offset + length]
        offset += length
    return fields


def peer_fingerprint(signing_pub: bytes) -> str:
    """Short human-checkable fingerprint of a phone's signing key."""
    digest = hashlib.sha256(signing_pub).hexdigest()
    return "-".join(digest[i:i + 4] for i in range(0, 16, 4))


def _loop(name: str = "loop"):
    """A private event loop for a one-off connection.

    ``find_chats`` runs on its own thread and builds a handler the way
    ``bridge.run`` does.  Such a loop is created, used for one connection and
    closed; it is never closed again later (``asyncio.run`` on the same
    thread would otherwise shut down a loop that was closed here).
    """
    return asyncio.new_event_loop()

# --- Volatile message buffer ----------------------------------------------
# Messages that wait for delivery or a free radio slot are held in RAM only,
# encrypted with an ephemeral key generated at start-up.  Nothing reaches the
# disk: a memory dump or a swapped-out page does not reveal the text, and the
# key disappears with the process.
_BUFFER_KEY: Optional[bytearray] = None


def _keep_dumps_off_memory() -> bool:
    """Request process-local WER reports without heap memory; never edit HKLM."""
    if os.name != 'nt':
        return False
    try:
        function = ctypes.WinDLL('wer', use_last_error=True).WerSetFlags
        function.argtypes = [ctypes.c_uint32]
        function.restype = ctypes.c_long
        return function(1) >= 0  # WER_FAULT_REPORTING_NOHEAP
    except (AttributeError, OSError):
        return False


def _buffer_key() -> bytes:
    """Return the current ephemeral key used to seal in-memory message text."""
    global _BUFFER_KEY
    if _BUFFER_KEY is None:
        _BUFFER_KEY = bytearray(os.urandom(32))
    return bytes(_BUFFER_KEY)


def seal_text(text: str) -> bytes:
    """Encrypt one message for the in-memory buffer (XChaCha20-Poly1305).

    A random nonce per message means two deliveries of the same text never
    look alike in memory.
    """
    nonce = os.urandom(24)
    box = nacl.bindings.crypto_aead_xchacha20poly1305_ietf_encrypt(
        text.encode("utf-8"), None, nonce, _buffer_key())
    return nonce + box


def open_text(blob: Optional[bytes]) -> str:
    """Decrypt a buffered message; an unreadable buffer yields ''."""
    if not blob:
        return ""
    try:
        nonce, box = blob[:24], blob[24:]
        return nacl.bindings.crypto_aead_xchacha20poly1305_ietf_decrypt(
            box, None, nonce, _buffer_key()).decode("utf-8", "replace")
    except Exception:  # noqa: BLE001
        return ""


def _new_notification_stream():
    """Create a bounded stream decoder for Bitchat notification framing."""
    from bitchat_stream import NotificationStream
    return NotificationStream(lambda raw: seal_text(raw.hex()),
                              lambda sealed: bytes.fromhex(open_text(sealed)))


def wipe_sensitive_memory() -> None:
    """Overwrite the owned key on profile shutdown; Python copies may remain."""
    # A client worker must not force collection of unrelated Qt objects.
    global _BUFFER_KEY
    if _BUFFER_KEY is not None:
        _BUFFER_KEY[:] = b'\0' * len(_BUFFER_KEY)
        _BUFFER_KEY = None


def collapse_duplicate_entries(history) -> int:
    """Drop text of sent entries that a newer entry repeats.

    After a message has been delivered it does not need to stay readable: if
    the same body is also waiting in the buffer (a resend, a repeated sync),
    the older copy is emptied so the text is held in one place only.
    """
    seen = set()
    removed = 0
    for entry in reversed(list(history)):
        blob = entry.get("sealed")
        if blob and blob in seen:
            entry["sealed"] = b""
            removed += 1
        elif blob:
            seen.add(blob)
    return removed


def pad_body(text: str, block: int = 128) -> bytes:
    """Encode public text; privacy padding belongs to encrypted Noise packets."""
    return text.encode('utf-8')


log = logging.getLogger("bridge")

# Set in main(): the config file the language is remembered in.
CONFIG_PATH = "MeshBridge.config"


# --------------------------------------------------------------------------
# Config / logging
# --------------------------------------------------------------------------
DEFAULT_CONFIG = {
    "client_identity": {},
    "app_preferences": {},
    "ui_theme": "bitchat",
    "autonomy": {},
    "internet_settings": {},
    "internet_contacts": {},
    "contact_book": None,
    "relay_blocklist": [],
    "relay_radio_blocks": [],
    # No hard-coded radio address: the address is only remembered after the
    # user picks one (see save_config) or passes --host/--port/--ble.
    "name": "bridge",
    "chat": None,
    "ble_scan_seconds": 3.0,
    "bitchat_target": "",
    "history_limit": 1000,
    "sync_direction": "both",
    "sync_mode": "automatic",
    "sync_interval": 60,
    "gui_session": {},
    "lora_send_interval": 10.0,
    "lora_stale_seconds": 1800,
    "log_file": "bridge.log",
    "log_truncate_seconds": 300,
    "quiet": True,
    "menu": True,
    # Interface language: "en", "ru", "zh" or "fa".  The console and the
    # window read the same value, so one setting serves both.
    "language": i18n.DEFAULT_LANGUAGE,
}


def load_config(path: str) -> dict:
    """Load protected configuration and merge supported default values."""
    cfg = dict(DEFAULT_CONFIG)
    selected = Path(path) if path else None
    if selected and not selected.exists() and selected.name == 'MeshBridge.config':
        legacy = selected.with_name('config.json')
        if legacy.exists():
            selected = legacy
    if selected and selected.exists():
        values, protected = secure_config.read(selected)
        if not protected:
            # Plain legacy files cannot establish trusted phone identities.
            values.pop('gui_session', None)
            values.pop('client_identity', None)
            values.pop('app_preferences', None)
            values.pop('internet_settings', None)
            values.pop('internet_contacts', None)
            values.pop('contact_book', None)
        cfg.update(values)
        from bridge_preferences import normalize_config
        normalized = normalize_config(values)
        if protected and normalized != values:
            # Retire old policy fields once, keeping account and chat data intact.
            secure_config.update(selected, normalize_config)
    from bridge_preferences import normalize_config
    return normalize_config(cfg)


def client_name(cfg: dict, path: Optional[str], requested: Optional[str] = None) -> str:
    """Persist the first generated nickname in the protected configuration."""
    from client_nickname import resolve_nickname
    name = resolve_nickname(requested if requested is not None else cfg.get('name'))
    if cfg.get('name') != name:
        cfg['name'] = name
        save_config(path, cfg)
    return name


def apply_language(code: Optional[str]) -> str:
    """Switch the UI language of this process and return the code in use."""
    current = i18n.set_language(code)
    try:
        i18n.load_overrides(i18n.overrides_path(CONFIG_PATH))
    except Exception:  # noqa: BLE001
        pass
    return current


def language_from_config(path: Optional[str],
                         fallback: Optional[str] = None) -> str:
    """The language recorded in ``path``.

    The GUI starts in the language the owner last picked; without a
    stored value (a fresh install) the built-in default is used.
    """
    try:
        cfg = load_config(path or CONFIG_PATH)
    except Exception:  # noqa: BLE001
        cfg = {}
    return i18n.normalize(cfg.get("language") or fallback)


def save_language(path: str, code: str) -> None:
    """Remember the language in the config file."""
    if not path:
        return
    try:
        cfg = load_config(path)
        cfg["language"] = i18n.normalize(code)
        save_config(path, cfg)
    except Exception as exc:  # noqa: BLE001
        log.debug("Unable to save the language: %s", exc)


def save_config(path: str, cfg: dict) -> None:
    """Remember the user's choices, including the radio they picked.

    A fresh profile contains no device address; endpoints are recorded only
    after the user explicitly chooses a discovered device.
    """
    if not path:
        return
    data = dict(DEFAULT_CONFIG)
    data.update({k: v for k, v in cfg.items() if k in DEFAULT_CONFIG})
    data['relay_blocklist'] = RelayBlocklist(cfg.get('relay_blocklist', ())).entries()
    from public_bridge import normalize_radio_blocks
    data['relay_radio_blocks'] = normalize_radio_blocks(cfg.get('relay_radio_blocks', ()))
    data["transport"] = cfg.get("transport", {})
    data["bitchat_target"] = cfg.get("bitchat_target", "")
    data["chat"] = cfg.get("chat", DEFAULT_CONFIG["chat"])
    from bridge_preferences import normalize_config
    from tor_bridge import inherit_favorite_state
    data = normalize_config(data)

    def preserve_contact_permissions(current):
        inherit_favorite_state(data.get('internet_contacts'), current.get('internet_contacts'))
        return data

    secure_config.update(path, preserve_contact_permissions)


class TruncatingFileHandler(logging.FileHandler):
    """A file handler that forcibly empties the log every N seconds.

    The user asked for no log noise by default and for logs to be wiped after
    a link ends and roughly every five minutes.  Truncating on ``emit`` keeps
    the file tiny even if a warning is written right after a wipe.
    """

    def __init__(self, filename, truncate_interval: float = 300.0,
                 encoding: str = "utf-8") -> None:
        """Initialize Truncating File Handler state and its owned resources."""
        super().__init__(filename, mode="a", encoding=encoding)
        self.truncate_interval = max(30.0, float(truncate_interval))
        self._last_truncate = time.time()

    def truncate_now(self) -> None:
        """Truncate now for Bitchat and Meshtastic routing."""
        self.acquire()
        try:
            if self.stream:
                self.stream.seek(0)
                self.stream.truncate(0)
                self.stream.flush()
        except Exception:  # noqa: BLE001
            pass
        finally:
            self.release()
        self._last_truncate = time.time()

    def emit(self, record: logging.LogRecord) -> None:  # noqa: D401
        """Emit the current state for Bitchat and Meshtastic routing."""
        if time.time() - self._last_truncate >= self.truncate_interval:
            self.truncate_now()
        super().emit(record)


_LOG_HANDLERS: List[logging.Handler] = []
_LOG_TRUNCATE_INTERVAL = 300.0


def setup_logging(debug: bool, log_file: str, quiet: bool = True,
                  truncate_seconds: float = 300.0) -> None:
    """Set up console/file logging.

    By default the bridge is quiet: only warnings and errors are written.
    ``--debug`` turns on full diagnostics.  The log file is truncated on
    start-up and periodically by :class:`TruncatingFileHandler`.
    """
    global _LOG_TRUNCATE_INTERVAL
    _LOG_TRUNCATE_INTERVAL = max(30.0, float(truncate_seconds))
    _LOG_HANDLERS.clear()
    level = logging.DEBUG if debug else (logging.WARNING if quiet else logging.INFO)
    log.setLevel(level)
    root = logging.getLogger()
    root.setLevel(level)
    for handler in list(root.handlers):
        root.removeHandler(handler)

    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%H:%M:%S")

    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(fmt)
    console.setLevel(level)
    root.addHandler(console)

    if log_file:
        try:
            fh = TruncatingFileHandler(log_file, truncate_seconds, encoding="utf-8")
            fh.setFormatter(fmt)
            fh.setLevel(level)
            root.addHandler(fh)
            fh.truncate_now()
            _LOG_HANDLERS.append(fh)
        except OSError as exc:
            log.warning("Log file disabled: %s", exc)

    for noisy in ("bleak", "meshtastic", "pubsub"):
        logging.getLogger(noisy).setLevel(logging.DEBUG if debug else logging.WARNING)


def truncate_logs() -> None:
    """Forcibly empty all bridge log files (called on link loss/stop)."""
    for handler in list(_LOG_HANDLERS):
        if isinstance(handler, TruncatingFileHandler):
            handler.truncate_now()


async def log_truncate_loop() -> None:
    """Wipe the log every N seconds even if nothing new was written."""
    while True:
        await asyncio.sleep(_LOG_TRUNCATE_INTERVAL)
        truncate_logs()


def say(text: str) -> None:
    """User-facing console output that stays visible in quiet mode."""
    try:
        print(text, flush=True)
    except Exception:  # noqa: BLE001
        pass


# --------------------------------------------------------------------------
# Discovery helpers (used by the menu)
# --------------------------------------------------------------------------
def local_ipv4() -> Optional[str]:
    """Determine the local IPv4 source address without sending application data."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except Exception:  # noqa: BLE001
        return None
    finally:
        sock.close()


def local_ipv4_addresses() -> List[str]:
    """Return IPv4 addresses of networks that are actually connected."""
    return [net["ip"] for net in connected_networks()]


# Virtual/tunnel adapters that must not slow down the Wi-Fi search.  Their
# addresses can stay visible in psutil even when they are down, and a
# Meshtastic radio never lives on a VMware/VPN subnet.
_VIRTUAL_IFACE_HINTS = (
    "vmware", "vmnet", "virtualbox", "vbox", "hyper-v", "vethernet",
    "virtual", "docker", "wsl", "loopback", "openvpn", "tap-",
    "tap windows", "tap-windows", "wireguard", "tailscale", "zerotier",
    "hamachi", "radmin", "npcap", "bluetooth", "teredo", "isatap",
    "vpn", "tunnel",
)


def _is_virtual_iface(name: str, description: str = "") -> bool:
    """True for adapters that can never host a Meshtastic radio.

    The check looks at the adapter *name* and at the driver description
    Windows reports, because a VPN tunnel is often named by a bare code
    (the VPN's Wintun adapter is just "wwan99") while its description still
    says "Wintun Tunnel".  Without the description such an adapter stayed in
    the sweep and added a whole /24 of dead addresses to every search.
    """
    low = f"{name} {description}".lower()
    return any(hint in low for hint in _VIRTUAL_IFACE_HINTS)


def _iface_descriptions() -> dict:
    """Adapter name -> driver description (Windows only, best effort).

    psutil knows adapter names but not what driver backs them, so a tunnel
    with a code-like name is indistinguishable from a real NIC.  Windows
    itself reports the description ("Wintun Tunnel", "Intel(R) Wi-Fi", …),
    which is what lets the search recognise it.  A missing or unreadable
    answer is not an error: the caller simply keeps the name-only check.
    """
    if os.name != "nt":
        return {}
    # WMI is used instead of Get-NetAdapter: the console PowerShell starts
    # with is in the OEM code page, so adapter names written in Russian come
    # back as broken bytes and would never match psutil's names.  WMI hands
    # the strings to Python as real Unicode.
    try:
        completed = subprocess.run(
            [quiet_spawn.system_powershell(), "-NoProfile", "-NonInteractive", "-Command",
             "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
             "Get-CimInstance Win32_NetworkAdapter | ForEach-Object { "
             "$_.NetConnectionID + '|' + $_.Name }"],
            capture_output=True, timeout=15, **quiet_spawn.hide_options())
        text = completed.stdout.decode("utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        return {}
    described = {}
    for line in text.splitlines():
        name, _, description = line.partition("|")
        if name.strip():
            described[name.strip()] = description.strip()
    return described


def connected_networks() -> List[dict]:
    """Enumerate only the networks this computer is connected to.

    The old scan took every IPv4 address psutil could see, including down
    VMware/TAP adapters, and probed a /24 around each one.  That is both slow
    and pointless.  Here we keep adapters that are up and have a usable IPv4
    address, prefer physical adapters and fall back to virtual ones only when
    nothing else is available.  The returned CIDR is what gets scanned next.
    """
    try:
        import psutil  # type: ignore
    except Exception:  # noqa: BLE001
        return []

    try:
        stats = psutil.net_if_stats()
        if_addrs = psutil.net_if_addrs()
    except Exception:  # noqa: BLE001
        return []

    # Read the driver descriptions once: they are what marks a tunnel whose
    # adapter name is only a code ("wwan99") as virtual.
    descriptions = _iface_descriptions()

    physical: List[dict] = []
    virtual: List[dict] = []

    for name, addrs in if_addrs.items():
        st = stats.get(name)
        if st is not None and not st.isup:
            continue  # adapter is down: never scan its stale address

        for snic in addrs:
            if getattr(snic, "family", None) != socket.AF_INET:
                continue
            try:
                ip = ipaddress.IPv4Address(snic.address)
            except ValueError:
                continue
            if (ip.is_loopback or ip.is_link_local or ip.is_unspecified
                    or ip.is_multicast):
                continue
            # 198.18.0.0/15 is reserved for benchmarking and is the default
            # address range of tunnel/VPN adapters (Wintun, WireGuard).  No
            # router or radio ever lives there.
            if ip in ipaddress.IPv4Network("198.18.0.0/15"):
                continue

            mask = getattr(snic, "netmask", None)
            try:
                iface = ipaddress.IPv4Interface(f"{ip}/{mask}")
            except ValueError:
                continue

            net = iface.network
            if net.prefixlen < 24:
                # A /16 would mean probing tens of thousands of hosts.
                # Stay inside the /24 that contains this interface.
                net = ipaddress.IPv4Network(f"{ip}/24", strict=False)

            entry = {"iface": name, "ip": str(ip), "cidr": str(net),
                     "network": net}
            bucket = virtual if _is_virtual_iface(
                name, descriptions.get(name, "")) else physical
            if all(other["cidr"] != entry["cidr"] for other in bucket):
                bucket.append(entry)

    return physical or virtual


def lan_prefixes() -> List[str]:
    """Connected network addresses (kept for diagnostics/compatibility)."""
    return [str(net["network"].network_address) for net in connected_networks()]


# The Wi-Fi search runs in two waves.  The first one asks every host in the
# connected networks whether anything listens on the radio port; a machine
# that does not answer in this time is not going to answer at all, so the
# sweep stays short.  Only the hosts that did answer are then asked what
# they are — all of them at the same time.
PORT_SWEEP_PARALLEL = 128
PORT_SWEEP_TIMEOUT = 0.8

# A radio that has just woken up may miss the first protocol frame; the
# second attempt gets the longer timeout of a radio at work.
PROBE_FIRST_TIMEOUT = 1.5
PROBE_REPEAT_TIMEOUT = 3.0
PROBE_REPEAT_PAUSE = 0.4

# Identification runs in one wave: a /24 fits in it whole, so the pass costs
# one timeout, not one timeout per group of hosts.
VERIFY_PARALLEL = 256

async def _port_open(host: str, port: int, timeout: float = 0.3) -> bool:
    """Probe the specified TCP endpoint with a bounded connection timeout."""
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port), timeout=timeout
        )
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:  # noqa: BLE001
            pass
        return True
    except Exception:  # noqa: BLE001
        return False


def _own_addresses() -> set:
    """Every IPv4 address of this computer (loopback included)."""
    try:
        import psutil  # type: ignore
        net_if_addrs = psutil.net_if_addrs()
    except Exception:  # noqa: BLE001
        return set()
    out = set()
    for addrs in net_if_addrs.values():
        for snic in addrs:
            if getattr(snic, "family", None) == socket.AF_INET:
                out.add(str(snic.address))
    return out


async def _scan_lan(port: int = MESHTASTIC_TCP_PORT,
                    networks: Optional[List[dict]] = None,
                    skip: Optional[set] = None) -> List[str]:
    """Fast sweep: hosts in the connected networks that accept *port*.

    ``skip`` holds hosts that were already asked in an earlier wave: probing
    them a second time would only repeat the same negative answer and is what
    made a second wave take as long as the first.
    """
    hosts: List[str] = []
    ours = _own_addresses()
    for entry in (connected_networks() if networks is None else networks):
        net = entry["network"]
        # The router and this computer answer the port sweep for reasons of
        # their own; neither of them can be the radio.
        for host in net.hosts():
            text = str(host)
            if text != entry.get("ip") and text not in ours:
                hosts.append(text)

    hosts = list(dict.fromkeys(hosts))
    if skip:
        hosts = [h for h in hosts if h not in skip]
    if not hosts:
        return []

    sem = asyncio.Semaphore(PORT_SWEEP_PARALLEL)

    async def probe(host: str) -> Optional[str]:
        """Complete the scan lan worker step on its owning execution context."""
        async with sem:
            return host if await _port_open(host, port,
                                            PORT_SWEEP_TIMEOUT) else None

    found = await asyncio.gather(*(probe(h) for h in hosts))
    return [h for h in found if h]


async def _scan_lan_long(port: int = MESHTASTIC_TCP_PORT,
                         networks: Optional[List[dict]] = None,
                         skip: Optional[set] = None) -> List[str]:
    """Slow pass for radios that answer late.

    Some ESP32 builds answer the very first connection several seconds after
    the request, so the fast sweep misses them.  This pass asks every host
    with a longer timeout, using a few connections at a time, so a busy
    network does not slow it down.

    Hosts in ``skip`` already got their answer from the fast sweep and are not
    asked again: a closed port that stayed closed for 0.3 s is the ordinary
    case (every phone, printer and idle host on the network), and re-probing
    all of them with a 2 s timeout is what turned a miss into a three-minute
    wait.
    """
    hosts: List[str] = []
    for entry in (connected_networks() if networks is None else networks):
        hosts.extend(str(host) for host in entry["network"].hosts())
    hosts = list(dict.fromkeys(hosts))
    if skip:
        hosts = [h for h in hosts if h not in skip]
    if not hosts:
        return []

    sem = asyncio.Semaphore(48)

    async def probe(host: str) -> Optional[str]:
        """Complete the scan lan long worker step on its owning execution context."""
        async with sem:
            return host if await _port_open(host, port, timeout=2.0) else None

    found = await asyncio.gather(*(probe(h) for h in hosts))
    return [h for h in found if h]


def _verify_hosts(hosts: List[str], port: int,
                  attempts: int = 2) -> List[tuple]:
    """Identify the hosts that answered the port sweep; keep the radios.

    The hosts are asked in parallel, so the pass costs as much as the
    slowest single answer, not as much as the sum.  A radio answers in well
    under a second; a host that stays silent for the whole timeout is not a
    radio — many routers accept a connection to any address and then say
    nothing, so silence has to end the check quickly.

    Retry every failed candidate once with a longer bounded deadline. A
    waking radio can remain silent on its first PhoneAPI exchange.
    """
    if not hosts:
        return []
    found: List[tuple] = []
    pending = list(hosts)
    for attempt in range(max(1, attempts)):
        if not pending:
            break
        if attempt:
            time.sleep(PROBE_REPEAT_PAUSE)
        timeout = PROBE_FIRST_TIMEOUT if attempt == 0 else \
            PROBE_REPEAT_TIMEOUT
        workers = max(1, min(PORT_SWEEP_PARALLEL, len(pending)))
        retry: List[str] = []
        with ThreadPoolExecutor(max_workers=workers) as pool:
            jobs = [(host, pool.submit(_fast_probe_tcp, host, port, timeout))
                    for host in pending]
            for host, job in jobs:
                try:
                    name = job.result()
                except Exception:  # noqa: BLE001
                    name = None
                if name is not None:
                    found.append((host, name))
                else:
                    retry.append(host)
        pending = retry
        if not pending:
            break
    return found


def _meshtastic_name(iface) -> str:
    """Read the connected radio name from its local node information."""
    try:
        info = iface.getMyNodeInfo() or {}
        user = info.get("user", {})
        # The radio's own long name is typed in the phone app.
        return safe_text.plain(user.get("longName") or user.get("shortName"),
                               limit=32) or "?"
    except Exception:  # noqa: BLE001
        return "?"


def _try_meshtastic_tcp(host: str, timeout: int = 12, no_nodes: bool = False,
                        port: int = MESHTASTIC_TCP_PORT):
    """Construct the session-owned TCP radio adapter."""
    from radio_tcp import RadioTCPInterface
    return RadioTCPInterface(host, connectNow=True, noNodes=no_nodes,
                             timeout=timeout, portNumber=port)


def _try_meshtastic_ble(address: str, timeout: int = 20):
    """Construct the BLE adapter with changing local heartbeat nonces."""
    from radio_ble import RadioBLEInterface
    return RadioBLEInterface(address, timeout=timeout)


def _try_meshtastic_serial(port: str, timeout: int = 12):
    """Construct the serial adapter with changing local heartbeat nonces."""
    import meshtastic.serial_interface as serial_iface
    from radio_tcp import HeartbeatMixin

    class RadioSerialInterface(HeartbeatMixin, serial_iface.SerialInterface):
        pass

    return RadioSerialInterface(port, connectNow=True, timeout=timeout)


@contextlib.contextmanager
def _quiet_meshtastic():
    """Silence meshtastic's shutdown noise while probing a radio.

    Closing a TCPInterface while its reader thread still has buffered data
    makes the library log a broken-pipe traceback to stderr.  That is harmless
    for a probe but looks scary in the menu, so hide it for a moment.
    """
    mt_logger = logging.getLogger("meshtastic")
    old_level = mt_logger.level
    mt_logger.setLevel(logging.CRITICAL)
    try:
        with open(os.devnull, "w", encoding="utf-8") as devnull, \
                contextlib.redirect_stderr(devnull):
            yield
            time.sleep(0.3)  # let the reader thread finish printing
    finally:
        mt_logger.setLevel(old_level)


_MESH_START1 = 0x94
_MESH_START2 = 0xC3
_MESH_NODELESS_CONFIG_ID = 69420


def _fast_probe_tcp(host: str, port: int = MESHTASTIC_TCP_PORT,
                    timeout: float = 2.0) -> Optional[str]:
    """Ask a radio for a nodeless config dump and return its node name.

    The meshtastic library spends several seconds tearing its reader thread
    down after a probe, which made a LAN scan feel extremely slow.  This
    speaks the same Stream API handshake directly over a plain socket, so a
    radio is identified in roughly 0.5 s (see ``want_config_id``).

    The whole exchange has one deadline.  Half of it goes to the connect and
    the first frame: most hosts simply never answer, and a router may hold a
    connection open for seconds, so waiting for the socket's own timeout
    twice would turn a sweep into a minute.
    """
    try:
        from meshtastic.protobuf import mesh_pb2
    except Exception:  # noqa: BLE001
        return None

    deadline = time.monotonic() + timeout
    sock = None
    try:
        sock = socket.create_connection((host, port),
                                        timeout=max(0.2, timeout * 0.5))
        sock.settimeout(max(0.2, timeout * 0.5))
        sock.sendall(bytes([_MESH_START2] * 32))  # wake-up bytes

        request = mesh_pb2.ToRadio()
        request.want_config_id = _MESH_NODELESS_CONFIG_ID
        body = request.SerializeToString()
        sock.sendall(bytes([_MESH_START1, _MESH_START2,
                            (len(body) >> 8) & 0xFF, len(body) & 0xFF]) + body)

        buf = b""
        my_num = None
        names: Dict[int, str] = {}
        while time.monotonic() < deadline:
            sock.settimeout(max(0.1, deadline - time.monotonic()))
            try:
                chunk = sock.recv(4096)
            except socket.timeout:
                break
            if not chunk:
                break
            buf += chunk
            while len(buf) >= 4:
                if buf[0] != _MESH_START1 or buf[1] != _MESH_START2:
                    buf = buf[1:]
                    continue
                length = (buf[2] << 8) | buf[3]
                if len(buf) < 4 + length:
                    break
                frame, buf = buf[4:4 + length], buf[4 + length:]
                message = mesh_pb2.FromRadio()
                try:
                    message.ParseFromString(frame)
                except Exception:  # noqa: BLE001
                    continue
                kind = message.WhichOneof("payload_variant")
                if kind == "my_info":
                    my_num = message.my_info.my_node_num
                elif kind == "node_info":
                    user = message.node_info.user
                    names[message.node_info.num] = (user.long_name
                                                    or user.short_name or "")
                if my_num is not None and my_num in names:
                    return names[my_num] or "?"
        if my_num is not None and my_num in names:
            return names[my_num] or "?"
        return None
    except Exception:  # noqa: BLE001
        return None
    finally:
        if sock is not None:
            with contextlib.suppress(Exception):
                sock.close()


def _probe_tcp_name(host: str, timeout: float = PROBE_FIRST_TIMEOUT,
                    port: int = MESHTASTIC_TCP_PORT) -> Optional[str]:
    """Identify a Meshtastic radio over TCP.

    A radio that speaks the protocol answers in well under a second.  The
    retry only happens when the first attempt failed *quickly* (a dropped
    frame); a slow failure means nothing is there, and retrying would only
    double the wait on hosts that are not radios.
    """
    started = time.time()
    name = _fast_probe_tcp(host, port, timeout)
    if name is not None:
        return name
    if time.time() - started < timeout * 0.5:
        time.sleep(0.1)
        return _fast_probe_tcp(host, port, timeout)
    return None


def _mdns_host(port: int, timeout: float = 1.2) -> Optional[str]:
    """Resolve meshtastic.local in the background with a hard timeout.

    Windows' resolver can stall for ~3 s when nothing answers, so it runs in a
    thread and is simply abandoned if it is too slow.
    """
    result: dict = {}

    def _resolve() -> None:
        """Complete the mdns host worker step on its owning execution context."""
        try:
            for info in socket.getaddrinfo("meshtastic.local", port,
                                            proto=socket.IPPROTO_TCP):
                result["addr"] = info[4][0]
                break
        except Exception:  # noqa: BLE001
            pass

    worker = threading.Thread(target=_resolve, daemon=True)
    worker.start()
    worker.join(timeout)
    return result.get("addr")


async def _discover_tcp_devices(port: int = MESHTASTIC_TCP_PORT,
                                networks: Optional[List[dict]] = None,
                                quiet: bool = False,
                                thorough: bool = True) -> List[dict]:
    """All Meshtastic radios reachable over TCP in the connected networks.

    Two waves.  The first sweeps the networks and keeps the hosts that
    accept the radio port; the second asks those hosts, all at the same
    time, which of them is a Meshtastic radio.  A network without a radio
    therefore costs one sweep (~1 s on a /24), and a network with one costs
    the sweep plus one identification (~0.5 s).

    ``thorough`` adds the old second sweep over hosts that never answered
    the port.  It rescues an ESP32 that sleeps through the first request, at
    the price of a few seconds of dead air; the window leaves it off.
    """
    def say(*args) -> None:
        """Complete the discover tcp devices worker step on its owning execution context."""
        if not quiet:
            print(*args)

    say(tr('Searching for Meshtastic with an open port {port} on these '
           'networks...',
            port=port,
        ))
    hosts = await _scan_lan(port, networks)
    say(tr('  answered on the port: {count}',
            count=len(hosts),
        ))
    verified = _verify_hosts(hosts, port) if hosts else []
    if thorough and len(verified) < 2:
        say(tr('  re-checking with more patience...'))
        slow = await _scan_lan_long(port, networks, skip=set(hosts))
        extra = [h for h in slow if h not in {v[0] for v in verified}]
        if extra:
            verified.extend(_verify_hosts(extra, port))

    devices: List[dict] = []
    for host, name in verified:
        devices.append({"kind": "tcp", "target": host, "port": port,
                        "label": f"{name} — {host}:{port} (Wi-Fi)"})
        say(tr('  ok: {name} — {host}:{port}',
                name=name,
                host=host,
                port=port,
            ))
    return devices


def search_place(kind: str, name_prefix: str = "") -> str:
    """Where a search of ``kind`` looks, in words for the window's line.

    The line is part of the sentence "nothing found in ...", so every
    variant is a noun phrase that a comma can introduce.  A name typed by
    the owner is untrusted like any other name.
    """
    if kind == "wifi":
        networks = connected_networks()
        if not networks:
            return tr('no network: connect the computer to Wi-Fi or Ethernet')
        shown = ", ".join(f"{net['ip']} ({net['cidr']})" for net in networks)
        return tr('networks searched: {list}', list=shown)
    if kind == "ble":
        text = tr('Bluetooth scan, 8 seconds')
        if name_prefix:
            return tr('{what}; the radio name "{name}" counts too',
                      what=text,
                      name=safe_text.plain(name_prefix, limit=32),
                  )
        return text
    if kind == "serial":
        import serial.tools.list_ports as list_ports
        ports = list(list_ports.comports())
        if not ports:
            return tr('no COM port is connected')
        shown = ", ".join(
            f"{port.device} ({safe_text.plain(port.description, limit=48) or '?'})"
            for port in ports)
        return tr('COM ports seen: {list}', list=shown)
    return ""


def scan_wifi_devices(port: int = MESHTASTIC_TCP_PORT,
                      thorough: bool = True) -> List[dict]:
    """Scan wifi devices for Bitchat and Meshtastic routing."""
    networks = connected_networks()
    if not networks:
        print(tr('Unable to determine the connected networks.'))
        print(tr('Check that the computer is connected to Wi-Fi or Ethernet.',
              ))
        return []

    print(tr('Connected networks ({count}):',
              count=len(networks),
          ))
    for net in networks:
        print(f"  • {net['iface']} — {net['ip']} ({net['cidr']})")

    # Ask the mDNS name in parallel with the port sweep — it is free when it
    # answers fast and costs nothing when it does not.
    mdns_result: dict = {}

    def _mdns() -> None:
        """Resolve the legacy local hostname without delaying the concurrent LAN sweep."""
        addr = _mdns_host(port)
        if addr:
            mdns_result["addr"] = addr

    mdns_thread = threading.Thread(target=_mdns, daemon=True)
    mdns_thread.start()

    devices = asyncio.run(_discover_tcp_devices(port, networks,
                                                thorough=thorough))
    if not devices and mdns_result.get("addr"):
        devices = asyncio.run(_discover_tcp_devices(
            port, [{"network": ipaddress.IPv4Network(
                f"{mdns_result['addr']}/32", strict=False)}],
            thorough=thorough))

    if not devices:
        print(tr('Meshtastic with port {port} was not found.',
                  port=port,
              ))
    return devices


def scan_ble_devices(seconds: float = 8.0, quiet: bool = False,
                     name_prefix: str = "meshtastic", on_found=None) -> List[dict]:
    """Meshtastic radios advertising over Bluetooth.

    ``name_prefix`` lets the radio named by the owner ("MESH-*, Heltec")
    be found as well: the console wants every Meshtastic device on the air,
    the window knows the name of the radio it is told to look for.
    """
    prefix = str(name_prefix or "").strip().lower()

    def say(*args) -> None:
        """Complete the scan ble devices worker step on its owning execution context."""
        if not quiet:
            print(*args)

    say(tr('Scanning Bluetooth for {seconds:.0f} s...',
            seconds=seconds,
        ))

    async def _scan():
        """Scan the current state for Bitchat and Meshtastic routing."""
        from radio_ble_discovery import scan
        return await scan(seconds, on_found, prefix)

    try:
        found = asyncio.run(_scan())
    except Exception as exc:  # noqa: BLE001
        say(tr('Bluetooth is unavailable: {exc}',
                exc=exc,
            ))
        return []

    if not found:
        say(tr('Meshtastic was not found over Bluetooth (on an ESP32 BLE is '
               'off while Wi-Fi is on).',
            ))
    return found


_PROBE_IDENTITY: List["BitchatBLEHandler"] = []


def _probe_announce_packet() -> bytes:
    """A signed announce used only while identifying nearby phones.

    Built once and kept: a new identity per connection costs a key pair and
    rejects the answer of a phone that already knows the previous one.
    """
    if not _PROBE_IDENTITY:
        probe = BitchatBLEHandler(None, "MeshBridge")  # type: ignore[arg-type]
        _PROBE_IDENTITY.append(probe)
    return _PROBE_IDENTITY[0].build_announce()


def _bitchat_characteristics(client) -> list:
    """Return the Bitchat characteristic objects exposed by a phone.

    Bitchat on iOS publishes the same service twice. Looking the
    characteristic up by UUID then fails with "Multiple Characteristics with
    this UUID", so callers must pass one of these objects to bleak instead.
    """
    out = []
    for service in client.services:
        if str(getattr(service, "uuid", "")).lower() not in BITCHAT_SERVICES:
            continue
        for char in getattr(service, "characteristics", []) or []:
            if str(getattr(char, "uuid", "")).lower() == BITCHAT_CHAR_UUID:
                out.append(char)
    return out


def _windows_endpoint_options(device) -> dict:
    """Preserve the address kind reported by Windows instead of guessing by MAC."""
    if sys.platform != 'win32' or device is None:
        return {}
    details = getattr(device, 'details', None)
    event = getattr(details, 'adv', None) or getattr(details, 'scan', None)
    kind = getattr(event, 'bluetooth_address_type', None)
    if kind is None:
        return {'winrt': {'use_cached_services': False}}
    try:
        kind = int(kind)
    except (TypeError, ValueError):
        return {'winrt': {'use_cached_services': False}}
    options = {'use_cached_services': False}
    if kind in (0, 1):
        options['address_type'] = 'random' if kind == 1 else 'public'
    return {'winrt': options}


async def _identify_phone(address: str, announce: bytes, *, device=None) -> dict:
    """Bound the complete probe and close even a partially opened link."""
    result = {"peer": None, "nickname": None, "char": None,
              "variants": 0, "error": None, "signing_pub": None,
              "noise_pub": None, "signature_ok": False}
    notes = []
    client = BleakClient(device if device is not None else address, timeout=12.0,
                         **_windows_endpoint_options(device))
    try:
        async with asyncio.timeout(PHONE_PROBE_TIMEOUT):
            await asyncio.wait_for(client.connect(), timeout=12.0)
            result['variants'] = len(_bitchat_characteristics(client))
            if await _read_announce(client, notes, announce, diagnostics=result):
                for raw in notes:
                    identity = _verified_announce(raw)
                    if identity is not None:
                        result.update(identity)
                        break
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        result['error'] = f'{type(exc).__name__}: {exc}'[:120]
    finally:
        with contextlib.suppress(Exception):
            await asyncio.wait_for(client.disconnect(), timeout=DISCONNECT_TIMEOUT)
    return result


def _identify_one(address: str, announce: bytes, seconds: float = 3.5) -> dict:
    """Synchronous entry point for CLI and discovery helpers."""
    return asyncio.run(_identify_phone(address, announce))


PROBE_ATTEMPTS = 3       # kept for older callers: a silent address is asked
#                          again only when its service data names a phone
PROBE_PAUSE = 0.6        # pause before a repeat, so the phone can answer
PHONE_PROBE_TIMEOUT = 20.0
PHONE_SEARCH_TIMEOUT = 45.0
PROBE_WAIT = 4.0         # seconds to wait for an announce after subscribing
PROBE_BUDGET = 20.0      # seconds one phone search may spend on probes
ANNOUNCE_MEMORY_SECONDS = 600.0   # a phone heard once is named for this long


# Windows BLE: one search at a time.  A scan that starts while a probe is
# still connecting makes both fail, so every search and every probe takes
# this lock (BLE work has always run on one thread anyway).
_BLE_LOCK = threading.Lock()

# Phone announces heard in the last few minutes: peer id -> time, nickname.
# A phone that is silent on a fresh address is still heard in the passing
# advertisements of other phones (Bitchat relays them), and that is proof
# enough to name it here; its own signature is checked on the real link.
_ANNOUNCE_MEMORY: Dict[str, Tuple[float, Optional[str]]] = {}


def _remember_announce(peer: str, nickname: Optional[str]) -> None:
    """Retain a recently verified nickname hint for discovery reuse."""
    if not peer:
        return
    now = time.time()
    for old, (seen, _nick) in list(_ANNOUNCE_MEMORY.items()):
        if now - seen > ANNOUNCE_MEMORY_SECONDS:
            _ANNOUNCE_MEMORY.pop(old, None)
    _ANNOUNCE_MEMORY[peer.lower()] = (now, nickname)


def _forget_announced(peer: Optional[str]) -> None:
    """Remove nickname hints belonging to the discarded identity."""
    if peer:
        _ANNOUNCE_MEMORY.pop(peer.lower(), None)


def _assemble_fragment(table: dict, sender: bytes, payload: bytes,
                       source_addr: Optional[str] = None) -> Optional[bytes]:
    """Bounded reassembly shared by discovery and the active connection."""
    if len(payload) <= 13:
        return None
    frag_id = payload[:8]
    index = int.from_bytes(payload[8:10], "big")
    total = int.from_bytes(payload[10:12], "big")
    inner_type = payload[12]
    if total <= 0 or total > 10000 or index >= total:
        return None
    if inner_type not in (TYPE_MESSAGE, TYPE_ANNOUNCE, 0x10, 0x11):
        return None
    now = time.monotonic()
    for key in [key for key, value in list(table.items()) if now - value["ts"] > 60]:
        del table[key]
    key = (source_addr or "", frag_id)
    if key not in table and len(table) >= 128:
        return None
    entry = table.setdefault(key, {"sender": sender, "total": total,
                                   "type": inner_type, "parts": {}, "sizes": {}, "size": 0, "ts": now})
    if entry["sender"] != sender or entry["total"] != total or entry["type"] != inner_type:
        del table[key]
        return None
    part = payload[13:]
    size = entry['size'] - entry['sizes'].get(index, 0) + len(part)
    if size > 65536 or (index not in entry['parts'] and len(entry['parts']) >= 2048):
        del table[key]
        return None
    entry['parts'][index] = seal_text(part.hex())
    entry['sizes'][index] = len(part)
    entry['size'] = size
    entry['ts'] = now
    if len(entry["parts"]) != total:
        return None
    result = b"".join(bytes.fromhex(open_text(entry["parts"][index])) for index in range(total))
    del table[key]
    return result


def _verified_announce(raw: bytes) -> Optional[dict]:
    """Accept nickname and key data only after announcement authentication."""
    parsed = BitchatBLEHandler._parse_packet(raw)
    if parsed is None or parsed[1] != TYPE_ANNOUNCE:
        return None
    sender, _kind, _timestamp, _flags, payload = parsed
    if not packet_is_fresh(_timestamp):
        return None
    if _flags & FLAG_IS_COMPRESSED:
        payload = decode_payload(payload, raw[0], max_output=MAX_ANNOUNCE_PAYLOAD)
        if payload is None:
            return None
    fields = parse_announce_fields(payload)
    signing = fields.get(3)
    noise = fields.get(2)
    if not signing or len(signing) != 32 or not noise or len(noise) != 32:
        return None
    if hashlib.sha256(noise).digest()[:SENDER_ID_SIZE] != sender:
        return None
    if not verify_packet_signature(raw, signing):
        return None
    return {"peer": sender.hex(), "nickname": safe_text.plain(
        (fields.get(1) or b"").decode("utf-8", "ignore"), limit=40) or None,
        "signing_pub": signing, "noise_pub": noise, "signature_ok": True}


async def _read_announce(client, notes: list, announce: bytes,
                         diagnostics: Optional[dict] = None) -> bool:
    """Wait for a verified announce, allowing service traffic and fragments first."""
    report = diagnostics if diagnostics is not None else {}
    report["notifications"] = 0
    for char in sorted(_bitchat_characteristics(client),
                       key=lambda candidate: -getattr(candidate, "handle", 0)):
        notes.clear()
        fragments: dict = {}
        ready = asyncio.Event()

        stream = _new_notification_stream()

        def received(_characteristic, data):
            """Capture the probe response without retaining unrelated packet contents."""
            report['notifications'] += 1
            for raw in stream.feed(bytes(data)):
                parsed = BitchatBLEHandler._parse_packet(raw)
                if parsed is None or not packet_is_fresh(parsed[2]):
                    continue
                if parsed[1] == TYPE_FRAGMENT:
                    fragment_payload = parsed[-1]
                    if parsed[3] & FLAG_IS_COMPRESSED:
                        fragment_payload = decode_payload(fragment_payload, raw[0])
                    raw = _assemble_fragment(fragments, parsed[0], fragment_payload,
                                             getattr(client, 'address', '')) if fragment_payload is not None else None
                if raw is not None and _verified_announce(raw) is not None:
                    notes.append(raw)
                    ready.set()

        try:
            await asyncio.wait_for(client.start_notify(char, received), timeout=GATT_TIMEOUT)
        except Exception as exc:
            report["error"] = safe_text.plain(str(exc), limit=120)
            continue
        try:
            try:
                await asyncio.wait_for(client.write_gatt_char(char, announce, response=True), timeout=GATT_TIMEOUT)
            except Exception:
                await asyncio.wait_for(client.write_gatt_char(char, announce, response=False), timeout=GATT_TIMEOUT)
            deadline = asyncio.get_running_loop().time() + PROBE_WAIT
            while not ready.is_set() and asyncio.get_running_loop().time() < deadline:
                if not client.is_connected:
                    break
                await asyncio.sleep(0.05)
            if ready.is_set():
                report["error"] = None
                await asyncio.sleep(random.uniform(0.3, 0.6))
                return True
        except Exception as exc:
            report["error"] = safe_text.plain(str(exc), limit=120)
        finally:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(client.stop_notify(char), timeout=DISCONNECT_TIMEOUT)
    if not report.get("error"):
        report["error"] = tr('No signed announce within {seconds:g} s ({count} notifications).',
                             seconds=PROBE_WAIT, count=report["notifications"])
    return False


def _still_advertising(address: str, seconds: float) -> Optional[bool]:
    """Is this exact address heard again? ``None`` when it cannot be told."""
    seen: list = []

    def _on_adv(device, adv) -> None:
        """Handle adv events for Bitchat and Meshtastic routing."""
        if str(getattr(device, "address", "")).upper() == address.upper():
            seen.append(True)

    async def _listen() -> None:
        """Listen for current advertisements during the bounded discovery window."""
        scanner = BleakScanner(detection_callback=_on_adv)
        await scanner.start()
        try:
            await asyncio.sleep(seconds)
        finally:
            await scanner.stop()

    try:
        asyncio.run(_listen())
    except Exception:  # noqa: BLE001
        return None
    return bool(seen)


def _identify_peers(devices: List[dict], seconds: float = 3.5) -> List[dict]:
    """Turn raw advertisers into identified phones, one live peer each.

    iOS rotates its Bluetooth address, so the same phone may advertise under
    several addresses in one scan (and Windows keeps stale ones).  Those
    extra addresses cost a real connection each: measured on one phone,
    three of its addresses were 4-12 s each while several never answered,
    so a scan of four advertisers took 86 s instead of ~10 s.  Addresses are
    therefore probed strongest signal first, one at a time, and an address
    whose service data matches a phone that has already answered is not
    probed at all: the service data carries the phone's own peer id, so the
    match names the phone, the announce afterwards proves it (a signature
    checked by ``_handle_announce`` on the real link).

    Probes still run on this one thread: Windows BLE is only reliable from
    one thread, and a full connection opened while a probe runs can time
    out even though the phone is nearby.
    """
    if not devices:
        return []

    announce = b""
    with contextlib.suppress(Exception):
        announce = _probe_announce_packet()

    with _BLE_LOCK:
        result = _identify_locked(devices, announce, seconds)

    _remember_hints(result)
    return result


def _remember_hints(phones: List[dict]) -> None:
    """Keep every phone found (and its nickname) for the next search."""
    for phone in phones:
        _remember_announce(phone.get("peer"), phone.get("nickname"))


def _identify_locked(devices: List[dict], announce: bytes,
                     seconds: float) -> List[dict]:
    """Ask advertisers who they are (it holds the BLE lock).

    Measured on Windows against two real iPhones:

    * one connection takes 2-12 s and fails often ("operation aborted",
      "device not found", ``TimeoutError``), while the same phone answers on
      the next address within a second;
    * iOS rotates its address, and the stale copies Windows keeps in its
      cache never answer at all;
    * the service data of an advertisement already starts with the phone's
      own peer id, so the phone is *named* without any connection.

    Hence three rules:

    1. a phone heard a moment ago (``_ANNOUNCE_MEMORY``) is named from its
       service data — no probe, no waiting;
    2. one phone is asked at a time, one address per phone, so a failed
       connect never consumes the time of every other phone;
    3. a failed connect is retried only on another address of the same
       phone, never on the same one: iOS aborts a repeated connect.
    """
    infos: List[dict] = []
    for dev in devices:
        # A phone that already answered during the scan needs no connection.
        answered = dev.get("probe_peer")
        info = dict(dev.get("probe_info") or {})
        info.update({"peer": answered,
                     "signature_ok": bool(dev.get("probe_signature_ok")),
                     "asked": bool(answered), "from_scan": bool(answered)})
        infos.append(info)
    by_hint: dict = {}          # peer id from the service data -> phone
    spent = [0.0]              # seconds spent probing
    tries = [0]

    def _fresh_hint(index: int) -> bool:
        """Reuse a recently verified identity hint for the same advertised peer."""
        if infos[index].get("from_scan"):
            return False
        hint = (devices[index].get("service_peer") or "").lower()
        known = _ANNOUNCE_MEMORY.get(hint) if hint else None
        if not known or time.time() - known[0] > ANNOUNCE_MEMORY_SECONDS:
            return False
        # The announce of this very phone was verified a moment ago; the
        # real link checks its signature again before anything is sent.
        infos[index] = {"peer": hint, "signature_ok": True,
                        "from_hint": True, "asked": False,
                        "nickname": known[1]}
        by_hint.setdefault(hint, hint)
        return True

    def _ask(index: int) -> dict:
        """Probe one candidate and account for the remaining discovery budget."""
        started = time.time()
        info = _identify_one(devices[index]["target"], announce, seconds)
        info["asked"] = True
        spent[0] += max(0.0, time.time() - started)
        tries[0] += 1
        log.debug("Probe %d: %s (rssi %s) -> %s %.1f s", tries[0],
                  devices[index]["target"], devices[index].get("rssi"),
                  (info.get("peer") or info.get("error") or "silent")[:40],
                  time.time() - started)
        return info

    for index in range(len(devices)):
        _fresh_hint(index)

    # One phone at a time, loudest first.  Two connections are made at most:
    # a phone that answers is found by the first one, and a phone that does
    # not answer is not going to start in the middle of a search.
    ordered = sorted((i for i in range(len(devices))
                      if not infos[i].get("peer")),
                     key=lambda i: -(devices[i].get("rssi") or -999))
    groups: Dict[str, List[int]] = {}
    for index in ordered:
        key = (devices[index].get("service_peer") or "").lower()
        if not key:
            key = devices[index]["target"]
        groups.setdefault(key, []).append(index)
    budget = max(1, min(2, len(groups)))
    done = 0
    for key, members in groups.items():
        if done >= budget:
            break
        if key and key in by_hint:
            continue                       # heard a moment ago already
        done += 1
        best = None
        for index in members:
            # The address heard last is the one iOS still listens on; the
            # older copies in the Windows cache are dead.
            info = _ask(index)
            infos[index] = info
            if info.get("peer"):
                best = info
                break
            time.sleep(random.uniform(0.4, 0.8))
        if not best:
            continue
        peer = best["peer"].lower()
        by_hint.setdefault(peer, best["peer"])
        _remember_announce(best["peer"], best.get("nickname"))
        # The other addresses of this phone carry its id in the service
        # data: they are the same phone, already found.
        for index in members:
            if not infos[index].get("peer"):
                infos[index] = {"peer": best["peer"],
                                "signature_ok": best.get("signature_ok"),
                                "asked": infos[index].get("asked", False),
                                "from_hint": True,
                                "nickname": best.get("nickname")}

    if tries[0]:
        log.info("Phone search: %d probe(s) in %.1f s", tries[0], spent[0])
        for dev, info in zip(devices, infos):
            if info.get("asked") and not info.get("peer") and info.get("error"):
                log.debug("  %s: %s", dev["target"], info.get("error"))

    # -- merge answers by peer id, drop everything that did not answer -----
    phones: List[dict] = []
    by_peer: dict = {}
    unverified = 0

    def _named(peer: str, dev: dict) -> str:
        """The nickname heard for this peer a moment ago, if any."""
        known = _ANNOUNCE_MEMORY.get(peer.lower())
        if known:
            return known[1]
        return dev.get("name") or "Bitchat"

    for dev, info in zip(devices, infos):
        peer = info.get("peer")
        if not peer:
            log.debug("Address %s did not answer as Bitchat", dev["target"])
            continue
        if info.get("asked") and not info.get("signature_ok"):
            # The connected address answered, but its announce did not prove
            # itself here (a relayed or re-signed copy).  If it answered as a
            # phone heard a moment ago, it is that phone on a fresh address:
            # the real link checks the signature again before anything is
            # sent.  Anything else is dropped, so a copied id is not offered.
            known = _ANNOUNCE_MEMORY.get(peer.lower())
            if known and time.time() - known[0] <= ANNOUNCE_MEMORY_SECONDS:
                log.debug("Address %s answered as %s (announce not verified "
                          "here)", dev["target"], peer[:4])
                info["nickname"] = info.get("nickname") or known[1]
            else:
                unverified += 1
                log.warning("Peer %s did not confirm the signature - skipped",
                            peer[:4])
                continue
        known = by_peer.get(peer)
        if known is not None:
            # Same phone reached through another (older) address.
            if dev["target"] not in known["addresses"]:
                known["addresses"].append(dev["target"])
            known["rssi"] = max(known.get("rssi") or -999,
                                dev.get("rssi") or -999)
            continue
        signing_pub = info.get("signing_pub")
        phone = {
            "kind": "bitchat",
            "target": dev["target"],
            "addresses": [dev["target"]],
            "name": dev.get("name") or "Bitchat",
            "rssi": dev.get("rssi"),
            "peer": peer,
            "peer_id": peer,
            "user_id": "@" + peer[:4],
            "nickname": info.get("nickname") or _named(peer, dev),
            "char": info.get("char"),
            "signing_pub": signing_pub,
            "noise_pub": info.get("noise_pub"),
            "fingerprint": peer_fingerprint(signing_pub) if signing_pub else "",
            "verified": bool(info.get("signature_ok")),
            "signature_ok": bool(info.get("signature_ok")),
            "service_data": dev.get("service_data"),
            "service_uuids": dev.get("service_uuids") or [],
            "label": dev.get("label") or "Bitchat",
        }
        by_peer[peer] = phone
        phones.append(phone)

    if unverified:
        print(tr('  dropped devices without a verified signature: {count}',
                  count=unverified,
              ))
    phones.sort(key=lambda d: -(d.get("rssi") or -999))
    return phones


def _best_characteristic(client):
    """Pick the Bitchat characteristic to notify/write on.

    Current Bitchat builds publish the same service twice, so ``bleak``
    refuses to resolve the characteristic by UUID ("Multiple
    Characteristics with this UUID"). The higher handle is the instance
    that actually delivers notifications, so prefer it.
    """
    chars = _bitchat_characteristics(client)
    if not chars:
        return None
    return max(chars, key=lambda c: getattr(c, "handle", 0))


class PhoneIdentificationError(RuntimeError):
    """Discovery worked, but a phone did not complete identity verification."""


def scan_bitchat_peers(seconds: float = 10.0,
                       identify: bool = True, *,
                       raise_on_error: bool = False) -> List[dict]:
    """Find phones that really run Bitchat.

    Two stages:

    1. BLE scan — keep advertisers that expose the Bitchat service.
    2. Identify — connect to each candidate and wait for its announce, which
       is the only proof that the device is a Bitchat phone. Windows keeps
       stale entries for addresses iOS has already rotated away, and those
       never answer; showing them would let the user pick a dead address.

    *identify* is only disabled by tests, where BLE is not available.
    """
    print(tr('Searching for Bitchat phones over Bluetooth ({seconds:.0f} s)...',
              seconds=seconds,
          ))

    # -- stage 1: BLE scan of raw advertisers -----------------------------
    def _scan() -> List[dict]:
        """Collect candidates, then verify each without hiding earlier successes."""
        heard: Dict[str, dict] = {}
        live_devices = {}

        def _on_adv(device, adv) -> None:
            """Handle adv events for Bitchat and Meshtastic routing."""
            uuids = {str(u).lower() for u in (adv.service_uuids or [])}
            service_data = (adv.service_data or {}).get(BITCHAT_SERVICE_UUID)
            if BITCHAT_SERVICE_UUID not in uuids and not service_data:
                return
            address = device.address
            live_devices[address] = device
            if address in heard:
                heard[address]["rssi"] = getattr(adv, "rssi", None)
                return
            # The advertised name is set on the phone's own screen: it is
            # data, and it is the only name in the list before the announce
            # arrives.
            name = safe_text.plain(adv.local_name or
                                   getattr(device, "name", ""), limit=40)
            peer_hint = (service_data[:8].hex()
                         if service_data and len(service_data) >= 8 else "")
            heard[address] = {
                "kind": "bitchat", "target": address,
                "name": name or "Bitchat",
                "rssi": getattr(adv, "rssi", None),
                # The service data starts with the phone's own peer id: the
                # same phone advertising under two addresses is recognised
                # before any connection.
                "service_peer": peer_hint,
                "first_seen": time.time(),
                "service_uuids": sorted(uuids),
                "service_data": service_data.hex() if service_data else None,
                "user_id": None, "nickname": None,
                "label": name or "Bitchat"}

        async def _work() -> None:
            """Complete the scan worker step on its owning execution context."""
            scanner = BleakScanner(detection_callback=_on_adv, scanning_mode='active')
            try:
                await asyncio.wait_for(scanner.start(), timeout=GATT_TIMEOUT)
                await asyncio.sleep(max(0.0, seconds))
            finally:
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(scanner.stop(), timeout=GATT_TIMEOUT)

            # Collect the complete scan before probing. A silent first
            # advertiser must not consume the listening window and prevent
            # another phone from ever being considered.
            grouped = {}
            for entry in sorted(heard.values(), key=lambda item: -(item.get('rssi') or -999)):
                grouped.setdefault(entry.get('service_peer') or entry['target'], entry)
            announce = _probe_announce_packet()
            for entry in list(grouped.values())[:2]:
                info = await _identify_phone(entry['target'], announce,
                                             device=live_devices.get(entry['target']))
                entry['probe'] = info
                log.debug('Probe %s -> %s', entry['target'],
                          (info.get('peer') or info.get('error') or 'silent')[:80])

        async def bounded_search():
            """Stop discovery at its deadline while returning identified participants."""
            await asyncio.wait_for(_work(), timeout=PHONE_SEARCH_TIMEOUT)

        try:
            asyncio.run(bounded_search())
        except TimeoutError:
            # Preserve a proven first result if a later phone reaches the
            # overall deadline; no pending/unverified candidate is returned.
            if not any((entry.get('probe') or {}).get('signature_ok') for entry in heard.values()):
                raise
        found = []
        failures = []
        for entry in heard.values():
            info = entry.pop("probe", None)
            if info and info.get("peer"):
                entry["probe_info"] = info
                entry["probe_peer"] = info["peer"]
                entry["probe_signature_ok"] = bool(info.get("signature_ok"))
                found.append(entry)
            elif info and info.get("error"):
                failures.append(safe_text.plain(info["error"], limit=120))
        found.sort(key=lambda d: -(d.get("rssi") or -999))
        if heard and not found and raise_on_error:
            reason = failures[-1] if failures else tr('No signed announce was received.')
            raise PhoneIdentificationError(tr('Bitchat was discovered, but identity verification failed: {reason}', reason=reason))
        return found

    try:
        candidates = _scan()
    except PhoneIdentificationError:
        raise
    except TimeoutError as exc:
        message = tr('Phone search timed out.')
        if raise_on_error:
            raise RuntimeError(message) from exc
        print(message)
        return []
    except Exception as exc:  # noqa: BLE001
        message = tr('Bluetooth is unavailable: {exc}', exc=exc)
        if raise_on_error:
            raise RuntimeError(message) from exc
        print(message)
        return []

    if not candidates:
        print(tr('No Bitchat phones were found nearby.'))
        return []

    # -- stage 2: keep only devices that prove they are Bitchat -------------
    # A phone answers during the scan itself: its iOS address is only
    # reachable for a few seconds after it advertises.  A phone that stayed
    # silent is still named, if its own service data (or the announce heard
    # a moment ago) says which phone it is.
    if identify:
        found = _identify_peers(candidates)
        if not found and raise_on_error:
            raise PhoneIdentificationError(tr('Bitchat advertisements were received, but no phone confirmed its identity.'))
        lost = len(candidates) - len(found)
        if lost:
            log.debug("%d address(es) without an answer from Bitchat", lost)
    else:
        found = candidates

    # -- stage 3: human-readable label --------------------------------------
    for dev in found:
        parts = []
        user_id = safe_text.plain(dev.get("user_id"), limit=16)
        nickname = safe_text.plain(dev.get("nickname"), limit=40)
        alias = safe_text.plain(dev.get("name"), limit=40)
        if user_id:
            parts.append(user_id)
        known = {(user_id or "").lstrip("@").lower()}
        if nickname and nickname.lower() not in known:
            parts.append(f"«{nickname}»")
            known.add(nickname.lower())
        if alias and alias != "Bitchat" and alias.lower() not in known:
            parts.append(alias)
        parts.append(dev["target"])
        if dev.get("rssi"):
            parts.append(f"{dev['rssi']} dBm")
        dev["label"] = " — ".join(parts)

    if not found:
        print(tr('Bitchat phones did not answer (the app must be open on the '
                 'screen).',
              ))
    return found


def describe_phone(phone: dict) -> str:
    """Everything observable about a phone, shown before binding.

    Every value comes from the phone itself, so each one is printed as a
    single clean line: a nickname cannot add lines that look like part of
    the dialog (a fake "Key (fingerprint)" row, for instance).
    """
    def clean(value, limit: int = 64) -> str:
        """Complete the describe phone worker step on its owning execution context."""
        return safe_text.plain(value, limit=limit) or "?"

    services = ", ".join(safe_text.names(
        phone.get("service_uuids") or [])) or tr('(none advertised)')
    lines = [
        "  Bitchat nickname : " + (clean(phone.get("nickname"))
                                   if phone.get("nickname") else tr('(none)')),
        "  Bitchat peer ID  : " + clean(phone.get("peer")),
        tr('  Key (fingerprint) : ') + clean(phone.get("fingerprint")),
        tr('  BLE address      : ') + clean(phone.get("target")),
        tr('  BLE name         : ') + clean(phone.get("name")),
        "  RSSI             : " + clean(phone.get("rssi"), limit=12),
        tr('  Services         : ') + services,
        "  Service data     : " + (clean(phone.get("service_data"), limit=120)
                                  if phone.get("service_data")
                                  else tr('(none)')),
    ]
    return "\n".join(lines)


def phone_identity(phone: Optional[dict]) -> tuple:
    """Identity confirmation follows the peer and signing key, never a nickname."""
    phone = phone or {}
    key = phone.get('signing_pub')
    if isinstance(key, (bytes, bytearray)):
        key = bytes(key)
    else:
        key = str(key or phone.get('fingerprint') or '')
    return (str(phone.get('peer') or '').lower(), key)


def unbound_phone() -> dict:
    """Stand-in phone used when scanning is unavailable."""
    return {"kind": "bitchat", "target": None, "peer": None,
            "nickname": None, "fingerprint": None, "label": "Bitchat"}


def scan_serial_devices(quiet: bool = False) -> List[dict]:
    """Scan serial devices for Bitchat and Meshtastic routing."""
    def say(*args) -> None:
        """Complete the scan serial devices worker step on its owning execution context."""
        if not quiet:
            print(*args)

    try:
        import serial.tools.list_ports as list_ports
    except Exception as exc:  # noqa: BLE001
        say(tr('pyserial is unavailable: {exc}',
                exc=exc,
            ))
        return []

    ports = list(list_ports.comports())
    if not ports:
        say(tr('No COM ports were found.'))
        return []

    devices = []
    for port in ports:
        # Only a radio is offered: a phone modem, a Bluetooth serial pair or
        # a debug board on the same laptop is not a Meshtastic device.  A
        # port whose identity is unknown stays in the list, because some
        # boards report nothing useful at all.
        known = port_is_radio(port)
        # A port description comes from the USB device itself (manufacturer
        # and product strings), so it is printed as one clean line.
        what = safe_text.plain(port.description, limit=64) or '?'
        if known is False:
            say(tr('  skipped {port} — {what}',
                    port=port.device,
                    what=what,
                ))
            continue
        devices.append({"kind": "serial", "target": port.device,
                        "label": f"{port.device} — {what} (USB)"})
    if ports and not devices:
        say(tr('No Meshtastic device on the COM ports.'))
    return devices


# USB chips that board makers put on a Meshtastic radio: Silicon Labs
# CP210x, WCH CH34x, FTDI, Prolific PL2303, Espressif (native USB) and the
# RP2040 used by cheap builds.
RADIO_USB_IDS = {
    (0x10C4, 0xEA60),   # CP2102 / CP2104
    (0x10C4, 0xEA70),   # CP2105
    (0x1A86, 0x7523),   # CH340
    (0x1A86, 0x55D4),   # CH9102 / CH343
    (0x0403, 0x6001),   # FT232
    (0x0403, 0x6015),   # FT231X
    (0x067B, 0x2303),   # PL2303
    (0x303A, 0x1001),   # ESP32-S2/S3 native USB
    (0x2E8A, 0x000A),   # RP2040
}
RADIO_PORT_HINTS = ("cp210", "ch340", "ch910", "ch343", "ft232", "ftdi",
                    "esp32", "sparkfun", "raspberry", "pico", "meshtastic")
# Hardware a phone, a modem, a computer mainboard or a debug probe reports:
# it can never be a radio, whatever the port is called.
NOT_RADIO_PORT_HINTS = ("modem", "bluetooth", "bthenum", "wwan", "mobile",
                        "jlink", "st-link", "stlink", "arduino bootloader")


def port_is_radio(port) -> Optional[bool]:
    """Does this COM port look like a Meshtastic board?

    ``True`` for a known radio chip, ``False`` for hardware that is
    certainly something else (a phone modem, a Bluetooth link), ``None``
    when the port says nothing useful.  Which COM number the board gets
    changes with every replug, so the name is never the answer.
    """
    vid = getattr(port, "vid", None)
    pid = getattr(port, "pid", None)
    if vid is not None and (vid, pid) in RADIO_USB_IDS:
        return True
    text = " ".join(str(part or "") for part in (
        getattr(port, "description", ""), getattr(port, "hwid", ""),
        getattr(port, "manufacturer", ""))).lower()
    if any(hint in text for hint in RADIO_PORT_HINTS):
        return True
    if any(hint in text for hint in NOT_RADIO_PORT_HINTS):
        return False
    return None


# --------------------------------------------------------------------------
# Meshtastic side
# --------------------------------------------------------------------------
class MeshtasticHandler:
    def __init__(self, loop: asyncio.AbstractEventLoop, transport: Optional[dict],
                 connect_timeout: int = 25, default_channel: int = 0,
                 lora_send_interval: float = 10.0,
                 history_limit: int = 1000,
                 lora_stale_seconds: float = 1800.0) -> None:
        """Initialize Meshtastic Handler state and its owned resources."""
        self.loop = loop
        self.transport = transport or {}
        self._route_token = os.urandom(16)
        self._local_radio_id = None
        self.connect_timeout = connect_timeout
        self.default_channel = max(0, min(7, int(default_channel or 0)))
        # Which Meshtastic chat the bridge is bound to:
        #   {"kind": "all"}                      — everything (default)
        #   {"kind": "channel", "index": N}      — one channel
        #   {"kind": "dm", "node": <num or id>}  — direct chat with one node
        self.target_kind = "all"
        self.target_channel = self.default_channel
        self.target_node = None
        self.interface = None
        self.ble_handler: Optional["BitchatBLEHandler"] = None
        self.private_mode_enabled = True
        self._subscribed = False
        self._stopping = False
        self._retry_base = 1 if self.transport.get('kind') == 'tcp' else 5
        self._reconnect_delay = self._retry_base
        self._max_reconnect_delay = 300 if self.transport.get('kind') == 'tcp' else 30
        self._connected_since = None
        self._reconnecting = False
        self._reconnect_state_lock = threading.Lock()
        self._interface_open_lock = threading.Lock()
        # The reconnect retry as a real task of this loop, so stop() can end
        # it instead of leaving a pending task behind.
        self._reconnect_task: Optional[asyncio.Task] = None
        # Outgoing Bitchat -> LoRa queue.  Entries are dicts with a timestamp
        # so old automatic messages can be dropped instead of flooding LoRa.
        self.pending_texts: deque = deque(maxlen=MAX_QUEUE)
        self._recent_sent: deque = deque(maxlen=50)
        self._seen_ids: deque = deque(maxlen=1000)
        # History of LoRa -> Bitchat messages.  Each entry is a dict and is
        # marked delivered once the phone has actually received it, so a
        # reconnect does not replay old messages.
        self.history_limit = max(1, min(1000, int(history_limit)))
        self.history_lora: deque = deque(maxlen=self.history_limit)
        # Air-time protection: never send Bitchat messages to LoRa faster
        # than this many seconds apart.
        self.lora_send_interval = max(0.0, float(lora_send_interval))
        self.lora_stale_seconds = max(0.0, float(lora_stale_seconds))
        self._last_send_at = 0.0
        self._flush_lock = asyncio.Lock()
        self._gui_latest: Optional[dict] = None
        self._gui_latest_tx: Optional[dict] = None
        self._gui_sent = 0
        self._gui_dropped = 0
        self._gui_last_rx = 0.0
        self._gui_last_tx = 0.0
        from radio_stats import RadioStats
        self.packet_stats = RadioStats()

    def set_ble_handler(self, handler: "BitchatBLEHandler") -> None:
        """Update ble handler and synchronize dependent Bitchat and Meshtastic routing state."""
        self.ble_handler = handler

    # -- chat target ------------------------------------------------------
    def set_chat_target(self, target: Optional[dict]) -> None:
        """Update chat target and synchronize dependent Bitchat and Meshtastic routing state."""
        kind = (target or {}).get("kind", "all")
        if kind not in ("all", "channel", "dm"):
            kind = "all"
        self.target_kind = kind
        self.target_node = None
        if kind == "channel":
            self.target_channel = max(0, min(7, int(target.get("index", 0))))
            self.default_channel = self.target_channel
        elif kind == "dm":
            node = target.get("node")
            if isinstance(node, str):
                resolved = self.resolve_destination(node)
                node = resolved if resolved is not None else node
            self.target_node = node
            self.target_channel = self.default_channel
        else:
            self.target_channel = self.default_channel

    def describe_target(self) -> str:
        """Describe target for Bitchat and Meshtastic routing."""
        if self.target_kind == "channel":
            return tr('channel {index} ({label})',
                       index=self.target_channel,
                       label=self.channel_label(self.target_channel),
                   )
        if self.target_kind == "dm":
            return tr('private chat with {node}',
                       node=self._node_label(self.target_node),
                   )
        return tr('all channels and private messages')

    def current_target(self) -> Tuple[int, Optional[object]]:
        """Return (channel, destination) for a plain Bitchat message."""
        if self.target_kind == "dm":
            num = self._target_node_num()
            return self.default_channel, (num if num is not None
                                          else f"@{self.target_node}")
        if self.target_kind == "channel":
            return self.target_channel, None
        return self.default_channel, None

    def _node_label(self, node) -> str:
        """Format the selected node name without trusting unbounded radio text."""
        if node is None:
            return "?"
        try:
            nodes = (self.interface.nodes or {}) if self.interface else {}
        except Exception:  # noqa: BLE001
            nodes = {}
        for item in nodes.values():
            if item.get("num") == node:
                user = item.get("user") or {}
                # A node's long name is set on that node by its owner.
                name = safe_text.plain(user.get("longName") or
                                       user.get("shortName"), limit=32)
                return name or str(node)
        return str(node)

    def _target_node_num(self):
        """Resolve the DM target once the radio is available."""
        node = self.target_node
        if isinstance(node, str) and not node.isdigit():
            resolved = self.resolve_destination(node)
            if resolved is not None:
                self.target_node = resolved
                return resolved
            return None
        if isinstance(node, str) and node.isdigit():
            self.target_node = int(node)
            return self.target_node
        return node

    def _same_node(self, from_id, node) -> bool:
        """Compare normalized radio node identifiers across SDK representations."""
        if node is None:
            return False
        if isinstance(node, str) and node.startswith("!"):
            return from_id.lower() == node.lower()
        if isinstance(from_id, str) and from_id.startswith("!"):
            try:
                return int(from_id[1:], 16) == int(node)
            except ValueError:
                return False
        return str(from_id) == str(node)

    def _accepts_incoming(self, is_dm: bool, channel_index: int,
                          from_id) -> bool:
        """Accept only packets belonging to the applied channel or peer route."""
        if self.target_kind == "all":
            return True
        if self.target_kind == "channel":
            return (not is_dm) and channel_index == self.target_channel
        if self.target_kind == "dm":
            num = self._target_node_num()
            return is_dm and self._same_node(from_id, num if num is not None
                                             else self.target_node)
        return True

    # -- connection -------------------------------------------------------
    def _subscribe(self) -> None:
        """Subscribe the current state for Bitchat and Meshtastic routing."""
        if not self._subscribed:
            pub.subscribe(self.on_receive, "meshtastic.receive")
            pub.subscribe(self.on_connection_lost, "meshtastic.connection.lost")
            self._subscribed = True

    def _open_interface(self):
        """Reuse an explicit PhoneAPI endpoint already owned by administrator chat."""
        from radio_ownership import acquire
        if (self.transport or {}).get('kind') in ('tcp', 'ble', 'serial'):
            return acquire(self.transport, self._open_unshared_interface)
        return self._open_unshared_interface()

    def _open_unshared_interface(self):
        """Open interface for Bitchat and Meshtastic routing."""
        kind = (self.transport or {}).get("kind")
        target = (self.transport or {}).get("target")
        port = int((self.transport or {}).get("port") or MESHTASTIC_TCP_PORT)
        if kind == "tcp" and target:
            return _try_meshtastic_tcp(target, self.connect_timeout, port=port)
        if kind == "ble" and target:
            return _try_meshtastic_ble(target, self.connect_timeout + 10)
        if kind == "serial" and target:
            return _try_meshtastic_serial(target, self.connect_timeout)
        return self._auto_connect()

    def _auto_connect(self):
        """Try supported radio candidates without creating competing reconnect loops."""
        errors = []
        if local_ipv4_addresses():
            for host in asyncio.run(_scan_lan()):
                try:
                    return _try_meshtastic_tcp(host, self.connect_timeout)
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"{host}: {exc}")
        try:
            import serial.tools.list_ports as list_ports
            hints = ("cp210", "ch340", "ch910", "ch343", "usb serial", "silicon labs")
            for port in list_ports.comports():
                if any(h in (port.description or "").lower() for h in hints):
                    try:
                        return _try_meshtastic_serial(port.device, self.connect_timeout)
                    except Exception as exc:  # noqa: BLE001
                        errors.append(f"{port.device}: {exc}")
        except Exception:  # noqa: BLE001
            pass
        raise RuntimeError("; ".join(errors) or tr('Meshtastic not found'))

    def _try_connect(self) -> bool:
        """Serialize one radio connection attempt under the interface lock."""
        with self._interface_open_lock:
            if self._stopping:
                return False
            if self.interface is not None:
                return True
            return self._try_connect_locked()

    def _try_connect_locked(self) -> bool:
        """Open and initialize the selected radio while holding interface ownership."""
        try:
            iface = self._open_interface()
        except Exception as exc:  # noqa: BLE001
            log.warning("Meshtastic is unavailable: %s", exc)
            return False
        if not self._stopping and getattr(self, 'private_required', False):
            try:
                local = getattr(getattr(iface, 'myInfo', None), 'my_node_num', None)
            except Exception:  # noqa: BLE001
                local = None
            if (type(local) is not int or not 0 < local < BROADCAST_NUM
                    or self._local_radio_id not in (None, local)):
                from radio_ownership import release
                release(iface)
                log.warning('Radio identity unavailable or changed; private bridge remains disconnected')
                return False
            self._local_radio_id = local
        tcp_keepalive(iface)
        if self._stopping:
            from radio_ownership import release
            release(iface)
            return False
        self.interface = iface
        self._subscribe()
        self._connected_since = time.monotonic()
        log.info("Meshtastic connected (%s) — node: %s",
                 self._describe_transport(), _meshtastic_name(iface))
        say(tr('[LoRa] connected: {target} — node {node}',
                target=self._describe_transport(),
                node=_meshtastic_name(iface),
            ))
        summary = self.channel_summary()
        if summary:
            log.info("LoRa channels: %s (default %d)",
                     summary, self.default_channel)
        if self.pending_texts:
            log.info("Queued for LoRa: %d", len(self.pending_texts))
            asyncio.run_coroutine_threadsafe(self.flush_texts(), self.loop)
        return True

    def _describe_transport(self) -> str:
        """Describe transport for Bitchat and Meshtastic routing."""
        kind = (self.transport or {}).get("kind")
        target = (self.transport or {}).get("target")
        if kind == "tcp":
            port = int((self.transport or {}).get("port") or MESHTASTIC_TCP_PORT)
            return f"Wi-Fi {target}:{port}"
        if kind == "ble":
            return f"Bluetooth {target}"
        if kind == "serial":
            return f"USB {target}"
        return "auto"

    def radio_metrics(self):
        """Combine packet counters with actual local-node channel telemetry."""
        result = self.packet_stats.snapshot()
        result['dropped'] = self._gui_dropped
        result['channel_utilization'] = None
        interface = self.interface
        if interface is not None:
            try:
                number = interface.localNode.nodeNum
                node = interface.nodesByNum.get(number, {})
                value = node.get('deviceMetrics', {}).get('channelUtilization')
                if isinstance(value, (int, float)) and math.isfinite(value) and 0 <= value <= 100:
                    result['channel_utilization'] = float(value)
            except (AttributeError, TypeError):
                pass
        return result

    def start(self) -> None:
        """Run the owned Bitchat and Meshtastic routing operation within this lifecycle."""
        if not self._try_connect():
            log.warning("Radio offline, retrying in the background...")
            self._schedule_reconnect()

    def _schedule_reconnect(self) -> None:
        """Schedule reconnect for Bitchat and Meshtastic routing."""
        with self._reconnect_state_lock:
            if self._stopping or not getattr(self, 'watchdog_enabled', True) or self._reconnecting or not self.loop.is_running():
                return
            self._reconnecting = True
            self._reconnect_task = asyncio.run_coroutine_threadsafe(self._reconnect_loop(), self.loop)

    async def _reconnect_loop(self) -> None:
        """Retry the selected radio with bounded backoff until stopped."""
        delay = self._reconnect_delay
        try:
            while not self._stopping and getattr(self, 'watchdog_enabled', True) and self.interface is None:
                await asyncio.sleep(delay)
                if self._stopping or not getattr(self, 'watchdog_enabled', True):
                    return
                if await asyncio.to_thread(self._try_connect):
                    log.info("Meshtastic is back online")
                    return
                delay = min(delay * 2, self._max_reconnect_delay)
                self._reconnect_delay = delay
        except asyncio.CancelledError:
            # stop() closes the interface; there is nothing to retry.
            pass
        finally:
            with self._reconnect_state_lock:
                self._reconnecting = False

    # -- pubsub callbacks -------------------------------------------------
    def _cleanup_interface(self, failed=False) -> None:
        """Detach and close the failed interface before any replacement is opened."""
        interface, self.interface = self.interface, None
        if interface is not None:
            try:
                from radio_ownership import release, invalidate
                (invalidate if failed else release)(interface)
            except Exception:
                pass

    async def health_loop(self) -> None:
        """Send local heartbeats and supervise inbound radio activity until cancellation."""
        while not self._stopping:
            await self._check_health()
            # Keep the local PhoneAPI active even when no chat traffic arrives.
            # Changing PhoneAPI nonces exclude the mesh-wide NodeInfo trigger one.
            await asyncio.sleep(30)

    async def _check_health(self) -> None:
        """Check health for Bitchat and Meshtastic routing."""
        interface = self.interface
        if interface is None:
            self._schedule_reconnect()
            return
        try:
            connected = getattr(interface, 'isConnected', None)
            if connected is not None and hasattr(connected, 'is_set') and not connected.is_set():
                raise ConnectionError('Radio interface is no longer connected')
            last_rx = getattr(interface, '_last_radio_rx', None)
            from connection_health import heartbeat_reply_supported
            if isinstance(last_rx, (int, float)) and heartbeat_reply_supported(interface) and time.monotonic() - last_rx >= 90:
                raise ConnectionError('Radio PhoneAPI is not responding')
            await asyncio.wait_for(asyncio.to_thread(interface.sendHeartbeat), timeout=10)
        except Exception as exc:
            log.warning('Radio health check failed: %s', exc)
            if self.interface is interface:
                await asyncio.to_thread(self.on_connection_lost, interface)

    def on_connection_lost(self, interface=None) -> None:
        """Handle connection lost events for Bitchat and Meshtastic routing."""
        if self._stopping or (interface is not None and interface is not self.interface):
            return
        log.warning("Lost the link to Meshtastic, reconnecting...")
        say(tr('[LoRa] link lost, reconnecting...'))
        if self._connected_since is not None:
            if time.monotonic() - self._connected_since >= 30:
                self._reconnect_delay = self._retry_base
            else:
                self._reconnect_delay = min(self._max_reconnect_delay, self._reconnect_delay * 2)
            self._connected_since = None
        truncate_logs()
        self._cleanup_interface(failed=True)
        self._schedule_reconnect()

    def _sender_name(self, from_id: str) -> str:
        """The node name the radio reports, as a clean single line.

        A Meshtastic long name is typed on that node: it may be markup, a
        bidi trick or a whole sentence, so the prefix built from it stays
        printable and short.
        """
        try:
            if self.interface and self.interface.nodes:
                node = self.interface.nodes.get(from_id)
                if node and node.get("user"):
                    name = safe_text.plain(node["user"].get("longName"),
                                           limit=32)
                    if name:
                        return name
        except Exception:  # noqa: BLE001
            pass
        return safe_text.plain(from_id, limit=32) or "unknown"

    # -- channels / addressing -------------------------------------------
    def _channels(self):
        """Return the SDK channel cache or an empty list when unavailable."""
        try:
            return list(self.interface.localNode.channels) if self.interface else []
        except Exception:  # noqa: BLE001
            return []

    @staticmethod
    def _is_enabled(ch) -> bool:
        """Report the current is enabled condition for Bitchat and Meshtastic routing."""
        try:
            return int(ch.role) != 0  # 0 = DISABLED
        except Exception:  # noqa: BLE001
            return True

    def channel_label(self, index: int) -> str:
        """Human name for a channel index, e.g. 'LongFast' or 'Family'."""
        label = _channel_label(self, index)
        if label:
            return label
        return "Primary" if index == 0 else tr('channel {index}',
                                                index=index,
                                            )

    def channel_exists(self, index: int) -> bool:
        """Check whether the selected channel is present and enabled."""
        channels = self._channels()
        if not (0 <= index < len(channels)):
            return False
        return self._is_enabled(channels[index])

    def channel_summary(self) -> str:
        """Format the enabled radio channel names for status display."""
        channels = self._channels()
        parts = []
        for i, ch in enumerate(channels):
            if not self._is_enabled(ch):
                continue
            try:
                name = ch.settings.name
            except Exception:  # noqa: BLE001
                name = ""
            parts.append(f"{i}={name or ('Primary' if i == 0 else tr('no name'))}")
        return ", ".join(parts)

    def describe_channels(self) -> str:
        """Describe channels for Bitchat and Meshtastic routing."""
        channels = self._channels()
        if not channels:
            return tr('[Bridge] the radio is unavailable, the channel list was'
                      ' '
                      'not received')
        summary = self.channel_summary()
        if not summary:
            return tr('[Bridge] there are no enabled channels')
        return (tr('[Bridge] Meshtastic channels: ') + summary
                + tr('. Default: {default}. Type "#N text" for channel N or '
                     '"/dm node text" for a private message.',
                      default=self.default_channel,
                  ))

    def resolve_destination(self, token: str):
        """Turn a node id / short name / long name into a Meshtastic node number."""
        token = token.strip()
        if not token:
            return None
        low = token.lower()
        try:
            nodes = (self.interface.nodes or {}) if self.interface else {}
        except Exception:  # noqa: BLE001
            nodes = {}
        for node in nodes.values():
            user = node.get("user") or {}
            num = node.get("num")
            if low in (str(user.get("id", "")).lower(),
                       str(user.get("longName", "")).lower(),
                       str(user.get("shortName", "")).lower()) or token == str(num):
                return num
        # Raw node id like !a1b2c3d4
        if token.startswith("!") and len(token) > 1:
            try:
                return int(token[1:], 16)
            except ValueError:
                return None
        if token.isdigit():
            return int(token)
        return None

    def on_receive(self, packet, interface=None) -> None:
        """Handle receive events for Bitchat and Meshtastic routing."""
        route_owner = self._route_token
        if self._stopping or (interface is not None and interface is not self.interface):
            return
        self.packet_stats.observe(packet)
        if getattr(self, 'private_mode_enabled', True) is False:
            return
        try:
            from message_attribution import mesh_text, radio_text
            text = mesh_text(packet)
            if not text:
                return
            # Remote bridge messages must reach the other Bitchat group.

            now = time.time()
            sent_digest = hashlib.sha256(text.encode("utf-8")).digest()
            for sent_text, sent_at in list(self._recent_sent):
                if sent_text == sent_digest and now - sent_at < 120:
                    return

            sender = self._sender_name(packet.get("fromId", "unknown"))
            try:
                channel_index = int(packet.get("channel", 0) or 0)
            except Exception:  # noqa: BLE001
                channel_index = 0
            to_num = packet.get("to")
            is_dm = to_num is not None and int(to_num) != BROADCAST_NUM
            if is_dm:
                local = getattr(getattr(self.interface, 'myInfo', None), 'my_node_num', None)
                if type(local) is not int or not self._same_node(to_num, local):
                    return
            if is_dm and getattr(self, 'public_only', False):
                return

            from_id = packet.get("fromId") or packet.get("from", "unknown")
            if getattr(self, 'private_required', False):
                # A direct address alone does not prove that this used PKI.
                # Never turn a channel-key DM into a private Bitchat message.
                from bridge_supervision import key_bytes
                from private_route import public_key
                expected = self._target_node_num()
                key = public_key(self.interface, expected) if expected is not None else None
                if (not is_dm or packet.get('pkiEncrypted') is not True or key is None
                        or not self._same_node(from_id, expected)
                        or ('from' in packet and packet['from'] != expected)
                        or ('publicKey' in packet and key_bytes(packet['publicKey']) != key)
                        or self._route_token != route_owner or not getattr(self, 'private_mode_enabled', True)
                        or (getattr(self, '_private_key', None) not in (None, key))):
                    return
                self._private_key = key
            if not self._accepts_incoming(is_dm, channel_index, from_id):
                log.debug("Skipping a message outside the chosen chat: %s, channel %d",
                          sender, channel_index)
                return

            packet_id = packet.get("id")
            identity = (packet.get('fromId') or packet.get('from'), channel_index, packet_id)
            if packet_id is not None:
                if identity in self._seen_ids:
                    return
                self._seen_ids.append(identity)

            if is_dm:
                prefix = f"[Mesh DM: {sender}]"
            elif channel_index:
                prefix = f"[Mesh: {sender} / {self.channel_label(channel_index)}]"
            else:
                prefix = f"[Mesh: {sender}]"
            # The text comes from another node and is forwarded to a phone:
            # it is data, so it is bounded and cannot imitate a tag.  The
            # duplicate check above has already seen it exactly as sent.
            text = BitchatBLEHandler._clean_message(radio_text(text))
            if not text:
                return

            where = tr('private') if is_dm else tr('channel {index}',
                                                     index=channel_index,
                                                 )
            log.info("(LoRa -> BLE) from %s, %s: %d chars",
                     sender, where, len(text))
            # The text itself never reaches the console: only the fact that
            # something arrived.
            say(tr('[LoRa] {sender}: message ({chars} chars)',
                    sender=sender,
                    chars=len(text),
                ))
            presentation = getattr(self, 'presentation', None)
            if is_dm and presentation is not None:
                from message_attribution import forwarded_message
                body = forwarded_message(text, 'Meshtastic', sender, presentation, limit=255)
            else:
                body = f"{prefix} {text}"
            entry = {
                "ts": time.time(),
                "sealed": seal_text(body),
                "delivered": False,
                "route_owner": route_owner,
            }
            if self._route_token != route_owner or not getattr(self, 'private_mode_enabled', True):
                return
            self.history_lora.append(entry)
            collapse_duplicate_entries(self.history_lora)
            self._gui_last_rx = time.time()
            self._gui_latest = {"direction": "rx", "author": sender,
                                "kind": tr('from LoRa'), "chars": len(text),
                                "at": self._gui_last_rx}
            if self.ble_handler and self.loop.is_running():
                asyncio.run_coroutine_threadsafe(
                    self.ble_handler.deliver_history(entry), self.loop
                )
        except Exception as exc:  # noqa: BLE001
            log.error("Failed to handle a LoRa packet: %s", exc)

    # -- sending ----------------------------------------------------------
    def _notify_bitchat(self, text: str) -> None:
        """Best-effort notice back to Bitchat peers from a worker thread."""
        if not self.ble_handler:
            return
        try:
            if self.loop.is_running():
                asyncio.run_coroutine_threadsafe(
                    self.ble_handler.broadcast(text), self.loop)
        except Exception:  # noqa: BLE001
            pass

    def _resolve_target(self, channel: Optional[int], destination):
        """Return (channel, destination, unresolved_token)."""
        ch = self.default_channel if channel is None else int(channel)
        if isinstance(destination, str) and destination.startswith("@"):
            token = destination[1:]
            resolved = self.resolve_destination(token)
            if resolved is None:
                return ch, f"@{token}", token
            return ch, resolved, None
        return ch, destination, None

    def enqueue_text(self, text: str, channel: Optional[int] = None,
                     destination=None, manual: bool = False,
                     history_entry: Optional[dict] = None) -> bool:
        """Put a message into the rate-limited LoRa send queue."""
        ch, dest, _unresolved = self._resolve_target(channel, destination)
        entry = {
            "ts": time.time(),
            "queued_at": time.time(),
            "sealed": seal_text(text),
            "channel": ch,
            "destination": dest,
            "manual": bool(manual),
            "history": history_entry,
        }
        if len(self.pending_texts) >= MAX_QUEUE:
            return False
        self.pending_texts.append(entry)
        target = (tr('private {dest}',
                      dest=dest,
                  ) if dest is not None else tr('channel {index}',
                                                                      index=ch,
                                                                  ))
        log.info("(BLE -> LoRa queue) [%s] %d chars", target, len(text))
        if self.loop.is_running():
            asyncio.run_coroutine_threadsafe(self.flush_texts(), self.loop)
        return True

    def send_text(self, text: str, channel: Optional[int] = None,
                  destination=None) -> bool:
        """Send immediately (used by --test-send)."""
        if (channel is None and destination is None
                and self.target_kind == "dm" and self.target_node is not None):
            num = self._target_node_num()
            destination = num if num is not None else f"@{self.target_node}"
        ch, dest, unresolved = self._resolve_target(channel, destination)
        if unresolved is not None:
            log.error("Node \"%s\" not found — the message was skipped", unresolved)
            self._notify_bitchat(
                tr('[Bridge] node "{node}" not found, the message was not sent',
                    node=unresolved,
                ))
            return True
        if self.interface is None:
            self.enqueue_text(text, ch, dest, manual=True)
            return False
        entry = {"ts": time.time(), "queued_at": time.time(),
                 "sealed": seal_text(text),
                 "channel": ch, "destination": dest, "manual": True,
                 "history": None}
        ok = self._send_entry(entry)
        if not ok and not self._stopping:
            self.pending_texts.append(entry)
        return ok

    def _send_entry(self, entry: dict) -> bool:
        """Serialize shared SDK mutations without moving administrator text into bridge queues."""
        from radio_ownership import operation
        with operation(self.interface):
            return self._send_entry_owned(entry)

    def _send_entry_owned(self, entry: dict) -> bool:
        """Send entry for Bitchat and Meshtastic routing."""
        history = entry.get('history')
        interface, route_owner = self.interface, self._route_token
        shared = getattr(interface, '_meshbridge_shared', False) is True

        def authorized():
            return (not self._stopping and interface is self.interface and route_owner == self._route_token
                    and getattr(self, 'private_mode_enabled', True)
                    and (not (shared or isinstance(history, dict))
                        or getattr(self, 'private_source_guard', lambda: True)())
                    and (not isinstance(history, dict) or (
                        history.get('route_owner', route_owner) == route_owner
                        and history.get('source', 'ble') == getattr(self, 'private_source', 'ble')
                        and (not self.ble_handler or (self.ble_handler.sync_policy.to_meshtastic
                            and self.ble_handler.may_forward(history.get('peer')))))))

        if isinstance(history, dict) and not authorized():
            return False
        private_key = None
        if getattr(self, 'private_required', False):
            from private_route import public_key
            destination = entry.get('destination')
            expected = self._target_node_num()
            local = getattr(getattr(self.interface, 'myInfo', None), 'my_node_num', None)
            if (type(expected) is not int or not 0 < expected < BROADCAST_NUM
                    or expected == local or destination != expected or self.interface is None):
                return False
            private_key = public_key(self.interface, expected)
            if private_key is None or getattr(self, '_private_key', None) not in (None, private_key):
                return False
            self._private_key = private_key
        from message_attribution import radio_text
        text = radio_text(open_text(entry.get("sealed")))
        if not text:
            # Unreadable buffer entry: nothing to send, never retry it.
            return True
        ch = int(entry.get("channel") or 0)
        destination = entry.get("destination")
        if isinstance(destination, str) and destination.startswith("@"):
            token = destination[1:]
            resolved = self.resolve_destination(token)
            if resolved is None:
                log.error("Node \"%s\" not found — the queued message was skipped",
                          token)
                self._notify_bitchat(
                    tr('[Bridge] node "{node}" not found, the message was not '
                       'sent',
                        node=token,
                    ))
                return True  # drop it instead of retrying forever
            destination = resolved
            entry["destination"] = resolved
        expect_ack = destination not in (None, BROADCAST_NUM, '^all', '!ffffffff')
        token = self.packet_stats.begin(expect_ack)
        started = time.monotonic()
        try:
            if destination is not None:
                log.info("(BLE -> LoRa) [private %s] %d chars",
                         destination, len(text))
            elif ch:
                log.info("(BLE -> LoRa) [channel %d %s] %d chars", ch,
                         self.channel_label(ch), len(text))
            else:
                log.info("(BLE -> LoRa) %d chars", len(text))
            kwargs = {"channelIndex": ch}
            if destination is not None:
                kwargs["destinationId"] = destination
            if expect_ack:
                kwargs['wantAck'] = True
                kwargs['onResponse'] = lambda packet: self.packet_stats.response(token, packet)
            if private_key is not None:
                from meshtastic.protobuf import portnums_pb2
                kwargs.update(portNum=portnums_pb2.PortNum.TEXT_MESSAGE_APP,
                              pkiEncrypted=True, publicKey=private_key,
                              onResponseAckPermitted=True)
                if not authorized():
                    self.packet_stats.rejected(token)
                    return False
                if shared:
                    interface.send_guarded('sendData', (text.encode('utf-8'),), kwargs, authorized,
                        private_scope=(local, expected, private_key))
                else:
                    interface.sendData(text.encode('utf-8'), **kwargs)
            else:
                self.interface.sendText(text, **kwargs)
        except Exception as exc:  # noqa: BLE001
            self.packet_stats.rejected(token)
            if private_key is not None and not authorized():
                return False
            log.error("Sending to LoRa failed: %s", exc)
            self.on_connection_lost()
            return False
        self.packet_stats.accepted(token, time.monotonic() - started)
        # Only a successful send goes into the echo filter: a failed attempt
        # must not suppress the same text when it is really received later.
        self._recent_sent.append(
            (hashlib.sha256(text.encode()).digest(), time.time()))
        return True

    async def flush_texts(self) -> None:
        """Send queued messages one-by-one with air-time spacing."""
        if self._flush_lock.locked():
            return
        async with self._flush_lock:
            sent = 0
            while self.pending_texts and not self._stopping:
                entry = self.pending_texts[0]
                if entry.get('submitted'):
                    self.pending_texts.popleft()
                    continue
                history = entry.get('history')
                if isinstance(history, dict) and self.ble_handler:
                    if not self.ble_handler.sync_policy.to_meshtastic:
                        break
                    if not self.ble_handler.may_forward(history.get('peer')):
                        self.pending_texts.popleft()
                        history['queued_lora'] = False
                        continue
                if self.interface is None:
                    break
                age = time.time() - float(entry.get("queued_at")
                                          or entry.get("ts") or 0)
                if self.lora_stale_seconds and age > self.lora_stale_seconds:
                    self.pending_texts.popleft()
                    say(tr('[LoRa] stale message skipped (the content is not '
                           'printed)',
                        ))
                    self._gui_dropped += 1
                    self._gui_latest = {"direction": "drop", "author": "",
                                        "kind": tr('stale'), "chars": 0,
                                        "at": time.time()}
                    hist = entry.get("history")
                    if isinstance(hist, dict):
                        hist["queued_lora"] = False
                        hist["dropped"] = True
                    continue
                wait = self.lora_send_interval - (time.time() - self._last_send_at)
                if wait > 0:
                    await asyncio.sleep(wait)
                if self.interface is None or self._stopping:
                    break
                # Settings may change while airtime pacing yields the loop.
                # Restart validation rather than submitting the captured item
                # after its author, direction or batch permission was revoked.
                if not self.pending_texts or self.pending_texts[0] is not entry:
                    continue
                if isinstance(history, dict) and self.ble_handler:
                    if not self.ble_handler.sync_policy.to_meshtastic:
                        break
                    if not self.ble_handler.may_forward(history.get('peer')):
                        continue
                ok = await asyncio.to_thread(self._send_entry, entry)
                if not ok:
                    break
                self._last_send_at = time.time()
                entry['submitted'] = True
                if self.pending_texts and self.pending_texts[0] is entry:
                    self.pending_texts.popleft()
                sent += 1
                hist = entry.get("history")
                if isinstance(hist, dict):
                    hist["sent_lora"] = True
                self._gui_sent += 1
                self._gui_last_tx = self._last_send_at
                self._gui_latest = {
                    "direction": "tx",
                    "author": (hist or {}).get("name", "") if isinstance(hist, dict) else "",
                    "kind": tr('to LoRa'),
                    "chars": len(open_text(entry.get("sealed"))),
                    "at": self._gui_last_tx,
                }
                self._gui_latest_tx = dict(self._gui_latest)
            if sent:
                say(tr('[LoRa] sent from the queue: {sent} ({left} left)',
                        sent=sent,
                        left=len(self.pending_texts),
                    ))

    async def text_flush_loop(self) -> None:
        """Keep trying to drain the outgoing queue while the radio is up."""
        while not self._stopping:
            await asyncio.sleep(5)
            if self.pending_texts and self.interface is not None:
                await self.flush_texts()

    def send_history_entry(self, entry: dict) -> bool:
        """Queue one Bitchat history item for LoRa."""
        if entry.get('route_owner', self._route_token) != self._route_token:
            return False
        text = open_text(entry.get("sealed"))
        if not text:
            return False
        if getattr(self, 'private_required', False):
            from meshtastic.protobuf import mesh_pb2
            if len(text.encode('utf-8')) > mesh_pb2.Constants.DATA_PAYLOAD_LEN:
                if not entry.get('oversize'):
                    log.error('Private radio text exceeds the payload limit; retained in its conversation buffer')
                entry['oversize'] = True
                return False
        ok = self.enqueue_text(text, channel=entry.get("channel"),
                               destination=entry.get("destination"),
                               manual=True, history_entry=entry)
        if ok:
            entry["queued_lora"] = True
        return ok

    def stop(self) -> None:
        """Stop owned Bitchat and Meshtastic routing work and release its resources."""
        self._stopping = True
        task = self._reconnect_task
        if task is not None and not task.done():
            loop = self.loop
            if loop.is_running() and not loop.is_closed():
                try:
                    loop.call_soon_threadsafe(task.cancel)
                except RuntimeError:
                    pass
        self._reconnect_task = None
        if self._subscribed:
            pub.unsubscribe(self.on_receive, "meshtastic.receive")
            pub.unsubscribe(self.on_connection_lost, "meshtastic.connection.lost")
            self._subscribed = False
        self._cleanup_interface()


# --------------------------------------------------------------------------
# Bitchat side
# --------------------------------------------------------------------------
class BitchatBLEHandler:
    MAX_SESSION_PEERS = 4096

    def __init__(self, loop: asyncio.AbstractEventLoop, nickname: str,
                 scan_seconds: float = 3.0, history_limit: int = 1000,
                 target_address: Optional[str] = None,
                 full_sync: bool = False,
                 target_peer: Optional[str] = None, *, client_mode: bool = False,
                 identity=None) -> None:
        """Initialize Bitchat BLEHandler state and its owned resources."""
        self.loop = loop
        self.client_mode = client_mode
        self.public_relay_enabled = True
        self.private_delivery_callback = None
        self.relay_chat_callback = None
        self.connection_error_callback = None
        self.neighbor_callback = None
        self.endpoint_info = {}
        self.chat_callback = None
        self.public_message_callback = None
        self.peer_callback = None
        self.noise_callback = None
        self.peer_noise_keys = {}
        self._retry_after = {}
        # The bridge's own nickname goes into an announce: it is cleaned like
        # anything else that will be shown on another screen.
        self.nickname = safe_text.plain(nickname, limit=32) or "MeshBridge"
        self.scan_seconds = scan_seconds
        self.history_limit = max(1, min(1000, int(history_limit)))
        # When set, only this BLE address may be bridged (other people's
        # phones nearby must never receive our traffic). iOS rotates its
        # Bluetooth address, so a list of known addresses is accepted.
        self.target_address = (target_address or "").strip() or None
        self.target_addresses = {
            a.strip().lower()
            for a in (self.target_address or "").split(",")
            if a.strip()
        }
        # Bitchat characteristic object per connected address (see _write_raw).
        self._chars: Dict[str, object] = {}
        # Peer id last seen from each connected address, so the bridge can
        # recognise its own phone even after the address rotated.
        self.peer_ids: Dict[str, str] = {}
        # Timestamp of the last packet received from each address, and of the
        # last keepalive sent. Used by the watchdog to detect a dead link.
        self._last_seen: Dict[str, float] = {}
        # When each link was opened; the watchdog gives a new link a grace
        # period of LINK_TIMEOUT before it expects packets from the phone.
        self._opened_at: Dict[str, float] = {}
        # Last keepalive sent to each address, and the last "who are you"
        # reminder sent to a link that has not answered yet.
        self._last_keepalive: Dict[str, float] = {}
        self.last_nudge: Dict[str, float] = {}
        # Stable Bitchat identity of the chosen phone (8 bytes as hex). This is
        # confirmed in the console for the current session only; it is never
        # written to the config file.
        self.target_peer = (target_peer or "").strip().lower() or None
        # Ed25519 signing key of every peer whose announce proved itself.
        # Messages from a sender without a verified key are dropped.
        self.peer_keys: Dict[str, bytes] = {}
        self.peer_fingerprints: Dict[str, str] = {}
        self._rejected_packets = 0
        # One phone, one link, for the whole session. The binding can only be
        # changed with the explicit console command.
        self.bound_peer: Optional[str] = self.target_peer
        # Two confirmations for private channels are asked once per session.
        self.private_confirmed = False
        # Full two-way sync: forward every incoming message to the other side
        # immediately, in addition to the normal one-way behaviour.
        self.full_sync = bool(full_sync)
        self.sync_policy = SyncPolicy('both' if full_sync else 'bitchat')
        self._sync_due = time.monotonic() + 60
        self._sync_batch_lock = asyncio.Lock()
        # Which Bitchat senders may reach LoRa (see DEFAULT_CONFIG):
        #   "bound"  — only the bound phone (strict, default);
        #   "custom" — the bound phone plus peer ids listed in
        #              ``bitchat_sources`` (every key proven by an announce);
        #   "replies" — the bound phone plus phones it answered in the public
        #              chat (learned live, see ``_note_public_traffic``);
        #   "all"    — any sender that arrives on the phone link, including
        #              fragments with no verifiable signature (a fragment
        #              carries only a sender id, so authorship cannot be
        #              proven there — the user accepts this explicitly).
        # "custom" never becomes active without its list, so a plain restart
        # cannot silently widen what leaves the radio.
        self.forward_mode: str = "bound"
        self.bitchat_sources: set = set()
        # Phones the owner has *answered* in the public chat ("replies" mode).
        # In that mode a message from someone reaches LoRa only after the bound
        # phone has posted after them in the same public chat, which is what an
        # owner answering a stranger looks like on the wire.  Keyed exactly
        # like ``bitchat_sources``.  Never stored in the config file.
        self.bitchat_replied: set = set()
        # Peer id whose message was the last one seen in the public chat, and
        # the number of that message.  When the bound phone posts after it,
        # that peer is marked as answered.  Only ids and a counter are kept,
        # never the text.
        self._last_public_sender: Optional[str] = None
        self._public_counter: int = 0
        self._last_public_seq: int = 0
        # Address of the link the current chain of fragments arrived on; it
        # picks the right per-link fragment table in _handle_fragment.
        self._fragment_addr: Optional[str] = None
        # Forward mode remembered in the config file.  "custom" is kept
        # strict until its (never stored) phone list is picked in the console.
        self.saved_forward_mode: str = "bound"
        self.connected: Dict[str, BleakClient] = {}
        self.connecting: set = set()
        self._connection_tasks = set()
        self._active_clients = {}
        self._last_successful_write = {}
        # Addresses that carried the bound phone during this session; they are
        # tried first after a drop instead of a full scan.
        self._known_addresses: set = {address.strip() for address in (target_address or '').split(',') if address.strip()}
        # Addresses whose probe has just received a signed announce from the
        # bound phone; the next link is opened there without another scan.
        self._live_from_scan: set = set()
        # Peer id carried in the advertisement of each address (Bitchat puts
        # it into the service data).  This is only a routing hint: the
        # identity is still proven by a signed announce before any message is
        # accepted.
        self.advertised_peers: Dict[str, str] = {}
        self._write_locks = {}
        self.meshtastic: Optional[MeshtasticHandler] = None
        self.peer_nicknames: Dict[str, str] = {}
        # Announce nickname of a peer that is not the bound phone, keyed by
        # "peer:<id>" — kept apart so the bound phone's name can never be
        # overwritten.  BLE name per address is only a last resort for peers
        # which never announced.
        self.peer_aliases: Dict[str, str] = {}
        self.peer_hostnames: Dict[str, str] = {}
        self._seen_packets: deque = deque(maxlen=1000)
        # Reassembled frames, keyed by (BLE address, fragment id): a fragment
        # table per link, so a fragment from a second phone can never be glued
        # into a frame that the first phone started.
        self._fragments: Dict[Tuple[str, bytes], dict] = {}
        self._notification_streams = {}
        self._stopping = False
        self._bluetooth_warned = False
        # Last N Bitchat messages, kept for the manual "send last 5/10/20/50"
        # sync.  They are never sent to LoRa automatically.  The text itself
        # is only held sealed inside the entry; nothing readable is kept
        # beside it, not even a preview.
        self.history_bitchat: deque = deque(maxlen=self.history_limit)
        # Recently delivered LoRa -> Bitchat bodies, used to filter echoes
        # (digests only, never the text).
        self._recent_outgoing: deque = deque(maxlen=200)
        self._delivery_lock = asyncio.Lock()
        # Indicators for a user interface (gui/).  Only counters, a kind and
        # a name: never the text of a message.
        self._gui_latest: Optional[dict] = None
        self._gui_sent = 0
        self._gui_dropped = 0
        self._gui_last_rx = 0.0
        self._gui_last_tx = 0.0
        self._announced = False

        # PeerID in Bitchat = sha256(Noise public key)[:8] (see PeerID.swift)
        self.signing_key = identity.signing_key if identity else nacl.signing.SigningKey.generate()
        self.signing_pub = bytes(self.signing_key.verify_key)
        self.noise_private = identity.noise_private if identity else nacl.bindings.crypto_box_keypair()[1]
        self.noise_public = nacl.bindings.crypto_scalarmult_base(self.noise_private)
        self.my_id = hashlib.sha256(self.noise_public).digest()[:SENDER_ID_SIZE]
        log.info("Bitchat identity: %s (nick: %s)", self.my_id.hex(), nickname)

    def set_meshtastic_handler(self, handler: MeshtasticHandler) -> None:
        """Update meshtastic handler and synchronize dependent Bitchat and Meshtastic routing state."""
        self.meshtastic = handler

    # -- encoding ---------------------------------------------------------
    @staticmethod
    def _pad(data: bytes) -> bytes:
        """Apply the deployed packet padding format before transport encryption."""
        for block in PAD_BLOCK_SIZES:
            if len(data) + 16 <= block:
                need = block - len(data)
                if 0 < need <= 255:
                    return data + bytes([need]) * need
                return data
        return data

    def build_packet(self, packet_type: int, payload: bytes,
                     recipient: Optional[bytes] = None, pad: bool = False) -> bytes:
        """Build packet for Bitchat and Meshtastic routing."""
        from bitchat_wire import encode_payload
        payload, compression_flag = encode_payload(payload)
        header = bytearray([PACKET_VERSION, packet_type, TTL])
        header += struct.pack(">Q", int(time.time() * 1000))
        flags = FLAG_HAS_SIGNATURE | (FLAG_HAS_RECIPIENT if recipient else 0) | compression_flag
        header.append(flags)
        header += struct.pack(">H", len(payload))

        # Signature covers the padded unsigned packet with TTL=0 and without
        # the HAS_SIGNATURE flag (BitchatPacket.toBinaryDataForSigning()).
        signing_header = bytearray(header)
        signing_header[2] = 0x00
        signing_header[11] = flags & ~FLAG_HAS_SIGNATURE
        unsigned = bytearray(signing_header) + self.my_id
        if recipient:
            unsigned += recipient[:RECIPIENT_ID_SIZE]
        unsigned += payload
        signature = self.signing_key.sign(self._pad(bytes(unsigned))).signature

        packet = bytearray(header) + self.my_id
        if recipient:
            packet += recipient[:RECIPIENT_ID_SIZE]
        packet += payload
        packet += signature
        return self._pad(bytes(packet)) if pad else bytes(packet)

    def build_private_packet(self, packet_type: int, payload: bytes, peer: str) -> bytes:
        """Build private packet for Bitchat and Meshtastic routing."""
        if packet_type not in (0x10, 0x11) or len(bytes.fromhex(peer)) != 8:
            raise ValueError('Invalid private packet destination')
        header = bytes([1, packet_type, TTL]) + struct.pack('>Q', int(time.time() * 1000))
        header += bytes([FLAG_HAS_RECIPIENT]) + struct.pack('>H', len(payload))
        packet = header + self.my_id + bytes.fromhex(peer) + payload
        return self._pad(packet) if packet_type == 0x11 else packet

    def build_announce(self) -> bytes:
        """Build announce for Bitchat and Meshtastic routing."""
        payload = bytearray()
        name = self.nickname.encode("utf-8")[:255]
        payload += bytes([0x01, len(name)]) + name
        payload += bytes([0x02, len(self.noise_public)]) + self.noise_public
        payload += bytes([0x03, len(self.signing_pub)]) + self.signing_pub
        return self.build_packet(TYPE_ANNOUNCE, bytes(payload), recipient=BROADCAST_ID)

    # -- decoding ---------------------------------------------------------
    def _decompress(self, payload: bytes, version: int = 1) -> Optional[str]:
        """Decode compressed payloads within the application size limit."""
        raw = decode_payload(payload, version)
        return raw.decode('utf-8', 'replace') if raw is not None else None

    def _handle_packet(self, sender: bytes, packet_type: int, timestamp: int,
                       flags: int, payload: bytes, raw: Optional[bytes] = None,
                       client=None, source_addr: Optional[str] = None) -> None:
        """Handle packet for Bitchat and Meshtastic routing."""
        if sender == self.my_id:
            return
        if not packet_is_fresh(timestamp):
            self._rejected_packets += 1
            log.debug('Packet rejected: timestamp outside live-message window')
            return
        short_id = sender.hex()[-4:]
        if packet_type == TYPE_ANNOUNCE:
            # An announce carries the key that has to verify it, so it is
            # checked only after its fields are read (and only once).  It is
            # read even while the mode refuses it: the key is what a later
            # message from this peer will be checked against.
            self._handle_announce(sender, payload, short_id, raw, client,
                                  source_addr=source_addr)
            return

        if self.client_mode and packet_type in PRIVATE_PAYLOAD_BOUNDS:
            if self.noise_callback and raw and raw[11] & FLAG_HAS_RECIPIENT:
                header_size = 14 if raw[0] == 1 else 16
                recipient = raw[header_size + 8:header_size + 16]
                if recipient == self.my_id:
                    minimum, maximum = PRIVATE_PAYLOAD_BOUNDS[packet_type]
                    if flags & FLAG_IS_COMPRESSED:
                        payload = decode_payload(payload, raw[0], max_output=maximum)
                    if payload is not None and minimum <= len(payload) <= maximum:
                        self.noise_callback(sender.hex(), packet_type, bytes(payload))
            return

        if packet_type not in (TYPE_MESSAGE, TYPE_FRAGMENT):
            # Service traffic (group, noise, voice, files, relayed Nostr, …).
            # Its body is ciphertext or binary, so it can never become a LoRa
            # message; it is dropped before any decoding or signature work.
            log.debug("Service packet %s of type 0x%02x skipped", short_id,
                      packet_type)
            return

        if packet_type == TYPE_MESSAGE and flags & FLAG_HAS_RECIPIENT:
            # Ordinary public text may be broadcast or omit the recipient.
            # Only the authenticated Noise handler accepts addressed text.
            if not raw:
                return
            recipient_offset = (HEADER_SIZE_V1 if raw[0] == 1 else 16) + SENDER_ID_SIZE
            if raw[recipient_offset:recipient_offset + RECIPIENT_ID_SIZE] != BROADCAST_ID:
                return

        # Everything else is checked against the key learned from a verified
        # announce, before anything is decoded, so unverified data never
        # reaches the text pipeline.
        allowed = self._packet_allowed(sender, raw, source_addr)
        if self.client_mode:
            known = self.peer_keys.get(sender.hex())
            allowed = bool(known and raw and verify_packet_signature(bytes(raw), known))
        if not allowed:
            self._rejected_packets += 1
            log.debug("Packet %s rejected: not verified or not our peer",
                      short_id)
            return
        key = (sender, timestamp, packet_type, hashlib.sha256(payload).digest())
        if key in self._seen_packets:
            return
        self._seen_packets.append(key)
        # A message is what it is: the body is never read as a command, a
        # destination or a name whatever it starts with.  The only exception
        # is the owner's own phone, which may use the documented /dm and /c
        # prefixes (see ``_on_bitchat_text``); a stranger's text with the
        # same prefix stays plain text for that sender.
        if flags & FLAG_IS_COMPRESSED:
            text = self._decompress(payload, raw[0] if raw else 1)
            if text is None:
                return
        else:
            text = payload.decode("utf-8", errors="ignore")

        if packet_type == TYPE_MESSAGE:
            name = self._display_name(sender, source_addr)
            self._note_public_traffic(sender.hex(), source_addr)
            text = self._clean_message(text)
            if not text:
                return
            if self.client_mode and self.public_message_callback:
                identity = hashlib.sha256(sender + str(timestamp).encode() + payload).hexdigest()
                self.public_message_callback(identity, sender.hex(), name, text)
            if self.client_mode and self.chat_callback:
                self.chat_callback(sender.hex(), name, text, False)
            if not self.client_mode or (self.meshtastic is not None and self.public_relay_enabled and self._packet_allowed(sender, raw, source_addr)):
                self._on_bitchat_text(text, name, sender.hex())

    @staticmethod
    def _looks_like_tool_call(text: str) -> bool:
        """A message that tries to read like a tag or a tool call."""
        words = text.lower()
        if "```" in words:
            return True
        return any(mark in words[:40] for mark in (
            "<|", "|>", "assistant:", "system:", "javascript:",
            "<script", "</tool"))

    @staticmethod
    def _clean_message(text: str) -> str:
        """Incoming text as one bounded line, tags kept as written text.

        The body is already never executed; this only stops a message from
        imitating a tag or a tool call in a log, in a window or in a chat,
        and caps its length so one packet cannot fill the screen or the
        LoRa queue with a kilobyte of noise.
        """
        line = safe_text.plain(text, limit=safe_text.TEXT_LIMIT)
        if not line:
            return ""
        if BitchatBLEHandler._looks_like_tool_call(line):
            # The text stays readable; the angle brackets cannot become a
            # tag in a window and the console shows what arrived.  A fence
            # loses its backticks so it is not a code block either.
            line = line.replace("<", "\u2039").replace(">", "\u203a")
            if "```" in line:
                line = line.replace("```", "\u00b7\u00b7\u00b7")
        return line

    def _note_public_traffic(self, peer: str, source_addr: Optional[str]) -> None:
        """Track who spoke last in the public chat, to learn who was answered.

        The bridge never reads the text to decide this.  It only remembers the
        id of the last public sender; when the bound phone posts afterwards,
        that sender counts as answered and is added to ``bitchat_replied``.
        An owner replying to a stranger in #mesh is exactly this pattern, and
        it is the only signal the wire offers, because a public message has no
        addressee.
        """
        if not self.bound_peer:
            return
        self._public_counter += 1
        from_bound = peer == self.bound_peer or (
            bool(source_addr) and self.peer_ids.get(source_addr) == self.bound_peer)
        if from_bound:
            # The bound phone spoke: whoever it was answering is now a source.
            if self._last_public_sender and \
                    self._last_public_sender != self.bound_peer:
                if self._last_public_sender not in self.bitchat_replied:
                    self.bitchat_replied.add(self._last_public_sender)
                    log.info("Peer %s marked as replied (replies mode now %d)",
                         self._last_public_sender[-4:],
                         len(self.bitchat_replied))
            self._last_public_sender = None
            return
        self._last_public_sender = peer
        self._last_public_seq = self._public_counter

    def _packet_allowed(self, sender: bytes, raw: Optional[bytes],
                        source_addr: Optional[str] = None) -> bool:
        """True for a sender that may reach LoRa, with a verified signature.

        The rule depends on ``forward_mode`` (see __init__):

        * ``bound`` — exactly the bound phone, signature verified;
        * ``custom`` — the bound phone or one of ``bitchat_sources``, each
          proven by its own self-signed announce;
        * ``replies`` — the bound phone and the phones it has answered in the
          public chat (``bitchat_replied``).  A stranger's message starts
          reaching LoRa only after the owner posts after it in #mesh; nothing
          is forwarded from people the owner never answered;
        * ``all`` — the bound phone, any chosen phone, and any sender whose key
          is not known yet.  Once a peer's key is known (from its verified
          announce) this mode *requires* a valid signature from it: a frame
          that claims that peer id but carries no signature, or a bad one, is
          refused.  Only a peer never heard of before is accepted by id alone,
          because that is all the client delivered. Reassembled frames
          retain the inner packet signature and are checked in the same way.

        The bound phone is still the only phone that may *receive* traffic;
        these modes only decide what may be *forwarded to LoRa*.
        """
        peer = sender.hex()
        is_bound = bool(self.bound_peer) and peer == self.bound_peer

        if self.forward_mode == "all":
            key = self.peer_keys.get(peer)
            if key is not None:
                # We know this peer's key, so we can check it: a missing or a
                # bad signature is a refusal, not a pass.  Without this, anyone
                # who copied the peer id of a known phone could slip an
                # unsigned frame in under its name.
                if raw is None:
                    return False
                return verify_packet_signature(bytes(raw), key)
            # Key unknown: the id is all the client gave us.  Accepted by the
            # owner's explicit choice for this mode; a later announce with a
            # real key makes the check above active for this peer.
            return True

        allowed = (peer in self.bitchat_sources if self.forward_mode == "custom" else is_bound)
        if not allowed and self.forward_mode == "replies":
            allowed = peer in self.bitchat_replied
        if not allowed:
            return False

        if self.forward_mode == "custom" and peer in self.bitchat_sources:
            # A chosen phone is trusted by the key it proved with its own
            # announce; the packet is still checked when its frame carries a
            # signature, including after fragment reassembly.
            key = self.peer_keys.get(peer)
            return bool(key is not None and raw is not None
                        and verify_packet_signature(bytes(raw), key))

        if self.forward_mode == "replies" and peer in self.bitchat_replied:
            # Same trust as a listed phone: the id was learned from verified
            # traffic; the frame is checked whenever it carries a signature.
            key = self.peer_keys.get(peer)
            return bool(key is not None and raw is not None
                        and verify_packet_signature(bytes(raw), key))

        key = self.peer_keys.get(peer)
        if not key:
            return False
        if raw is None:
            return False
        return verify_packet_signature(bytes(raw), key)

    def _pick_only_peer(self) -> None:
        """After the first bound phone, refuse every other Bitchat device."""
        if self.bound_peer:
            self.target_peer = self.bound_peer

    def _reply_to_bitchat(self, text: str) -> None:
        """Send a protocol reply through the existing Bitchat transport."""
        log.info("(Bridge -> Bitchat) %d chars", len(text))
        try:
            asyncio.get_running_loop().create_task(self.broadcast(text))
        except RuntimeError:  # called from a non-async thread
            asyncio.run_coroutine_threadsafe(self.broadcast(text), self.loop)

    # Bridge commands; only the bound phone may use them.
    COMMANDS = CHAT_COMMANDS

    def _answer_command(self, low: str) -> None:
        """Answer command for Bitchat and Meshtastic routing."""
        if low in CHANNEL_COMMANDS:
            self._reply_to_bitchat(self.meshtastic.describe_channels() if self.meshtastic
                                  else tr('[Bridge] the Meshtastic radio is unavailable.'))
        else:
            self._reply_to_bitchat(tr('[Bridge] Console: s — direction and mode; n — send new messages once; b — source phones. /ch lists channels.'))

    def _is_echo(self, text: str) -> bool:
        """Ignore messages that the bridge itself injected into Bitchat."""
        if text.startswith(("[Mesh:", "[Mesh DM:", "[Bridge]")):
            return True
        now = time.time()
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        for body, ts in list(self._recent_outgoing):
            if body == digest and now - ts < 180:
                return True
        return False

    def _display_name(self, sender: bytes, source_addr: Optional[str] = None) -> str:
        """A sender name safe for a prefix on the LoRa side.

        Preference: the announce nickname, then an alias learned from that
        peer's announce, then the BLE name of the link, then the peer id.
        Control characters are dropped and the name is limited to 32
        characters, so a hostile peer cannot forge protocol lines or fill the
        LoRa packet with its own name.
        """
        peer = sender.hex()
        candidates = [self.peer_nicknames.get(peer),
                      self.peer_aliases.get(f"peer:{peer}")]
        if source_addr:
            candidates.append(self.peer_hostnames.get(source_addr, ""))
        for raw_name in candidates:
            name = self._clean_name(raw_name)
            if name:
                return name
        return f"@{peer[:4]}"

    @staticmethod
    def _clean_name(raw_name) -> str:
        """One printable line, at most 32 characters ("" when unusable)."""
        if not raw_name:
            return ""
        name = safe_text.plain(raw_name, limit=32)
        name = "".join(ch for ch in name if ch not in "[]")
        return " ".join(name.split())[:32]

    def _on_bitchat_text(self, text: str, name: str,
                         peer: Optional[str] = None) -> None:
        """Buffer a Bitchat message; never forward it to LoRa automatically.

        ``peer`` is the peer id of the author (hex).  It is stored with the
        entry so that a later "Bitchat → LoRa" sync can tell whose message it
        is, and so the console can show a foreign author only when the chosen
        forwarding mode actually allows it to leave the bridge.
        """
        if self.bridge_blocked(peer):
            return
        stripped = text.strip()
        if not stripped or self._is_echo(stripped):
            return
        peer_key = (peer or "").lower()
        is_bound = bool(self.bound_peer) and peer_key == self.bound_peer
        clean = self._clean_name(name) or (
            f"@{peer_key[:4]}" if peer_key else "Bitchat")
        low = stripped.lower()
        if low in self.COMMANDS and not self.client_mode:
            if is_bound:
                self._answer_command(low)
            return
        self._buffer_text(stripped, clean, peer_key, is_bound and not self.client_mode)

    def _buffer_text(self, stripped: str, clean: str, peer_key: str,
                     is_bound: bool) -> None:
        """Queue the message (with the author's name) for a later LoRa sync."""
        if self.bridge_blocked(peer_key):
            return
        foreign = not is_bound

        channel, destination = (0, None)
        if self.meshtastic:
            channel, destination = self.meshtastic.current_target()

        match = RE_DM_TARGET.match(stripped) if is_bound else None
        if match:
            token, body = match.group(1), match.group(2).strip()
            destination = f"@{token}"
            body_text = body
        else:
            match = RE_CHANNEL_TARGET.match(stripped) if is_bound else None
            if match:
                channel = int(match.group(1))
                destination = None
                body_text = match.group(2).strip()
            else:
                body_text = stripped
        # Ready-to-send line: the author's name goes with the text, so the
        # LoRa chat can see who wrote it in Bitchat.  An explicit "/dm"
        # target stays a destination; the name still goes into the body.
        from meshtastic.protobuf import mesh_pb2
        payload_limit = mesh_pb2.Constants.DATA_PAYLOAD_LEN
        presentation = getattr(self.meshtastic, 'presentation', None)
        if presentation is not None:
            from message_attribution import forwarded_message
            body_text = forwarded_message(body_text, 'Bitchat', clean, presentation, limit=payload_limit)
        else:
            from message_attribution import radio_text
            body_text = radio_text(body_text)
            if body_text.strip():
                body_text = f"{clean}: {body_text}"
            else:
                body_text = ''
        if not body_text:
            return

        # Meshtastic limits the UTF-8 payload, including the author prefix.
        encoded = body_text.encode("utf-8")
        if len(encoded) > payload_limit and not getattr(self.meshtastic, 'private_required', False):
            body_text = encoded[:payload_limit - 3].decode("utf-8", "ignore") + "…"
            log.warning("LoRa text shortened to %d UTF-8 bytes", payload_limit)

        # No text is kept outside the sealed body: not even a short preview
        # for the console or the buffer list.
        entry = {
            "ts": time.time(),
            "name": clean,
            "peer": peer_key,
            "source": getattr(self, 'relay_source', 'ble'),
            "foreign": foreign,
            "sealed": seal_text(body_text),
            "preview": "",
            "channel": max(0, min(7, int(channel))),
            "destination": destination,
            "sent_lora": False,
        }
        if self.meshtastic and getattr(self.meshtastic, 'private_required', False):
            entry['route_owner'] = self.meshtastic._route_token
        self.history_bitchat.append(entry)
        collapse_duplicate_entries(self.history_bitchat)
        log.info("(BLE -> LoRa buffer) %s: %d chars", clean, len(body_text))
        self._gui_last_rx = time.time()
        self._gui_latest = {"direction": "rx", "author": clean,
                            "kind": tr('message'), "chars": len(body_text),
                            "at": self._gui_last_rx}
        if self.full_sync and self.meshtastic and self.may_forward(peer_key):
            # Full two-way mode: forward at once, still via the rate-limited
            # LoRa queue so the air is not flooded.
            submitted = self.meshtastic.send_history_entry(entry)
            line = ('[Bitchat] {sender}: message ({chars} chars) queued for LoRa' if submitted
                    else '[Bitchat] {sender}: new message ({chars} chars), buffered: {size}')
            say(tr(line, sender=clean, chars=len(body_text), size=len(self.history_bitchat)))
            return
        if foreign and not self.may_forward(peer_key):
            say(tr('[Bitchat] {sender}: message ({chars} chars) (other peer, '
                   'buffered ({size}), will not go to LoRa in the current '
                   'mode)',
                    sender=clean,
                    chars=len(body_text),
                    size=len(self.history_bitchat),
                ))
            return
        say(tr('[Bitchat] {sender}: new message ({chars} chars), buffered: {size}',
                sender=clean,
                chars=len(body_text),
                size=len(self.history_bitchat),
            ))

    def bridge_blocked(self, peer: Optional[str]) -> bool:
        """Check forwarding exclusions without blocking administrator conversations."""
        policy = getattr(self, 'relay_blocklist', None)
        return bool(policy and policy.blocked(peer, self.peer_keys.get(peer),
            (address for address, identity in self.peer_ids.copy().items() if identity == peer)))

    def may_forward(self, peer: Optional[str]) -> bool:
        """True when a message from this peer may leave for LoRa.

        Same rule as _packet_allowed, without the signature (the signature
        was checked when the packet arrived).  Used before queueing a synced
        entry, so a buffer item can never bypass the chosen mode.
        """
        peer = (peer or "").lower()
        if not peer or self.bridge_blocked(peer):
            return False
        if self.forward_mode == "custom":
            return peer in self.bitchat_sources
        if self.bound_peer and peer == self.bound_peer:
            return True
        if self.forward_mode == "all":
            return True
        if self.forward_mode == "custom":
            return peer in self.bitchat_sources
        if self.forward_mode == "replies":
            return peer in self.bitchat_replied
        return False

    def set_forward_mode(self, mode: str) -> None:
        """Switch the Bitchat → LoRa forwarding mode (console action)."""
        if mode not in ("bound", "custom", "all", "replies"):
            mode = "bound"
        self.forward_mode = mode
        if mode != "custom":
            self.bitchat_sources.clear()
        if mode != "replies":
            self.bitchat_replied.clear()
        log.info("Bitchat -> LoRa: mode %s", mode)

    @staticmethod
    def _parse_announce_nickname(payload: bytes) -> Optional[str]:
        """Extract the nickname tag (0x01) from an announce payload."""
        try:
            offset = 0
            while offset + 2 <= len(payload):
                tag = payload[offset]
                length = payload[offset + 1]
                offset += 2
                if offset + length > len(payload):
                    return None
                value = payload[offset:offset + length]
                offset += length
                if tag == 0x01:
                    return value.decode("utf-8", errors="ignore")
        except Exception:  # noqa: BLE001
            return None
        return None

    def _handle_announce(self, sender: bytes, payload: bytes, short_id: str,
                         raw: Optional[bytes] = None, client=None,
                         source_addr: Optional[str] = None) -> None:
        """Handle announce for Bitchat and Meshtastic routing."""
        if raw and raw[11] & FLAG_IS_COMPRESSED:
            payload = decode_payload(payload, raw[0], max_output=MAX_ANNOUNCE_PAYLOAD)
            if payload is None:
                return
        fields = parse_announce_fields(payload)
        nickname = safe_text.plain(
            (fields.get(0x01) or b"").decode("utf-8", "ignore"), limit=40) \
            or None
        signing_pub = fields.get(0x03)
        noise_pub = fields.get(0x02)
        if not signing_pub or len(signing_pub) != 32 or not noise_pub or len(noise_pub) != 32 or raw is None:
            return
        # An announce is self-signed: the signature is checked against the key
        # it carries, and the peer id must be derived from the noise key. A
        # copied peer id without the matching private key fails here.
        if not verify_packet_signature(bytes(raw), signing_pub):
            log.debug("Announce %s rejected: wrong signature", short_id)
            return
        if noise_pub:
            derived = hashlib.sha256(noise_pub).digest()[:SENDER_ID_SIZE]
            if derived != sender:
                log.debug("Announce %s: the id does not derive from the key", short_id)
                return
        key = sender.hex()
        known_key = self.peer_keys.get(key)
        if (known_key is None and key not in (self.bound_peer, self.target_peer)
                and len(self.peer_keys) >= self.MAX_SESSION_PEERS):
            return  # Keep the existing signing-key pins for this session.
        if known_key is not None and known_key != signing_pub:
            log.warning("Signing key changed for a known peer; confirmation is required")
            return
        expected = self.advertised_peers.get(source_addr)
        direct = bool(source_addr and (not self.client_mode or not expected or expected == key))
        if direct and (self.client_mode or self.bound_peer is None or key == self.bound_peer):
            self.peer_ids.setdefault(source_addr, key)
            direct = self.peer_ids[source_addr] == key
        self.peer_keys[key] = signing_pub
        self.peer_noise_keys[key] = noise_pub
        self.peer_fingerprints[key] = peer_fingerprint(signing_pub)
        # The phone search names a phone it has just heard, so the next
        # search does not have to open a connection to it again.
        _remember_announce(key, nickname)
        # The bound phone keeps its own names table; every other peer gets an
        # alias, so a stranger can never rename (or spoof) the bound phone.
        bound = self.bound_peer is not None and key == self.bound_peer
        table = self.peer_nicknames if bound else self.peer_aliases
        table_key = key if bound else f"peer:{key}"
        if nickname and table.get(table_key) != nickname:
            # The table keeps what was announced (the bridge compares names
            # there); only what is displayed and written is cleaned.
            table[table_key] = nickname
            line = safe_text.plain(nickname, limit=40)
            if line:
                log.info("Verified peer profile updated: %s", short_id)
        if self.peer_callback:
            self.peer_callback(dict(peer=key, nickname=nickname or '@' + key[:8], nickname_known=bool(nickname),
                                    signing_pub=signing_pub, noise_pub=noise_pub,
                                    fingerprint=peer_fingerprint(signing_pub),
                                    target=source_addr if direct else None,
                                    verified=True, signature_ok=True,
                                    **self.endpoint_info.get(source_addr, {})))


    def _handle_fragment(self, sender: bytes, payload: bytes, flags: int,
                         source_addr: Optional[str] = None, *, version=1) -> None:
        """Collect one fragment; hand the reassembled frame to _handle_packet.

        A fragment itself has no signature — only the 8-byte sender id in its
        header — so the reassembled frame is re-checked by _handle_packet
        exactly like a direct packet.  The table is keyed by link address and
        fragment id, so fragments from different phones can never be glued
        together (which would otherwise let anyone splice words into another
        sender's message).
        """
        if flags & FLAG_IS_COMPRESSED:
            payload = decode_payload(payload, version)
            if payload is None:
                return
        data = _assemble_fragment(self._fragments, sender, payload, source_addr)
        if data is not None:
            parsed = self._parse_packet(data)
            if parsed:
                self._handle_packet(*parsed, raw=data, source_addr=source_addr)


    @staticmethod
    def _parse_packet(data: bytes) -> Optional[Tuple[bytes, int, int, int, bytes]]:
        """Parse packet for Bitchat and Meshtastic routing."""
        layout = _packet_layout(data)
        if layout is None:
            return None
        header_size, offset, payload_end = layout
        sender = data[header_size:header_size + SENDER_ID_SIZE]
        timestamp = int.from_bytes(data[3:11], "big")
        return sender, data[1], timestamp, data[11], data[offset:payload_end]


    def _notification(self, client: BleakClient, char, data: bytearray) -> None:
        """Pass received GATT bytes into bounded Bitchat frame reassembly."""
        address = client.address
        stream = self._notification_streams.get(address)
        if stream is None:
            stream = self._notification_streams[address] = _new_notification_stream()
        for frame in stream.feed(bytes(data)):
            self._receive_frame(client, char, frame)

    def _receive_frame(self, client: BleakClient, char, data: bytes) -> None:
        """Receive frame for Bitchat and Meshtastic routing."""
        try:
            parsed = self._parse_packet(bytes(data))
            if not parsed or not packet_is_fresh(parsed[2]):
                return
            sender, packet_type, timestamp, flags, payload = parsed
            # Any packet proves the link is alive (watchdog input).
            addr = getattr(client, "address", "")
            self._last_seen[addr] = time.monotonic()
            # Remember which Bitchat identity sits behind this address: the
            # address rotates, the identity does not.
            if packet_type == TYPE_FRAGMENT:
                self._handle_fragment(sender, payload, flags, source_addr=addr, version=data[0])
            else:
                self._handle_packet(sender, packet_type, timestamp, flags,
                                    payload, raw=bytes(data), client=client,
                                    source_addr=addr)
        except Exception as exc:  # noqa: BLE001
            log.error("BLE packet error (%s): %s", client.address, exc)

    # -- delivery / queues -----------------------------------------------
    async def _mtu(self, client: BleakClient) -> int:
        """Read the effective link MTU with a conservative fallback."""
        try:
            return int(client.mtu_size or 23)
        except Exception:  # noqa: BLE001
            return 23

    async def _write(self, client: BleakClient, packet: bytes, *, guard=None) -> None:
        """Write the current state for Bitchat and Meshtastic routing."""
        mtu = await self._mtu(client)
        max_chunk = mtu - 3 - (HEADER_SIZE_V1 + SENDER_ID_SIZE +
                               RECIPIENT_ID_SIZE + 13 + SIGNATURE_SIZE)
        if len(packet) <= mtu - 3 or max_chunk < 16:
            await self._write_raw(client, packet, guard=guard)
            return

        parsed = self._parse_packet(packet)
        if not parsed:
            await self._write_raw(client, packet, guard=guard)
            return
        _sender, packet_type, _ts, _flags, payload = parsed
        frag_id = os.urandom(8)
        chunks = [packet[i:i + max_chunk] for i in range(0, len(packet), max_chunk)]
        for index, chunk in enumerate(chunks):
            frag = (frag_id + struct.pack(">H", index) +
                    struct.pack(">H", len(chunks)) + bytes([packet_type]) + chunk)
            await self._write_raw(
                client, self.build_packet(TYPE_FRAGMENT, frag, recipient=BROADCAST_ID), guard=guard
            )

    async def _open_phone_service(self, client) -> Optional[str]:
        """Try each service instance; retain only the authenticated one."""
        chars = sorted(_bitchat_characteristics(client),
                       key=lambda char: -getattr(char, 'handle', 0))
        if not chars:
            raise BleakError(tr('the phone has no Bitchat characteristic'))
        for char in chars:
            self._notification_streams.pop(client.address, None)
            self.peer_ids.pop(client.address, None)
            self._chars[client.address] = char
            subscribed = False
            accepted = False
            try:
                def notification(characteristic, data, expected=char):
                    if (self._active_clients.get(client.address) is client
                            and self._chars.get(client.address) is expected):
                        self._notification(client, characteristic, data)

                await asyncio.wait_for(client.start_notify(char, notification), timeout=GATT_TIMEOUT)
                subscribed = True
                peer = await self._wait_for_peer(client, seconds=12.0, announce_first=True)
                if peer:
                    accepted = True
                    return peer
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.debug("Bitchat service handle %s failed: %s: %s",
                          getattr(char, 'handle', '?'), type(exc).__name__, exc)
            finally:
                if subscribed and not accepted:
                    with contextlib.suppress(Exception):
                        await asyncio.wait_for(client.stop_notify(char), timeout=GATT_TIMEOUT)
            if not client.is_connected:
                break
        return None

    async def _wait_for_peer(self, client: BleakClient,
                             seconds: float = 4.0,
                             announce_first: bool = True) -> Optional[str]:
        """Wait until this phone sends its announce; return its peer id.

        The announce is the only proof of identity, so it is also what keeps
        the bridge from latching onto a stranger's phone after the real one
        rotated its Bluetooth address.  Bitchat usually answers straight away;
        if it stays silent, our own announce is written once as a prompt.
        """
        if announce_first:
            await self._write_raw(client, self.build_announce())
        deadline = time.monotonic() + seconds
        prompted = announce_first
        while time.monotonic() < deadline:
            peer = self.peer_ids.get(getattr(client, "address", ""))
            if peer and (self.client_mode or self.bound_peer is None or peer == self.bound_peer):
                return peer
            if not client.is_connected:
                return None
            if not prompted and time.monotonic() > deadline - seconds / 2:
                prompted = True
                with contextlib.suppress(Exception):
                    await self._write_raw(client, self.build_announce())
            await asyncio.sleep(0.1)
        return None

    async def _wait_for_announce(self, client: BleakClient,
                                 seconds: float = 4.0) -> bool:
        """Wait until this link produces a verified announce. True on success."""
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            peer = self.peer_ids.get(getattr(client, "address", ""))
            if peer and self.peer_keys.get(peer):
                return True
            if not client.is_connected:
                return False
            await asyncio.sleep(0.1)
        return False

    async def _write_raw(self, client: BleakClient, packet: bytes, *, guard=None) -> None:
        """Serialize GATT operations shared by chat, relay and keepalive tasks."""
        address = client.address
        owned = self._write_locks.get(address)
        if owned is None or owned[0] is not client:
            owned = self._write_locks[address] = (client, asyncio.Lock())
        async with owned[1]:
            if guard is not None and not guard():
                raise PermissionError('Bitchat route revoked')
            if guard is None:
                await self._write_raw_unlocked(client, packet)
            else:
                await self._write_raw_unlocked(client, packet, guard=guard)

    async def _write_raw_unlocked(self, client: BleakClient, packet: bytes, *, guard=None) -> None:
        """Write one packet to the phone.

        The characteristic object is stored per client, because Bitchat
        publishes its service twice and resolving by UUID raises
        "Multiple Characteristics with this UUID".
        """
        char = self._chars.get(getattr(client, "address", ""))
        if char is None:
            char = _best_characteristic(client)
            if char is None:
                raise BleakError(tr('the phone has no Bitchat characteristic'))
            self._chars[getattr(client, "address", "")] = char
        try:
            await asyncio.wait_for(client.write_gatt_char(char, packet, response=True), timeout=GATT_TIMEOUT)
        except (asyncio.TimeoutError, asyncio.CancelledError):
            raise
        except Exception:
            if guard is not None and not guard():
                raise PermissionError('Bitchat route revoked')
            await asyncio.wait_for(client.write_gatt_char(char, packet, response=False), timeout=GATT_TIMEOUT)
        self._last_successful_write[client.address] = time.monotonic()

    @staticmethod
    async def _close_client(client):
        """Close client for Bitchat and Meshtastic routing."""
        if client is None:
            return
        with contextlib.suppress(Exception):
            await asyncio.wait_for(client.disconnect(), timeout=DISCONNECT_TIMEOUT)

    def _start_connection(self, device):
        """Start connection for Bitchat and Meshtastic routing."""
        if self._stopping:
            return
        task = asyncio.create_task(self.connect(device))
        self._connection_tasks.add(task)
        task.add_done_callback(self._connection_tasks.discard)


    def _disconnected(self, client: BleakClient) -> None:
        """Note a phone that went away.

        The phone may reconnect with a new (rotated) address, so the old
        address is never remembered as dead and is not blacklisted.  The
        scanner decides whether the phone is reachable again.
        """
        addr = getattr(client, "address", "?")
        current = self._active_clients.get(addr) or self.connected.get(addr)
        if current is not client:
            return
        self._active_clients.pop(addr, None)
        owned = self._write_locks.get(addr)
        if owned and owned[0] is client:
            self._write_locks.pop(addr, None)
        self._last_successful_write.pop(addr, None)
        log.info("Bitchat peer disconnected: %s", addr)
        say(tr('[Bitchat] phone disconnected'))
        self._chars.pop(addr, None)
        self.peer_ids.pop(addr, None)
        self._notification_streams.pop(addr, None)
        self.connected.pop(addr, None)
        self._last_seen.pop(addr, None)
        self._opened_at.pop(addr, None)
        self._last_keepalive.pop(addr, None)
        self.last_nudge.pop(addr, None)
        self.connecting.discard(addr)
        truncate_logs()

    async def connect(self, device) -> None:
        """Connect to one Bitchat phone and start bridging."""
        addr = device.address
        # Exactly one phone for the whole session. Once a peer is bound, any
        # other Bitchat device is ignored before a connection is even opened.
        if not self.client_mode and self.bound_peer and len(self.connected) >= 1 and \
                self.bound_peer not in {
                    pid for a, pid in self.peer_ids.items()
                    if a in self.connected}:
            log.debug("Already linked to peer %s — not connecting %s",
                      self.bound_peer[:4], addr)
            return
        if self.target_address and addr.lower() not in self.target_addresses \
                and not self.target_peer:
            return
        if addr in self.connected or addr in self.connecting:
            return
        self.connecting.add(addr)
        # Preserve a freshly scanned BLEDevice, avoiding Bleak's implicit
        # address scan and stale Windows device resolution.
        endpoint = device if getattr(device, "details", None) is not None else addr
        client = None
        stage = 'GATT'
        try:
            client = BleakClient(endpoint, timeout=15.0, services=list(BITCHAT_SERVICES), disconnected_callback=self._disconnected,
                                 **_windows_endpoint_options(device))
            self._active_clients[addr] = client
            await asyncio.wait_for(client.connect(), timeout=20)
            stage = 'Bitchat'
            peer = await self._open_phone_service(client)
            waited = bool(peer and self.peer_keys.get(peer))
            if waited:
                # The phone answered our own announce: refresh the idle timer.
                self._last_keepalive[addr] = time.monotonic()
            if not peer:
                raise BleakError(tr('the phone did not send an announce'))
            if not self.peer_keys.get(peer):
                raise BleakError(tr('the announce did not confirm the'
                                    ' signature'))
            if not self.client_mode and self.bound_peer and peer != self.bound_peer:
                raise BleakError(tr('another phone (@{peer}) is not allowed',
                                     peer=peer[:4],
                                 ))
            if not self.bound_peer and not self.client_mode:
                self.bound_peer = peer
                self.target_peer = peer
            if ((not self.client_mode and self.connected) or len(self.connected) >= 8
                    or any(self.peer_ids.get(address) == peer for address in self.connected)):
                raise BleakError(tr('a phone is already connected to the'
                                    ' bridge'))
            self.connected[addr] = client
            # A fresh link counts as alive right away, otherwise the watchdog
            # would treat a quiet phone as dead and rebuild a healthy link.
            self._last_seen[addr] = time.monotonic()
            self._opened_at[addr] = time.monotonic()
            # Bitchat answers an announce, and the answer refreshes its idle
            # timer.  A short announce goes out right away: the link must be
            # proven live before the keepalive interval starts.
            # _open_phone_service already sent our announce and authenticated
            # its reply. A second blocking GATT write delays a usable link.
            self._last_keepalive[addr] = time.monotonic()
            log.info("Bitchat peer connected: %s", getattr(device, "name", None) or addr)
            say(tr('[Bitchat] phone connected'))
            await self.flush_undelivered(client)
        except asyncio.CancelledError:
            await self._drop_link(addr, force=True, expected=client)
            await self._close_client(client)
            raise
        except Exception as exc:
            if self.connection_error_callback:
                reason = f'{stage}: {type(exc).__name__}' + (f': {exc}' if str(exc) else '')
                self.connection_error_callback(reason)
            log.warning("BLE connection to %s failed: %s: %s", addr, type(exc).__name__, exc)
            say(tr('Phone connection failed: {reason}',
                   reason=safe_text.plain(f'{type(exc).__name__}: {exc}', limit=180)))
            await self._drop_link(addr, force=True, expected=client)
            await self._close_client(client)
        finally:
            self.connecting.discard(addr)

    @staticmethod
    def _is_bitchat(device, adv) -> bool:
        """True when this advertisement belongs to a Bitchat phone.

        Bitchat hides its name, so the service UUID (or its service data,
        which carries the 8-byte peer id) is the marker.
        """
        uuids = {str(u).lower() for u in (adv.service_uuids or [])}
        if any(uuid in uuids for uuid in BITCHAT_SERVICES):
            return True
        data = {str(k).lower(): v
                for k, v in (adv.service_data or {}).items()}
        if any(uuid in data for uuid in BITCHAT_SERVICES):
            return True
        # A cached Windows device name is not a current Bitchat advertisement.
        return False

    @staticmethod
    def _advertised_peer(adv) -> Optional[str]:
        """Peer id that a Bitchat phone puts into its advertisement.

        The service data carries the same 8-byte id that the announce uses.
        It is not proof of identity (anyone can copy it), only a way to pick
        the right address out of a scan instead of probing every device.
        """
        data = {str(k).lower(): v
                for k, v in (adv.service_data or {}).items()}
        blob = next((data[uuid] for uuid in BITCHAT_SERVICES if data.get(uuid)), None)
        if blob and len(blob) >= SENDER_ID_SIZE:
            return blob[:SENDER_ID_SIZE].hex()
        return None

    async def _resolve_bound_address(self):
        """Check, which currently advertised address answers as the bound peer.

        The identity is proven by opening a short link and waiting for a
        signed announce, exactly like the start-up scan does.  Returns the
        scanned device object of the bound phone, or ``None`` when it is out
        of reach.
        """
        devices = await BleakScanner.discover(timeout=self.scan_seconds,
                                              return_adv=True)
        candidates = {}
        hinted = {}
        for device, adv in devices.values():
            if not self._is_bitchat(device, adv):
                continue
            candidates[device.address] = device
            self.advertised_peers[device.address] = self._advertised_peer(adv)
            if self.advertised_peers[device.address] == self.bound_peer:
                hinted[device.address] = device
        # A phone that advertises the bound peer id is almost certainly the
        # bound phone; if the announce later disagrees, the link is refused.
        pool = hinted or candidates
        if not pool:
            return None
        checked = await asyncio.to_thread(
            _identify_peers, [{"target": a} for a in pool])
        for phone in checked:
            candidate_key = phone.get("signing_pub")
            pinned_key = self.peer_keys.get(self.bound_peer)
            if phone.get("peer") == self.bound_peer and phone.get("signature_ok") is True \
                    and candidate_key is not None and len(candidate_key) == 32 \
                    and (pinned_key is None or candidate_key == pinned_key):
                self.peer_keys[phone["peer"]] = candidate_key
                self.peer_fingerprints[phone["peer"]] = phone.get(
                    "fingerprint")
                self.peer_ids[phone["target"]] = phone["peer"]
                self._live_from_scan.add(phone["target"])
                # The probe has just received a signed announce, so the
                # handshake does not need to ask for it again.
                self._last_seen[phone["target"]] = time.monotonic()
                return candidates[phone["target"]]
        return None

    async def scanner(self) -> None:
        """Resolve fresh advertisements and verify identity on the actual link.

        Do not probe, disconnect and reconnect: that creates two independent
        GATT sessions and races address rotation. Only one attempt owns the
        adapter at a time, including its bounded cleanup.
        """
        if self.client_mode:
            from phone_discovery import PhoneDiscovery
            await PhoneDiscovery(self, BleakScanner).run()
            return
        while not self._stopping:
            try:
                if self.connecting or (not self.client_mode and self.connected):
                    await asyncio.sleep(2.0)
                    continue
                devices = await BleakScanner.discover(
                    timeout=self.scan_seconds, return_adv=True)
                candidates = [(device, adv) for device, adv in devices.values()
                              if self._is_bitchat(device, adv)]
                if self.client_mode:
                    observed = []
                    for device, adv in candidates:
                        metadata = {'address': device.address, 'rssi': getattr(adv, 'rssi', None)}
                        self.endpoint_info[device.address] = metadata
                        observed.append(dict(metadata, target=device.address,
                            peer=self._advertised_peer(adv), last_seen=time.monotonic(), verified=False))
                    if self.neighbor_callback:
                        self.neighbor_callback(observed)
                    if len(self.connected) >= 8:
                        continue
                candidates.sort(key=lambda pair: (
                    self._advertised_peer(pair[1]) != self.bound_peer,
                    pair[0].address.lower() not in self.target_addresses,
                    -getattr(pair[1], 'rssi', -999)))
                attempts = 0
                for device, adv in candidates:
                    hint = self._advertised_peer(adv)
                    self.advertised_peers[device.address] = hint
                    if time.monotonic() < self._retry_after.get(hint or device.address, 0):
                        continue
                    # Service data is only a routing hint. A signed announce
                    # and the pinned key still authorize the resulting link.
                    if (not self.client_mode and self.bound_peer and hint and hint != self.bound_peer):
                        continue
                    if device.address in self.connected or (hint and hint in {
                            self.peer_ids.get(address) for address in self.connected}):
                        continue
                    if self._stopping:
                        break
                    if self.client_mode and attempts >= 2:
                        break
                    attempts += 1
                    await self.connect(device)
                    if device.address in self.connected:
                        self._retry_after.pop(hint or device.address, None)
                        if self.client_mode and len(self.connected) < 8:
                            continue
                        break
                    self._retry_after[hint or device.address] = time.monotonic() + 30
                self._bluetooth_warned = False
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                if not self._bluetooth_warned:
                    log.warning("Bluetooth search failed: %s: %s", type(exc).__name__, exc)
                    self._bluetooth_warned = True
            await asyncio.sleep(3.0)

    async def _try_address(self, address: str) -> bool:
        """Wait for the complete attempt, including identity and cleanup."""
        if address in self.connected:
            return True
        if address in self.connecting:
            return False
        await self.connect(type("Known", (), {"address": address, "name": None})())
        return address in self.connected

    def _mark_lora_delivered(self, entry, body):
        """Mark lora delivered for Bitchat and Meshtastic routing."""
        fresh = not entry.get('delivered')
        entry['delivered'] = True
        if fresh and self.relay_chat_callback:
            self.relay_chat_callback(body)

    async def deliver_history(self, entry: dict) -> None:
        """Deliver one LoRa history item to the phone if it is connected."""
        if entry.get('route_owner') is not None and (
                self.meshtastic is None or entry['route_owner'] != self.meshtastic._route_token):
            return
        if self._stopping or entry.get('delivered') or not self.sync_policy.automatic_to_bitchat:
            return
        if self.private_delivery_callback:
            await self.private_delivery_callback(entry)
            return
        from message_attribution import radio_text
        async with self._delivery_lock:
            body = radio_text(open_text(entry.get("sealed")))
            if not body:
                return
            if self.connected:
                packet = self.build_packet(TYPE_MESSAGE, pad_body(body),
                                           recipient=BROADCAST_ID)
                if await self._broadcast_packet(packet):
                    self._mark_lora_delivered(entry, body)
                    self._recent_outgoing.append(
                        (hashlib.sha256(body.encode("utf-8")).digest(),
                         time.time()))
                    return
            log.info("No Bitchat peer — the message stays in the history")

    async def _broadcast_packet(self, packet: bytes, *, guard=None) -> bool:
        """Send a Bitchat packet over eligible connected local links."""
        ok = False
        for addr, client in list(self.connected.items()):
            if guard is not None and not guard():
                break
            try:
                if guard is None:
                    await self._write(client, packet)
                else:
                    await self._write(client, packet, guard=guard)
                ok = True
            except Exception as exc:  # noqa: BLE001
                log.warning("Sending %s failed: %s", addr, exc)
        return ok

    async def flush_undelivered(self, client: Optional[BleakClient] = None) -> int:
        """Automatic catch-up; manual/one-time policies never flush implicitly."""
        if not self.sync_policy.automatic_to_bitchat or not self.meshtastic:
            return 0
        if self.private_delivery_callback:
            return await self.resend_lora(self.history_limit, only_new=True)
        from message_attribution import radio_text
        async with self._delivery_lock:
            entries = [e for e in list(self.meshtastic.history_lora)
                       if not e.get("delivered")]
            if not entries:
                return 0
            if client is None and not self.connected:
                return 0
            sent = 0
            for entry in entries:
                if self._stopping or not self.sync_policy.automatic_to_bitchat:
                    break
                body = radio_text(open_text(entry.get("sealed")))
                if not body:
                    entry["delivered"] = True
                    continue
                packet = self.build_packet(TYPE_MESSAGE, pad_body(body),
                                           recipient=BROADCAST_ID)
                try:
                    if client is not None:
                        await self._write(client, packet)
                    elif not await self._broadcast_packet(packet):
                        break
                except Exception as exc:  # noqa: BLE001
                    log.warning("Sending the history failed: %s", exc)
                    break
                self._mark_lora_delivered(entry, body)
                self._recent_outgoing.append(
                    (hashlib.sha256(body.encode("utf-8")).digest(),
                     time.time()))
                sent += 1
                await asyncio.sleep(0.05)
            if sent:
                say(tr('[Bitchat] catching up on what was missed: {count}',
                        count=sent,
                    ))
            return sent

    def configure_sync(self, policy: SyncPolicy) -> None:
        """Configure sync for Bitchat and Meshtastic routing."""
        previous = self.sync_policy
        self.sync_policy = policy
        self.full_sync = policy.automatic_to_meshtastic
        self._sync_due = time.monotonic() + policy.interval_seconds
        if previous != policy and self.meshtastic:
            if policy.mode != 'automatic':
                retained = []
                for entry in self.meshtastic.pending_texts:
                    history = entry.get('history')
                    if isinstance(history, dict):
                        history['queued_lora'] = False
                    else:
                        retained.append(entry)
                self.meshtastic.pending_texts.clear()
                self.meshtastic.pending_texts.extend(retained)
            elif policy.to_meshtastic and self.loop.is_running():
                asyncio.run_coroutine_threadsafe(
                    self.resend_bitchat(self.history_limit, only_new=True), self.loop)

    async def sync_new(self) -> tuple[int, int]:
        """Submit each still-pending entry once; serialize button/interval requests."""
        async with self._sync_batch_lock:
            if not self._relay_link_available() or not self.meshtastic or self.meshtastic.interface is None:
                return 0, 0
            policy = self.sync_policy
            lora_batch = list(self.meshtastic.history_lora)
            phone_batch = list(self.history_bitchat)
            phone = await self.resend_lora(self.history_limit, only_new=True, snapshot=lora_batch) if policy.to_bitchat else 0
            if self.sync_policy != policy:
                return phone, 0
            radio = await self.resend_bitchat(self.history_limit, only_new=True, snapshot=phone_batch) if policy.to_meshtastic else 0
            return phone, radio

    async def sync_policy_loop(self) -> None:
        """Dispatch pending bridge messages according to the applied timing policy."""
        while not self._stopping:
            await asyncio.sleep(0.5)
            if self.sync_policy.mode != 'manual' or time.monotonic() < self._sync_due:
                continue
            if not self._relay_link_available() or not self.meshtastic or self.meshtastic.interface is None:
                continue
            self._sync_due = time.monotonic() + self.sync_policy.interval_seconds
            await self.sync_new()

    def _relay_link_available(self):
        """Use the desktop's explicitly selected transport without faking BLE connections."""
        check = getattr(self, 'relay_link_available', None)
        return bool(check()) if check else bool(self.connected)

    async def resend_lora(self, count: int, only_new: bool = False, *, snapshot=None) -> int:
        """Manually replay the last N LoRa messages to the phone."""
        policy = self.sync_policy
        if not self.meshtastic or not policy.to_bitchat:
            return 0
        entries = list(self.meshtastic.history_lora) if snapshot is None else list(snapshot)
        if self.private_delivery_callback and self.meshtastic:
            queued = 0
            for entry in entries[-max(1, int(count)):]:
                if self._stopping or self.sync_policy != policy:
                    break
                if not only_new or not entry.get('delivered'):
                    queued += int(bool(await self.private_delivery_callback(entry)))
            return queued
        from message_attribution import radio_text
        async with self._delivery_lock:
            if only_new:
                entries = [e for e in entries if not e.get("delivered")]
            entries = entries[-max(1, int(count)):]
            if not entries:
                return 0
            if not self.connected:
                say(tr('[Bitchat] no phone is connected — sync is not possible'))
                return 0
            sent = 0
            for entry in entries:
                if self._stopping or self.sync_policy != policy:
                    break
                body = radio_text(open_text(entry.get("sealed")))
                if not body:
                    continue
                packet = self.build_packet(TYPE_MESSAGE, pad_body(body),
                                           recipient=BROADCAST_ID)
                if await self._broadcast_packet(packet):
                    self._mark_lora_delivered(entry, body)
                    self._recent_outgoing.append(
                        (hashlib.sha256(body.encode("utf-8")).digest(),
                         time.time()))
                    sent += 1
                await asyncio.sleep(0.05)
            return sent

    async def resend_bitchat(self, count: int, only_new: bool = False, *, snapshot=None) -> int:
        """Queue the last N Bitchat messages for rate-limited LoRa sending.

        Entries whose author is not allowed by the current forwarding mode
        are skipped (not marked as dropped), so switching the mode later can
        still send them on an explicit request.
        """
        policy = self.sync_policy
        if not self.meshtastic or not policy.to_meshtastic:
            return 0
        entries = list(self.history_bitchat) if snapshot is None else list(snapshot)
        if only_new:
            entries = [e for e in entries
                       if not e.get("sent_lora") and not e.get("queued_lora")
                       and not e.get("dropped")]
        entries = entries[-max(1, int(count)):]
        queued = 0
        for entry in entries:
            if self._stopping or self.sync_policy != policy:
                break
            if entry.get("queued_lora") and not entry.get("sent_lora"):
                continue
            if not self.may_forward(entry.get("peer")):
                continue
            if self.meshtastic.send_history_entry(entry):
                queued += 1
        return queued

    async def broadcast(self, message: str) -> None:
        """Send a bridge notice to connected phones (never stored)."""
        if not self.connected:
            log.debug("There is nobody to send the Bitchat reply to (%d chars)",
                      len(message))
            return
        packet = self.build_packet(TYPE_MESSAGE, pad_body(message),
                                   recipient=BROADCAST_ID)
        await self._broadcast_packet(packet)

    async def announce_loop(self) -> None:
        """Publish the current signed identity on the existing Bitchat links."""
        while not self._stopping:
            await asyncio.sleep(60)
            if not self.connected:
                continue
            packet = self.build_announce()
            for addr, client in list(self.connected.items()):
                try:
                    await self._write(client, packet)
                except Exception as exc:  # noqa: BLE001
                    log.debug("The repeated announce for %s failed: %s", addr, exc)

    async def maintenance_loop(self) -> None:
        """Keep the phone link alive and retry pending deliveries.

        Two jobs:

        * watchdog — Bitchat (and the Windows BLE stack) drop an idle link
          after a while; a phone that changed address shows up under a new
          address. A link that stops answering for ``LINK_TIMEOUT`` seconds is
          closed and re-established instead of silently going dead.
        * delivery — retry a partially sent history without waiting for a new
          event.
        """
        while not self._stopping:
            await asyncio.sleep(5)
            await self._watchdog()
            # A phone that never sent anything on this link gets one more
            # announce nudge; a phone that answered is kept warm by the
            # watchdog itself.
            now = time.monotonic()
            for addr, client in list(self.connected.items()):
                if self._last_seen.get(addr):
                    continue
                if now - self._opened_at.get(addr, now) < 45:
                    continue
                nudge = self.last_nudge.get(addr, 0.0)
                if now - nudge < 35:
                    continue
                self.last_nudge[addr] = now
                try:
                    await self._write(client, self.build_announce())
                except Exception as exc:  # noqa: BLE001
                    log.debug("The reminder for %s failed: %s", addr, exc)
            if self.connected and self.meshtastic:
                if any(not e.get("delivered")
                       for e in list(self.meshtastic.history_lora)):
                    await self.flush_undelivered()

    async def _watchdog(self) -> None:
        """Drop dead links and keep the live ones warm."""
        now = time.monotonic()
        for addr, client in list(self.connected.items()):
            alive = True
            try:
                alive = bool(client.is_connected)
            except Exception:  # noqa: BLE001
                alive = False

            # A link that stopped answering for too long is dead even if the
            # stack still reports it as connected.  A link that was just
            # opened has no packet yet; the grace period covers that.
            last = self._last_seen.get(addr, 0.0)
            opened = max(last, self._opened_at.get(addr, 0.0), self._last_successful_write.get(addr, 0.0))
            if alive and getattr(self, 'watchdog_enabled', True) and opened and now - opened > LINK_TIMEOUT:
                log.info("Peer %s has been silent for %.0f s — reconnecting",
                         addr, now - opened)
                alive = False

            if not alive:
                await self._drop_link(addr, force=True, expected=client)
                continue

            # Keepalive: a tiny announce refreshes Bitchat's idle timer, and
            # the phone answers it, which is what the watchdog checks.  A
            # polite spacing of ~15 s proved enough in live tests; a longer
            # gap lets iOS drop the link.
            last_ka = self._last_keepalive.get(addr, 0.0)
            if now - last_ka >= KEEPALIVE_SECONDS:
                try:
                    await self._write(client, self.build_announce())
                except Exception as exc:  # noqa: BLE001
                    log.debug("Keepalive for %s failed: %s", addr, exc)
                    await self._drop_link(addr, force=True, expected=client)
                if addr in self.connected:
                    self._last_keepalive[addr] = now

    async def _drop_link(self, addr: str, force: bool = False, expected=None) -> None:
        """Release only the connection this operation owns, retaining peer/key pins."""
        current = self._active_clients.get(addr) or self.connected.get(addr)
        if expected is not None and current is not None and current is not expected:
            return
        self._active_clients.pop(addr, None)
        self._last_successful_write.pop(addr, None)
        self._write_locks.pop(addr, None)
        client = self.connected.pop(addr, None)
        self._chars.pop(addr, None)
        self.peer_ids.pop(addr, None)
        self._notification_streams.pop(addr, None)
        self._last_seen.pop(addr, None)
        self._opened_at.pop(addr, None)
        self._last_keepalive.pop(addr, None)
        self.last_nudge.pop(addr, None)
        self.connecting.discard(addr)
        if client is not None:
            await self._close_client(client)

    # ------------------------------------------------------------ GUI hooks
    def get_stats(self) -> dict:
        """Live counters for a user interface; no message text, no addresses.

        Called from the GUI thread while the engine runs in its own thread,
        hence: every container is iterated over a copy and nothing is
        mutated here.
        """
        buffered = 0
        blocked = 0
        for entry in list(self.history_bitchat):
            if entry.get("sent_lora") or entry.get("queued_lora"):
                continue
            if self.may_forward(entry.get("peer")):
                buffered += 1
            else:
                blocked += 1
        peers = []
        for peer in _known_peers(self):
            peers.append({
                "id": peer,
                "label": _peer_label(self, peer),
                "fingerprint": self.peer_fingerprints.get(peer, ""),
                "bound": peer == self.bound_peer,
            })
        label = ""
        fingerprint = ""
        if self.bound_peer:
            label = self.peer_nicknames.get(self.bound_peer, "") or \
                "@" + self.bound_peer[:4]
            fingerprint = self.peer_fingerprints.get(self.bound_peer, "")
        return {
            "forward_mode": self.forward_mode,
            "forward_name": _forward_mode_name(self),
            "sources": sorted(self.bitchat_sources),
            "replied": sorted(self.bitchat_replied),
            "full_sync": bool(self.full_sync),
            "bound": bool(self.bound_peer),
            "bound_label": label,
            "bound_fingerprint": fingerprint,
            "connected": list(self.connected),
            "peers": peers,
            "queued_to_lora": buffered,
            "blocked": blocked,
            "_latest": getattr(self, "_gui_latest", None),
            "_sent": getattr(self.meshtastic, "_gui_sent", 0),
            "_latest_tx": getattr(self.meshtastic, "_gui_latest_tx", None),
            "_dropped": getattr(self, "_gui_dropped", 0) + getattr(self.meshtastic, "_gui_dropped", 0),
            "_last_rx": max(self._gui_last_rx, getattr(self.meshtastic, "_gui_last_rx", 0.0)),
            "_last_tx": max(self._gui_last_tx, getattr(self.meshtastic, "_gui_last_tx", 0.0)),
        }

    def set_forward_mode_gui(self, mode: str,
                             sources: Optional[set] = None) -> bool:
        """Switch the forwarding mode from a user interface.

        The UI makes the source choice explicit. Custom includes exactly the
        selected peer ids; an empty set pauses Bitchat-to-radio forwarding.
        """
        if mode not in ("bound", "custom", "all", "replies"):
            return False
        if mode == "custom":
            chosen = {p for p in (sources or set()) if p}
            self.bitchat_sources = chosen
        self.set_forward_mode(mode)
        return True

    def bind_peer(self, peer: str,
                  nickname: Optional[str] = None,
                  fingerprint: Optional[str] = None,
                  signing_pub: Optional[bytes] = None) -> None:
        """Bind the phone that the owner confirmed in the window.

        The console stores the peer id after two ``yes`` and the scanner
        accepts only that peer; the window hands the same values in here
        instead.  The BLE address is not part of the binding: iOS rotates
        it, so the identity is the peer id plus the announced key.
        """
        peer = (peer or "").strip().lower()
        if not peer:
            return
        self.bound_peer = peer
        self.target_peer = peer
        if nickname:
            self.peer_nicknames[peer] = nickname
        if signing_pub:
            self.peer_keys[peer] = signing_pub
            self.peer_fingerprints[peer] = (fingerprint
                                            or peer_fingerprint(signing_pub))
        elif fingerprint:
            self.peer_fingerprints[peer] = fingerprint

    def reset_binding_gui(self) -> None:
        """Let the bound phone go without stopping the bridge.

        The scanner keeps running, so the next phone that announces can be
        bound; the confirmations are asked again.  Must run on the loop.
        """
        self._stopping = True
        self.bound_peer = None
        self.target_peer = None
        self.private_confirmed = False
        self.bitchat_sources = set()
        self.bitchat_replied = set()
        self._last_public_sender = None
        self.set_forward_mode("bound")
        for addr in list(self.connected):
            asyncio.get_running_loop().create_task(
                self._drop_link(addr, force=True))

    async def stop(self) -> None:
        """Stop owned Bitchat and Meshtastic routing work and release its resources."""
        self._stopping = True
        for task in list(self._connection_tasks):
            task.cancel()
        if self._connection_tasks:
            await asyncio.gather(*list(self._connection_tasks), return_exceptions=True)
        await asyncio.gather(*(self._close_client(client) for client in list(self.connected.values())),
                             return_exceptions=True)
        self.connected.clear()
        self._write_locks.clear()
        # Nothing may stay readable in memory after the bridge stops.
        for entry in list(self.history_bitchat):
            entry["sealed"] = b""
            entry["preview"] = ""
        self._fragments.clear()
        self._notification_streams.clear()
        if self.meshtastic:
            for entry in list(self.meshtastic.history_lora):
                entry["sealed"] = b""
            for entry in self.meshtastic.pending_texts:
                entry["sealed"] = b""
        wipe_sensitive_memory()
        truncate_logs()


# --------------------------------------------------------------------------
# Interactive menu
# --------------------------------------------------------------------------
def scan_wifi_devices_quiet(port: int = MESHTASTIC_TCP_PORT, *, exclude_hosts=(), on_found=None) -> List[dict]:
    """Publish DNS-SD hints, enrich owner names and verify radios found by LAN fallback."""
    networks = connected_networks()
    if not networks:
        return []
    from radio_discovery import discover

    def identify(endpoints):
        """Verify discovered radio endpoints grouped by their advertised PhoneAPI port."""
        result = []
        groups = {}
        for host, endpoint_port in sorted(set(endpoints)):
            groups.setdefault(endpoint_port, []).append(host)
        # Advertised ports are untrusted; cap the total candidate budget.
        with ThreadPoolExecutor(max_workers=8) as pool:
            jobs = [(endpoint_port, pool.submit(_verify_hosts, groups[endpoint_port], endpoint_port))
                    for endpoint_port in sorted(groups, key=lambda item: (item != port, item))[:8]]
            for endpoint_port, job in jobs:
                for host, name in job.result():
                    name = safe_text.plain(name, limit=40)
                    name = '' if name == '?' else name
                    from radio_ownership import named_selection
                    row = named_selection(dict(kind='tcp', target=host, port=endpoint_port), name, None)
                    result.append(dict(row, discovery='verified'))
        return result

    async def search():
        """Search the current state for Bitchat and Meshtastic routing."""
        excluded = set(exclude_hosts)
        candidates = {}
        def announced(record):
            """Offer a service advertisement without opening another radio socket."""
            host, endpoint_port = record['host'], record['port']
            name = safe_text.plain(record.get('name') or 'Meshtastic', limit=40)
            candidates[host, endpoint_port] = dict(kind='tcp', target=host, port=endpoint_port,
                label=f'{name} — {host}:{endpoint_port} (Wi-Fi)', discovery='mdns')
            if on_found:
                on_found([dict(item) for item in candidates.values()])
        advertised = await discover(networks, excluded, on_found=announced)
        current = {(host, endpoint_port) for host, endpoint_port in advertised if host not in excluded}
        candidates = {key: value for key, value in candidates.items() if key in current}
        # Service instance labels can be generic collision names such as
        # Meshtastic-2. Read the actual owner name without opening the active
        # radio again; retain the passive hint when another client owns it.
        named = await asyncio.to_thread(identify, current)
        candidates.update({(item['target'], item['port']): item for item in named})
        if named and on_found:
            on_found([dict(item) for item in candidates.values()])
        skip = excluded | {host for host, _port in current}
        hosts = await _scan_lan(port, networks, skip=skip)
        second = asyncio.create_task(_scan_lan(port, networks, skip=set(hosts) | skip))
        endpoints = {(host, port) for host in hosts}
        try:
            devices = await asyncio.to_thread(identify, endpoints)
            missed = {(host, port) for host in await second} - endpoints
            if missed:
                devices.extend(await asyncio.to_thread(identify, missed))
            candidates.update({(item['target'], item['port']): item for item in devices})
            return list(candidates.values())
        finally:
            if not second.done():
                second.cancel()
            await asyncio.gather(second, return_exceptions=True)

    return asyncio.run(search())


def parse_transport_text(raw: str) -> Optional[dict]:
    """Turn a typed address into a transport: IP, COM port or BLE address.

    The same rules as the console's "enter the address by hand" item, kept
    in one place so both front ends accept exactly the same input.
    """
    text = (raw or "").strip()
    if not text:
        return None
    upper = text.upper()
    if upper.startswith("COM"):
        return {"kind": "serial", "target": upper,
                "label": f"{upper} (USB)"}
    if text.count(".") == 3 and text.replace(".", "").isdigit():
        return {"kind": "tcp", "target": text,
                "label": f"{text}:{MESHTASTIC_TCP_PORT} (Wi-Fi)"}
    return {"kind": "ble", "target": text, "label": f"{text} (BLE)"}


def _channel_name(ch) -> str:
    """The name the radio itself shows for a channel ("" when unnamed).

    A channel name is typed on the radio by whoever owns it, so it is
    printed as one clean line of a limited length.
    """
    try:
        name = ch.settings.name
    except Exception:  # noqa: BLE001
        name = ""
    return safe_text.plain((name or "").strip(), limit=32)


def _channel_label(mesh: "MeshtasticHandler", index: int) -> str:
    """The radio's own name for a channel ("" when it has none).

    This Meshtastic version keeps no modem preset inside the channel: only
    a name and a key.  So there is nothing else to read here, and the
    factory channel honestly has no name at all — «LongFast» in the phone
    app is the LoRa mode, not a channel name.  The number of the channel,
    which the window always shows, is what tells two such channels apart.
    """
    channels = mesh._channels()
    if not (0 <= index < len(channels)):
        return ""
    return _channel_name(channels[index])


def _channel_display_name(ch, index: int, mesh=None) -> str:
    """Format the radio-provided channel label with a bounded fallback."""
    name = _channel_name(ch)
    if not name and mesh is not None:
        name = _channel_label(mesh, index)
    return name or ("Primary" if index == 0 else tr('channel {index}',
                                                     index=index,
                                                 ))


def transport_from_config(cfg: dict) -> Optional[dict]:
    """Restore the supported radio transport from saved preferences."""
    tr = cfg.get("transport") or {}
    if tr.get("kind") and tr.get("target"):
        entry = {"kind": tr["kind"], "target": tr["target"],
                 "label": f"{tr['kind']} {tr['target']}"}
        if tr.get("port"):
            entry["port"] = int(tr["port"])
            entry["label"] = f"{tr['kind']} {tr['target']}:{entry['port']}"
        return entry
    return None


def parse_chat(value: str) -> Optional[dict]:
    """Parse --chat: 'all', '0'..'7', 'dm:node' or '!a1b2c3d4'."""
    raw = (value or "").strip()
    if not raw:
        return None
    low = raw.lower()
    if low in ("all", tr('all'), "*"):
        return {"kind": "all"}
    if low.startswith("dm:"):
        return {"kind": "dm", "node": raw.split(":", 1)[1].strip()}
    if raw.isdigit():
        return {"kind": "channel", "index": int(raw)}
    return {"kind": "dm", "node": raw}


def chat_from_config(cfg: dict) -> dict:
    """Restore the selected Meshtastic channel or explicit peer destination."""
    chat = cfg.get("chat")
    if isinstance(chat, dict) and chat.get("kind"):
        return chat
    if isinstance(chat, str):
        return parse_chat(chat) or {"kind": "all"}
    if "meshtastic_channel" in cfg:
        return {"kind": "channel", "index": int(cfg["meshtastic_channel"] or 0)}
    return {"kind": "all"}


def save_transport(path: Optional[str], transport: dict) -> None:
    """Remember the chosen radio, the way the console menu does.

    Update the radio field without discarding protected device trust or sync settings.
    """
    if not path:
        return
    try:
        cfg = load_config(path)
        cfg["transport"] = {k: v for k, v in transport.items()
                            if k in ("kind", "target", "port")}
        save_config(path, cfg)
    except Exception as exc:  # noqa: BLE001
        log.debug("Unable to save the radio: %s", exc)


def save_forward_mode(path: Optional[str], mode: str) -> None:
    """Remember only the mode, never the list of extra phones."""
    if not path:
        return
    try:
        cfg = load_config(path)
        cfg["bitchat_forward"] = mode
        save_config(path, cfg)
    except Exception as exc:  # noqa: BLE001
        log.debug("Unable to save the forwarding mode: %s", exc)


def describe_chat_target(mesh: "MeshtasticHandler", chat: dict) -> str:
    """Whether *chat* exists on the connected radio, in one honest line.

    The console asks the radio itself when the owner picks a chat; the
    window asks the same question here.  A connection is read, never made:
    an offline radio means "not checked yet", not "wrong".
    """
    kind = (chat or {}).get("kind")
    if kind == "all":
        return tr('Everything: channels and private messages — allowed.')
    if kind != "channel":
        return tr('A private chat is chosen from the list of nodes of this '
                  'radio.',
               )
    index = int((chat or {}).get("index", 0))
    try:
        if mesh.interface is None:
            return (tr('Channel {index}: the radio is not online yet, the '
                       'check will run at start.',
                        index=index,
                    ))
        if mesh.channel_exists(index):
            return tr('Channel {index} ({label}): present on the radio.',
                       index=index,
                       label=mesh.channel_label(index),
                   )
        return (tr('There is no channel {index} on this radio — choose another'
                   ' '
                   'one or "all".',
                    index=index,
                ))
    except Exception as exc:  # noqa: BLE001
        return tr('Channel {index} was not checked: {exc}',
                   index=index,
                   exc=exc,
               )


def list_chat_entries(mesh: "MeshtasticHandler") -> List[dict]:
    """The radio's chats as pickable items (channels + "all").

    Same labels as the console's "choose a chat" menu; the direct chat with
    one node is a separate item there and in the window, so it is not here.
    """
    entries: List[dict] = []
    for i, ch in enumerate(mesh._channels()):
        if not mesh._is_enabled(ch):
            continue
        entries.append({"label": _channel_display_name(ch, i, mesh),
                        "target": {"kind": "channel", "index": i}})
    entries.append({"label": tr('Everything: channels and private messages'),
                    "target": {"kind": "all"}})
    return entries


def list_nodes(mesh: "MeshtasticHandler") -> List[dict]:
    """Return remote unicast recipients, excluding the connected radio and broadcast IDs."""
    try:
        nodes = [n for n in (mesh.interface.nodes or {}).values()
                 if n.get("num") is not None]
    except Exception:  # noqa: BLE001
        nodes = []
    nodes.sort(key=lambda n: n.get("lastHeard") or 0, reverse=True)
    out = []
    local = getattr(getattr(mesh.interface, 'myInfo', None), 'my_node_num', None)
    for node in nodes:
        number = node.get('num')
        if type(number) is not int or not 0 < number < BROADCAST_NUM or number == local:
            continue
        user = node.get("user") or {}
        name = safe_text.plain(user.get("longName") or user.get("shortName"),
                               limit=40) or "?"
        nid = safe_text.plain(user.get("id"), limit=32) or \
            f"!{int(node['num']):08x}"
        out.append({"label": f"{name} — {nid}",
                    "target": {"kind": "dm", "node": node.get("num")},
                    "name": name})
    return out


# --------------------------------------------------------------------------
# Manual sync + runtime console
# --------------------------------------------------------------------------
SYNC_COUNTS = (5, 10, 20, 50)


class SyncScheduler:
    """Keeps at most one repeating sync job per direction."""

    def __init__(self) -> None:
        """Initialize Sync Scheduler state and its owned resources."""
        self.jobs: List[dict] = []
        self._lock = threading.Lock()

    def add(self, direction: str, count: int, interval_seconds: float) -> None:
        """Add the current state for Bitchat and Meshtastic routing."""
        with self._lock:
            self.jobs = [j for j in self.jobs if j["direction"] != direction]
            if interval_seconds > 0:
                self.jobs.append({
                    "direction": direction,
                    "count": int(count),
                    "interval": float(interval_seconds),
                    "next_at": time.time() + float(interval_seconds),
                })

    def remove(self, direction: str) -> None:
        """Remove the current state for Bitchat and Meshtastic routing."""
        with self._lock:
            self.jobs = [j for j in self.jobs if j["direction"] != direction]

    def due(self, now: Optional[float] = None) -> List[dict]:
        """Return scheduled synchronization entries whose next deadline has arrived."""
        now = time.time() if now is None else now
        with self._lock:
            return [j for j in self.jobs if j["next_at"] <= now]

    @staticmethod
    def mark_sent(job: dict) -> None:
        """Mark sent for Bitchat and Meshtastic routing."""
        job["next_at"] = time.time() + job["interval"]

    def clear(self) -> None:
        """Discard retained Bitchat and Meshtastic routing state for this lifecycle."""
        with self._lock:
            self.jobs.clear()

    def describe(self) -> str:
        """Describe the current state for Bitchat and Meshtastic routing."""
        with self._lock:
            if not self.jobs:
                return tr('periodic sync is off')
            parts = []
            for job in self.jobs:
                name = ("Meshtastic → Bitchat" if job["direction"] == "lora2bit"
                        else "Bitchat → Meshtastic")
                parts.append(tr('{name}: last {count} every {interval}',
                                 name=name,
                                 count=job['count'],
                                 interval=_format_interval(job['interval']),
                             ))
            return "; ".join(parts)


def _format_interval(seconds: float) -> str:
    """Format the applied synchronization interval for display."""
    seconds = max(0.0, float(seconds))
    if seconds >= 86400 and seconds % 86400 == 0:
        days = int(seconds // 86400)
        return tr('{count} d.',
                   count=days,
               )
    if seconds >= 3600 and seconds % 3600 == 0:
        hours = int(seconds // 3600)
        return tr('{count} h.',
                   count=hours,
               )
    if seconds >= 60 and seconds % 60 == 0:
        minutes = int(seconds // 60)
        return tr('{count} min.',
                   count=minutes,
               )
    return tr('{count} s',
               count=int(seconds),
           )


PRIVATE_WARNING_1 = tr(
    'WARNING. The channel is considered private.\n'
    'The bridge works as a transport: it passes data between Bluetooth and'
    ' LoRa.\n'
    'For truly private content, encrypt it first with a separate app (for'
    ' example OpenKeychain/PGP) and send the ciphertext.\n'
    'Question: enable sync for the private channel automatically?')

PRIVATE_WARNING_2 = (
    tr('SECOND CONFIRMATION.\n'
       'Even without reading the text, the participants, the time and the'
       ' volume of traffic are visible.\n'
       'With automatic sync this happens without your involvement.\n'
       'Question: do you confirm the mode for the private channel?',
    ))


# --------------------------------------------------------------------------
# Bitchat -> LoRa forwarding modes ("b" in the console)
# --------------------------------------------------------------------------
# Simple rules, deliberately:
#   bound  — only the phone the bridge is bound to (default);
#   custom — the bound phone plus phones chosen from a list;
#   all    — everything that reaches the phone link.
# Only the *mode* is written to the config file, never the list of phones,
# and the mode never widens a private channel without the usual two "yes".

FORWARD_WARNING_ALL = (
    tr('WARNING: the mode "everything that reaches the phone".\n'
       'The bridge will forward to LoRa messages from any authors that reach'
       ' the phone. Fragments in the chain are not signed, so the author can be'
       " forged in this mode, and part of a group's messages will not reach the"
       ' bridge.\nAuthor names come from their announce or stay as @xxxx.',
    ))

FORWARD_WARNING_CUSTOM = (
    tr('WARNING: forwarding from the chosen Bitchat phones.\n'
       'The bridge will forward to LoRa messages not only from the bound phone'
       ' but also from the peers you tick. Their signature is checked against'
       ' the key from the announce, but you only see what the phone has'
       ' relayed.',
    ))

FORWARD_WARNING_REPLIES = (
    tr('The mode "those I replied to".\n'
       'LoRa receives messages from the bound phone and from the people you'
       ' wrote to yourself in the public chat after their message. Until you'
       ' answer someone, their messages do not go to LoRa. The list builds'
       ' itself and lives until the bridge stops; the text of the messages is'
       ' not read for this.\n'
       'The public chat is not addressed to you personally, so "reply" means'
       ' only this for the bridge: your message went to #mesh after theirs.',
    ))

FORWARD_HINT = (tr('(hint: the list grows as announces arrive from Bitchat '
                   'peers)',
                ))


def _peer_label(ble: "BitchatBLEHandler", peer: str) -> str:
    """One console line for a known Bitchat peer (never the message text)."""
    peer = (peer or "").lower()
    if not peer:
        return "?"
    if ble.bound_peer and peer == ble.bound_peer:
        mark = tr(' [bound]')
    elif peer in ble.bitchat_sources:
        mark = tr(' [chosen]')
    else:
        mark = ""
    nick = safe_text.plain(
        ble.peer_nicknames.get(peer) or
        ble.peer_aliases.get(f"peer:{peer}"), limit=40)
    fp = safe_text.plain(ble.peer_fingerprints.get(peer), limit=64)
    parts = [peer]
    if nick:
        parts.append(f"«{nick}»")
    if fp:
        parts.append(fp)
    return " — ".join(parts) + mark


def _known_peers(ble: "BitchatBLEHandler") -> List[str]:
    """Peer ids whose announce passed the signature check this session."""
    peers = set(ble.peer_keys.keys())
    if ble.bound_peer:
        peers.add(ble.bound_peer)
    peers.update(ble.bitchat_sources)
    return sorted(peers, key=lambda p: (p != ble.bound_peer, p))


def _forward_mode_name(ble: "BitchatBLEHandler") -> str:
    """One human line describing what currently leaves for LoRa."""
    if ble.forward_mode == "all":
        return tr('any phone whose messages reached the bridge')
    if ble.forward_mode == "custom":
        return (tr('{count} selected phones',
                    count=len(ble.bitchat_sources),
                ))
    if ble.forward_mode == "replies":
        return (tr('bound + {count} phones you replied to',
                    count=len(ble.bitchat_replied),
                ))
    return tr('only the bound phone')


# --------------------------------------------------------------------------
# Runner
# --------------------------------------------------------------------------
