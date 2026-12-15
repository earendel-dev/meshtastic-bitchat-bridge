"""Persistent Bitchat key material; serialized only inside the DPAPI profile."""
from dataclasses import dataclass, field
import hashlib
import secrets

import nacl.bindings
import nacl.signing


@dataclass(frozen=True)
class ClientIdentity:
    signing_seed: bytes = field(repr=False)
    noise_private: bytes = field(repr=False)

    def __post_init__(self):
        """Validate client cryptographic identity invariants after construction."""
        if any(not isinstance(key, bytes) or len(key) != 32
               for key in (self.signing_seed, self.noise_private)):
            raise ValueError('Invalid protected client identity')

    @classmethod
    def generate(cls):
        """Generate the current state for client cryptographic identity."""
        return cls(secrets.token_bytes(32), secrets.token_bytes(32))

    @classmethod
    def from_config(cls, value):
        """Validate stored preferences and supply compatible defaults."""
        if not isinstance(value, dict) or set(value) != {'signing_seed', 'noise_private'}:
            raise ValueError('Invalid protected client identity')
        return cls(**value)

    def protected_values(self):
        """Serialize private identity material for protected profile storage only."""
        return dict(signing_seed=self.signing_seed, noise_private=self.noise_private)

    @property
    def signing_key(self):
        """Construct the signing-key object from the protected identity seed."""
        return nacl.signing.SigningKey(self.signing_seed)

    @property
    def noise_public(self):
        """Derive the public Noise static key for this identity."""
        return nacl.bindings.crypto_scalarmult_base(self.noise_private)

    @property
    def peer(self):
        """Derive the Bitchat participant identifier from its cryptographic public key."""
        return hashlib.sha256(self.noise_public).digest()[:8].hex()

    @property
    def fingerprint(self):
        """Return the full public-key fingerprint used for identity verification."""
        digest = hashlib.sha256(self.noise_public).hexdigest().upper()
        return ' '.join(digest[index:index + 4] for index in range(0, 64, 4))


def load_or_create(cfg, path):
    """Never silently replace damaged keys with a new, same-named identity."""
    stored = cfg.get('client_identity', {})
    if stored != {}:
        return ClientIdentity.from_config(stored)
    identity = ClientIdentity.generate()
    cfg['client_identity'] = identity.protected_values()
    if path:
        import bridge
        bridge.save_config(path, cfg)
    return identity
