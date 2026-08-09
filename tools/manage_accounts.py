"""Inspect and repair the local account database.

    python tools/manage_accounts.py list
    python tools/manage_accounts.py show landonthebest
    python tools/manage_accounts.py hwid
    python tools/manage_accounts.py pin landonthebest
    python tools/manage_accounts.py unpin landonthebest
    python tools/manage_accounts.py level someone NO_ACCESS
    python tools/manage_accounts.py password someone
    python tools/manage_accounts.py key someone TT-4KD9M-P2XQ7-WR3NF

The machine lock is the reason this exists.  An account is pinned to the
computer it was created on, and the two things that break that are entirely
normal: somebody buys a new PC, or reinstalls Windows.  Without a way to move
the pin, the only fix would be deleting their account and burning another key.

``pin`` with no ``--hwid`` uses *this* machine, which is what you want for your
own accounts and for the passwordless ``LOGIN_TOKEN`` dev logins.  To move
somebody else's, take the id out of the UberDOG line that refused them --

    :warning: refusing bob: machine id <presented> does not match the pinned <old>

-- or have them run ``ShowMachineId.bat`` from their game folder, and then::

    python tools/manage_accounts.py pin <name> --hwid <their id>

Run this on the server machine: it edits ``astron/databases/accounts.json``
directly.  The UberDOG re-reads that file on every login, so changes take
effect on the player's next attempt, with one exception -- an account already
logged in stays logged in until it disconnects.
"""

import argparse
import getpass
import json
import os
import sys


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from otp.login import HardwareId
from otp.login.LocalAccountDB import (
    DEFAULT_ACCOUNT_DB_FILE,
    createAccountRecord,
    loadAccounts,
    makePasswordHash,
    normalizeUsername,
    saveAccounts,
    utcstamp
)

ACCESS_LEVELS = ('NO_ACCESS', 'USER', 'MODERATOR', 'ADMIN', 'SYSTEM_ADMIN')


def _normalizeKey(key):
    """Match the server's key normalization, without importing the gate.

    ``AccessKeyGateUD`` pulls this out of ``tools/client_dist/accesskeys``; so
    do we, and fall back to a plain uppercase if that tree is missing so the
    tool still runs on a checkout without it.
    """
    try:
        from tools.client_dist import accesskeys
        return accesskeys.normalize(key)
    except ImportError:
        return ''.join(ch for ch in str(key or '').upper() if ch.isalnum())


def _load(path):
    try:
        return loadAccounts(path)
    except (OSError, ValueError) as exc:
        raise SystemExit('cannot read %s: %s' % (path, exc))


def _get(accounts, name):
    key = normalizeUsername(name)
    account = accounts.get(key)
    if account is None:
        raise SystemExit('no account called %r. Try: manage_accounts.py list'
                         % name)
    return key, account


def _upgradeLegacy(accounts, key, account):
    """Turn a bare ``"dev": 100000000`` entry into a record with fields.

    The integer form has nowhere to put a machine id or an access level, so
    anything that needs to write one has to widen it first.  No password is set:
    the entry stays passwordless, which is exactly what it was, and the machine
    lock becomes the thing standing in for one.
    """
    if isinstance(account, dict):
        return account
    record = {
        'username': key,
        'accountId': int(account or 0),
        'accessLevel': 'SYSTEM_ADMIN',
        'created': utcstamp(),
    }
    accounts[key] = record
    return record


def cmd_list(args, accounts):
    if not accounts:
        print('No accounts yet.')
        return 0
    print('  %-20s %-13s %-8s %-10s %s'
          % ('ACCOUNT', 'LEVEL', 'PASSWORD', 'MACHINE', 'KEY'))
    print('  %s' % ('-' * 72))
    for key in sorted(accounts):
        account = accounts[key]
        if not isinstance(account, dict):
            print('  %-20s %-13s %-8s %-10s %s'
                  % (key[:20], 'legacy', 'no', '--', '--'))
            continue
        hwid = account.get('hwid', '')
        print('  %-20s %-13s %-8s %-10s %s'
              % (key[:20],
                 account.get('accessLevel', '?'),
                 'yes' if account.get('algorithm') else 'no',
                 (hwid[:8] if hwid else '-- open --'),
                 account.get('accessKey', '--')))
    print('')
    print('  %d account(s). "-- open --" means not pinned to any machine.'
          % len(accounts))
    return 0


def cmd_show(args, accounts):
    key, account = _get(accounts, args.username)
    if not isinstance(account, dict):
        print('%s: legacy passwordless entry, Astron account %s'
              % (key, account))
        return 0
    safe = {name: value for name, value in account.items()
            if name not in ('hash', 'salt')}
    safe['password'] = 'set' if account.get('algorithm') else 'NOT SET'
    print(json.dumps(safe, indent=2, sort_keys=True))
    return 0


def cmd_hwid(args, accounts):
    print('This machine: %s' % HardwareId.getHardwareId())
    print('')
    print('Built from:')
    for name, value in HardwareId.collectParts():
        print('  %-14s %s' % (name, value))
    return 0


def cmd_pin(args, accounts):
    key, account = _get(accounts, args.username)
    account = _upgradeLegacy(accounts, key, account)
    hwid = HardwareId.normalize(args.hwid) if args.hwid \
        else HardwareId.getHardwareId()
    if not hwid:
        raise SystemExit('%r is not a machine id (32 hex characters)' % args.hwid)
    previous = account.get('hwid', '')
    account['hwid'] = hwid
    saveAccounts(accounts, args.database)
    if previous:
        print('%s re-pinned: %s -> %s' % (key, previous[:8], hwid[:8]))
    else:
        print('%s pinned to machine %s' % (key, hwid[:8]))
    print('It can only be used from that computer now.')
    return 0


def cmd_unpin(args, accounts):
    key, account = _get(accounts, args.username)
    if not isinstance(account, dict) or not account.get('hwid'):
        print('%s is not pinned to a machine.' % key)
        return 0
    del account['hwid']
    saveAccounts(accounts, args.database)
    print('%s unpinned. It will work from any computer until you pin it again.'
          % key)
    print('If want-hwid-lock is on, the next login does NOT re-pin it unless')
    print('hwid-lock-legacy-accounts is also on.')
    return 0


def cmd_level(args, accounts):
    if args.level not in ACCESS_LEVELS:
        raise SystemExit('access level must be one of: %s'
                         % ', '.join(ACCESS_LEVELS))
    key, account = _get(accounts, args.username)
    account = _upgradeLegacy(accounts, key, account)
    was = account.get('accessLevel', '?')
    account['accessLevel'] = args.level
    saveAccounts(accounts, args.database)
    print('%s: %s -> %s' % (key, was, args.level))
    print('Takes effect on their next login.')
    return 0


def cmd_password(args, accounts):
    key, account = _get(accounts, args.username)
    account = _upgradeLegacy(accounts, key, account)
    password = args.password
    if password is None:
        password = getpass.getpass('New password: ')
        if password != getpass.getpass('Confirm: '):
            raise SystemExit('Passwords did not match.')
    if not password:
        raise SystemExit('Password cannot be blank.')
    account.update(makePasswordHash(password))
    saveAccounts(accounts, args.database)
    print('Password set for %s.' % key)
    return 0


def cmd_key(args, accounts):
    key, account = _get(accounts, args.username)
    account = _upgradeLegacy(accounts, key, account)
    if args.clear:
        account.pop('accessKey', None)
        saveAccounts(accounts, args.database)
        print('%s no longer has a signup key, so revoking one cannot lock it '
              'out.' % key)
        return 0
    normalized = _normalizeKey(args.accesskey)
    if not normalized:
        raise SystemExit('pass a key, or --clear')
    account['accessKey'] = normalized
    saveAccounts(accounts, args.database)
    print('%s is now tied to key %s. Revoking that key locks this account out.'
          % (key, normalized))
    return 0


def cmd_create(args, accounts):
    key = normalizeUsername(args.username)
    if key in accounts:
        raise SystemExit('%r already exists. Use "password" to change it.' % key)
    password = args.password
    if password is None:
        password = getpass.getpass('Password: ')
        if password != getpass.getpass('Confirm: '):
            raise SystemExit('Passwords did not match.')
    hwid = ''
    if args.pin:
        hwid = HardwareId.normalize(args.hwid) if args.hwid \
            else HardwareId.getHardwareId()
    accounts[key] = createAccountRecord(args.username, password,
                                        args.level, 0, '', hwid)
    saveAccounts(accounts, args.database)
    print('Created %s (%s)%s.'
          % (key, args.level, ', pinned to %s' % hwid[:8] if hwid else ''))
    print('The Astron account object is linked on first login.')
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='Inspect and repair the local Toontown account database.')
    parser.add_argument('--database', default=DEFAULT_ACCOUNT_DB_FILE,
                        help='path to accounts.json')
    sub = parser.add_subparsers(dest='command')

    sub.add_parser('list', help='every account, one line each')

    show = sub.add_parser('show', help='one account in full (minus the hash)')
    show.add_argument('username')

    sub.add_parser('hwid', help="this machine's id, and what it was built from")

    pin = sub.add_parser('pin', help='lock an account to a machine')
    pin.add_argument('username')
    pin.add_argument('--hwid', default=None,
                     help="the machine id to pin to (default: this machine's)")

    unpin = sub.add_parser('unpin', help='let an account be used anywhere')
    unpin.add_argument('username')

    level = sub.add_parser('level', help='set the access level')
    level.add_argument('username')
    level.add_argument('level', choices=ACCESS_LEVELS)

    password = sub.add_parser('password', help='set or replace the password')
    password.add_argument('username')
    password.add_argument('password', nargs='?', default=None)

    keycmd = sub.add_parser('key', help='set or clear the signup key')
    keycmd.add_argument('username')
    keycmd.add_argument('accesskey', nargs='?', default=None)
    keycmd.add_argument('--clear', action='store_true')

    create = sub.add_parser('create', help='make an account by hand, no key')
    create.add_argument('username')
    create.add_argument('password', nargs='?', default=None)
    create.add_argument('--level', default='NO_ACCESS', choices=ACCESS_LEVELS)
    create.add_argument('--pin', action='store_true',
                        help='also pin it to a machine')
    create.add_argument('--hwid', default=None)

    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 1

    accounts = _load(args.database)
    handlers = {
        'list': cmd_list, 'show': cmd_show, 'hwid': cmd_hwid, 'pin': cmd_pin,
        'unpin': cmd_unpin, 'level': cmd_level, 'password': cmd_password,
        'key': cmd_key, 'create': cmd_create,
    }
    return handlers[args.command](args, accounts)


if __name__ == '__main__':
    raise SystemExit(main())
