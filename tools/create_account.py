import argparse
import getpass
import os
import sys


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from otp.login.LocalAccountDB import DEFAULT_ACCOUNT_DB_FILE, upsertAccount


def main(argv=None):
    parser = argparse.ArgumentParser(description='Create or update a local Toontown account.')
    parser.add_argument('username', help='Account username.')
    parser.add_argument('password', nargs='?', help='Account password. Omit to enter it securely.')
    parser.add_argument('--access-level', default='SYSTEM_ADMIN',
                        help='Astron account access level. Defaults to SYSTEM_ADMIN.')
    parser.add_argument('--database', default=DEFAULT_ACCOUNT_DB_FILE,
                        help='Path to the local accounts JSON file.')
    args = parser.parse_args(argv)

    password = args.password
    if password is None:
        password = getpass.getpass('Password: ')
        confirm = getpass.getpass('Confirm password: ')
        if password != confirm:
            print('Passwords did not match.', file=sys.stderr)
            return 1

    if not args.username.strip():
        print('Username cannot be blank.', file=sys.stderr)
        return 1

    if not password:
        print('Password cannot be blank.', file=sys.stderr)
        return 1

    key, account = upsertAccount(args.username, password, args.access_level, args.database)
    accountId = account.get('accountId', 0)
    if accountId:
        print('Updated account "%s" (%s), linked to Astron account %s.' %
              (account['username'], key, accountId))
    else:
        print('Created account "%s" (%s). The Astron account object will be linked on first login.' %
              (account['username'], key))

    return 0


if __name__ == '__main__':
    raise SystemExit(main())
