"""Dependency-free Ed25519 (RFC 8032) signing and verification.

Why this exists instead of ``cryptography``/``PyNaCl``: the launcher that players
run has to verify the update manifest's signature, and it must do that with
nothing but the Python standard library.  The launcher is frozen with
PyInstaller, so every third-party package is another wheel to keep building for
a machine that is not ours.  A manifest is a few kilobytes and gets signed once
per release and verified once per launch, so the slow affine-coordinate
reference algorithm is irrelevant here -- correctness and zero dependencies win.

The maths is the standard RFC 8032 reference construction.  ``selftest()`` runs
the RFC's own test vectors; :mod:`tools.test_client_updater` calls it, and so
does ``publish_update.py`` before it signs anything.  If this module is ever
edited, that self-test is the thing that says whether it still works.
"""

import hashlib
import os

__all__ = [
    'generate_seed',
    'publickey',
    'sign',
    'verify',
    'SIGNATURE_SIZE',
    'PUBLIC_KEY_SIZE',
    'SEED_SIZE',
    'selftest',
]

SEED_SIZE = 32
PUBLIC_KEY_SIZE = 32
SIGNATURE_SIZE = 64

_b = 256
_q = 2 ** 255 - 19
_l = 2 ** 252 + 27742317777372353535851937790883648493


def _sha512(data):
    return hashlib.sha512(data).digest()


def _inv(x):
    return pow(x, _q - 2, _q)


_d = -121665 * _inv(121666) % _q
_I = pow(2, (_q - 1) // 4, _q)


def _xrecover(y):
    xx = (y * y - 1) * _inv(_d * y * y + 1)
    x = pow(xx, (_q + 3) // 8, _q)
    if (x * x - xx) % _q != 0:
        x = (x * _I) % _q
    if x % 2 != 0:
        x = _q - x
    return x


_By = 4 * _inv(5)
_Bx = _xrecover(_By)
_B = (_Bx % _q, _By % _q)

_IDENTITY = (0, 1)


def _edwards_add(p, q_):
    x1, y1 = p
    x2, y2 = q_
    xx = x1 * x2 % _q
    yy = y1 * y2 % _q
    dxy = _d * xx % _q * yy % _q
    x3 = (x1 * y2 + x2 * y1) * _inv(1 + dxy)
    y3 = (y1 * y2 + xx) * _inv(1 - dxy)
    return (x3 % _q, y3 % _q)


def _scalarmult(p, e):
    """Double-and-add, iterative so a 253-bit scalar cannot blow the stack."""
    result = _IDENTITY
    addend = p
    while e > 0:
        if e & 1:
            result = _edwards_add(result, addend)
        addend = _edwards_add(addend, addend)
        e >>= 1
    return result


def _encodeint(y):
    return y.to_bytes(32, 'little')


def _decodeint(s):
    return int.from_bytes(s, 'little')


def _encodepoint(p):
    x, y = p
    # The sign of x rides in the top bit of the final byte.
    return _encodeint(y | ((x & 1) << 255))


def _decodepoint(s):
    raw = _decodeint(s)
    y = raw & ((1 << 255) - 1)
    x = _xrecover(y)
    if x & 1 != (raw >> 255) & 1:
        x = _q - x
    point = (x, y)
    if not _isoncurve(point):
        raise ValueError('decoding point that is not on the curve')
    return point


def _isoncurve(p):
    x, y = p
    return (-x * x + y * y - 1 - _d * x * x * y * y) % _q == 0


def _bit(h, i):
    return (h[i // 8] >> (i % 8)) & 1


def _secret_scalar(h):
    """Clamp the SHA-512 left half into a valid scalar, per RFC 8032."""
    a = 2 ** (_b - 2)
    for i in range(3, _b - 2):
        a += 2 ** i * _bit(h, i)
    return a


def generate_seed():
    """A fresh 32-byte private seed from the OS CSPRNG."""
    return os.urandom(SEED_SIZE)


def publickey(seed):
    """Derive the 32-byte public key from a 32-byte private seed."""
    if len(seed) != SEED_SIZE:
        raise ValueError('seed must be %d bytes, got %d' % (SEED_SIZE, len(seed)))
    h = _sha512(seed)
    a = _secret_scalar(h)
    return _encodepoint(_scalarmult(_B, a))


def sign(message, seed, pub=None):
    """Return the 64-byte detached signature of ``message``."""
    if len(seed) != SEED_SIZE:
        raise ValueError('seed must be %d bytes, got %d' % (SEED_SIZE, len(seed)))
    if pub is None:
        pub = publickey(seed)
    h = _sha512(seed)
    a = _secret_scalar(h)
    r = _decodeint(_sha512(h[32:64] + message)) % _l
    big_r = _scalarmult(_B, r)
    encoded_r = _encodepoint(big_r)
    k = _decodeint(_sha512(encoded_r + pub + message)) % _l
    s = (r + k * a) % _l
    return encoded_r + _encodeint(s)


def verify(signature, message, pub):
    """True if ``signature`` is a valid Ed25519 signature. Never raises."""
    try:
        if len(signature) != SIGNATURE_SIZE or len(pub) != PUBLIC_KEY_SIZE:
            return False
        big_r = _decodepoint(signature[:32])
        big_a = _decodepoint(pub)
        s = _decodeint(signature[32:64])
        if s >= _l:
            # Non-canonical S; reject rather than accept a malleable variant.
            return False
        k = _decodeint(_sha512(signature[:32] + pub + message)) % _l
        left = _scalarmult(_B, s)
        right = _edwards_add(big_r, _scalarmult(big_a, k))
        return left == right
    except (ValueError, IndexError):
        return False


# RFC 8032 section 7.1 test vectors: (seed, public key, message, signature).
_VECTORS = [
    (
        '9d61b19deffd5a60ba844af492ec2cc4'
        '4449c5697b326919703bac031cae7f60',
        'd75a980182b10ab7d54bfed3c964073a'
        '0ee172f3daa62325af021a68f707511a',
        '',
        'e5564300c360ac729086e2cc806e828a'
        '84877f1eb8e5d974d873e06522490155'
        '5fb8821590a33bacc61e39701cf9b46b'
        'd25bf5f0595bbe24655141438e7a100b',
    ),
    (
        '4ccd089b28ff96da9db6c346ec114e0f'
        '5b8a319f35aba624da8cf6ed4fb8a6fb',
        '3d4017c3e843895a92b70aa74d1b7ebc'
        '9c982ccf2ec4968cc0cd55f12af4660c',
        '72',
        '92a009a9f0d4cab8720e820b5f642540'
        'a2b27b5416503f8fb3762223ebdb69da'
        '085ac1e43e15996e458f3613d0f11d8c'
        '387b2eaeb4302aeeb00d291612bb0c00',
    ),
    (
        'c5aa8df43f9f837bedb7442f31dcb7b1'
        '66d38535076f094b85ce3a2e0b4458f7',
        'fc51cd8e6218a1a38da47ed00230f058'
        '0816ed13ba3303ac5deb911548908025',
        'af82',
        '6291d657deec24024827e69c3abe01a3'
        '0ce548a284743a445e3680d7db5ac3ac'
        '18ff9b538d16f290ae67f760984dc659'
        '4a7c15e9716ed28dc027beceea1ec40a',
    ),
]


def selftest():
    """Run the RFC 8032 vectors plus negative cases. Raises on failure."""
    for seed_hex, pub_hex, msg_hex, sig_hex in _VECTORS:
        seed = bytes.fromhex(seed_hex)
        expected_pub = bytes.fromhex(pub_hex)
        message = bytes.fromhex(msg_hex)
        expected_sig = bytes.fromhex(sig_hex)

        pub = publickey(seed)
        if pub != expected_pub:
            raise AssertionError(
                'public key mismatch for seed %s: %s' % (seed_hex, pub.hex()))
        sig = sign(message, seed, pub)
        if sig != expected_sig:
            raise AssertionError(
                'signature mismatch for seed %s: %s' % (seed_hex, sig.hex()))
        if not verify(sig, message, pub):
            raise AssertionError('valid signature rejected for seed %s' % seed_hex)

        # A tampered message must not verify.
        if verify(sig, message + b'x', pub):
            raise AssertionError('signature accepted for tampered message')
        # A tampered signature must not verify.
        bad = bytearray(sig)
        bad[0] ^= 0x01
        if verify(bytes(bad), message, pub):
            raise AssertionError('tampered signature accepted')
        # A different key must not verify.
        other = publickey(bytes(32))
        if verify(sig, message, other):
            raise AssertionError('signature accepted under wrong public key')

    # Wrong-length inputs are rejected rather than raising.
    if verify(b'', b'msg', publickey(bytes(32))):
        raise AssertionError('empty signature accepted')
    if verify(bytes(64), b'msg', b''):
        raise AssertionError('empty public key accepted')
    return True


if __name__ == '__main__':
    selftest()
    print('ed25519_pure: RFC 8032 self-test passed')
