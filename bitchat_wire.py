"""Bounded public-packet compression used by the official v1/v2 codec."""
import zlib

MAX_ANNOUNCE_PAYLOAD = 4096
PRIVATE_PAYLOAD_BOUNDS = {0x10: (32, 512), 0x11: (20, 16404)}


def encode_payload(payload: bytes) -> tuple[bytes, int]:
    """Encode the deployed Bitchat application payload format."""
    if len(payload) > 65535:
        raise ValueError('Bitchat v1 payload exceeds the size limit')
    if len(payload) >= 100 and len(set(payload)) / min(len(payload), 256) < .9:
        compressor = zlib.compressobj(wbits=-15)
        compressed = compressor.compress(payload) + compressor.flush()
        if 0 < len(compressed) < len(payload):
            return len(payload).to_bytes(2, 'big') + compressed, 4
    return payload, 0


def decode_payload(payload: bytes, version=1, *, max_output=65536) -> bytes | None:
    """Decode the deployed Bitchat application payload format."""
    width = 4 if version == 2 else 2
    if len(payload) <= width:
        return None
    expected = int.from_bytes(payload[:width], 'big')
    if not 0 < expected <= min(65536, max_output):
        return None
    for window in (-15, 15):
        try:
            decoder = zlib.decompressobj(window)
            result = decoder.decompress(payload[width:], expected + 1)
            if decoder.eof and not decoder.unconsumed_tail and not decoder.unused_data and len(result) == expected:
                return result
        except zlib.error:
            pass
    try:
        import lz4.block
        result = lz4.block.decompress(payload[width:], uncompressed_size=expected)
        return result if len(result) == expected else None
    except Exception:
        return None
