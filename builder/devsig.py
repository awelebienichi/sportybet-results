"""Checks a phone's signature on a builder request (16 Dec, user: one account, one phone at a time).
Each phone's browser makes its own ECDSA P-256 key pair (WebCrypto; the private half can't be copied out of the browser) and
signs every request; the builder keeps only the public half (users/<id>/profile.json) and checks the signature here.
Plain Python on purpose: nothing to install on the GitHub runner."""
import hashlib

P = 0xffffffff00000001000000000000000000000000ffffffffffffffffffffffff
A = P - 3
B = 0x5ac635d8aa3a93e7b3ebbd55769886bc651d06b0cc53b0f63bce3c3e27d2604b
N = 0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551
G = (0x6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296, 0x4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5)

def _add(p, q):
    if p is None: return q
    if q is None: return p
    if p[0] == q[0] and (p[1] + q[1]) % P == 0: return None
    if p == q: l = (3 * p[0] * p[0] + A) * pow(2 * p[1], -1, P) % P
    else: l = (q[1] - p[1]) * pow(q[0] - p[0], -1, P) % P
    x = (l * l - p[0] - q[0]) % P
    return x, (l * (p[0] - x) - p[1]) % P

def _mul(k, p):
    r = None
    while k:
        if k & 1: r = _add(r, p)
        p = _add(p, p); k >>= 1
    return r

def device_id(pub_hex):
    """short public id of a phone: sha256 of its raw public key"""
    return hashlib.sha256(bytes.fromhex(pub_hex)).hexdigest()

def verify(pub_hex, message, sig_hex):
    """pub: raw 65-byte key (04|X|Y) as hex; sig: WebCrypto's r|s (64 bytes) as hex; message: the exact signed text"""
    try:
        pub, sig = bytes.fromhex(pub_hex), bytes.fromhex(sig_hex)
        if len(pub) != 65 or pub[0] != 4 or len(sig) != 64: return False
        Q = (int.from_bytes(pub[1:33], "big"), int.from_bytes(pub[33:], "big"))
        if (Q[1] * Q[1] - (Q[0] ** 3 + A * Q[0] + B)) % P: return False          # not on the curve
        r, s = int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big")
        if not (0 < r < N and 0 < s < N): return False
        e = int.from_bytes(hashlib.sha256(message.encode()).digest(), "big")
        w = pow(s, -1, N)
        X = _add(_mul(e * w % N, G), _mul(r * w % N, Q))
        return X is not None and X[0] % N == r
    except Exception:
        return False
