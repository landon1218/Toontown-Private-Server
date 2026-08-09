"""A stable per-machine identifier, computed on the player's machine.

The account database stores the id of the machine an account was created on, and
the login path refuses that account from anywhere else.  This is the same class
of control as the access key: it stops an account being passed around, it does
not stop a determined person.  Anyone willing to edit the client can send any id
they like, and this module runs *in the client*.  What it does buy is that the
account someone signed up for is the account they keep using, on the machine
they used, without them having to remember anything.

Sources, most durable first:

``MachineGuid``
    ``HKLM\\SOFTWARE\\Microsoft\\Cryptography\\MachineGuid`` is written once when
    Windows is installed and survives hardware changes, disk cloning aside.  Read
    through the 64-bit view explicitly, because a 32-bit interpreter would
    otherwise be redirected to ``Wow6432Node`` and see a *different* guid.
``Volume serial``
    The serial of the system volume, from ``GetVolumeInformationW``.  Changes if
    the drive is reformatted, which is why it is mixed in rather than used alone.
``Fallback file``
    A random token written next to the game.  Only reached when neither of the
    above is available (Linux, macOS, a locked-down registry).  Deleting it
    changes the id, so it is the weakest source and never the only one if a real
    one can be read.

No subprocesses: shelling out to ``wmic`` flashes a console window on top of a
fullscreen game and is gone from newer Windows builds anyway.

The result is 32 hex characters of SHA-256 over the parts.  Hashing means the
server stores something that cannot be turned back into a machine's identity,
and gives every id the same shape regardless of which sources answered.
"""

import hashlib
import os
import sys
import uuid

# Bump when the recipe changes in a way that must invalidate stored ids. Mixed
# into the digest, so an old id and a new id can never collide.
SCHEME = 'tt-hwid-1'

FALLBACK_FILE = '.machine_id'

_cached = None


def _windowsMachineGuid():
    try:
        import winreg
    except ImportError:
        return None
    try:
        # KEY_WOW64_64KEY: without it a 32-bit build reads the Wow6432Node copy.
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r'SOFTWARE\Microsoft\Cryptography', 0,
                            winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            value, _kind = winreg.QueryValueEx(key, 'MachineGuid')
    except OSError:
        return None
    value = str(value or '').strip()
    return value or None


def _windowsVolumeSerial():
    if os.name != 'nt':
        return None
    try:
        import ctypes
        from ctypes import wintypes
    except ImportError:
        return None
    root = os.environ.get('SystemDrive', 'C:') + '\\'
    serial = ctypes.c_uint32(0)
    try:
        ok = ctypes.windll.kernel32.GetVolumeInformationW(
            wintypes.LPCWSTR(root), None, 0, ctypes.byref(serial), None, None,
            None, 0)
    except (AttributeError, OSError):
        return None
    if not ok or not serial.value:
        return None
    return '%08X' % serial.value


def _fallbackToken(directory=None):
    """A random token persisted beside the game, created on first use.

    Written with a leading dot and no extension so it does not look like
    something worth deleting.  A player who wipes it gets a new machine id and
    has to be unlocked by hand -- which is the same outcome as reinstalling
    Windows, and rare enough to handle case by case.
    """
    path = os.path.join(directory or os.getcwd(), FALLBACK_FILE)
    try:
        with open(path, 'r', encoding='ascii') as fh:
            token = fh.read().strip()
        if token:
            return token
    except (OSError, ValueError, UnicodeDecodeError):
        pass

    token = uuid.uuid4().hex
    try:
        with open(path, 'w', encoding='ascii') as fh:
            fh.write(token + '\n')
    except OSError:
        # Read-only install directory. The id is still stable for this run, and
        # a machine that cannot write beside the game has bigger problems.
        pass
    return token


def collectParts(directory=None):
    """The raw sources that go into the id, in a fixed order.

    Exposed for the diagnostics in ``tools/manage_accounts.py``: when a player
    says their account stopped working, being able to see *which* source moved
    is the difference between a two-minute fix and a guess.
    """
    parts = []
    guid = _windowsMachineGuid()
    if guid:
        parts.append(('machine-guid', guid))
    serial = _windowsVolumeSerial()
    if serial:
        parts.append(('volume-serial', serial))
    if not parts:
        # Nothing durable answered. uuid.getnode() is a MAC address when it can
        # find one and a random number when it cannot, so it is paired with the
        # on-disk token rather than trusted on its own.
        parts.append(('node', '%012X' % uuid.getnode()))
        parts.append(('fallback', _fallbackToken(directory)))
    return parts


def getHardwareId(directory=None, refresh=False):
    """32 hex characters identifying this machine. Never raises, never empty."""
    global _cached
    if _cached and not refresh:
        return _cached
    try:
        parts = collectParts(directory)
    except Exception:  # noqa: BLE001 - a login must never die over this
        parts = []
    if not parts:
        parts = [('platform', sys.platform), ('node', '%012X' % uuid.getnode())]
    blob = '|'.join(['%s=%s' % (name, value) for name, value in
                     sorted(parts)])
    digest = hashlib.sha256(('%s|%s' % (SCHEME, blob)).encode('utf-8'))
    _cached = digest.hexdigest()[:32]
    return _cached


def normalize(hwid):
    """Canonical form for storage and comparison."""
    return ''.join(ch for ch in str(hwid or '').lower() if ch in '0123456789abcdef')
