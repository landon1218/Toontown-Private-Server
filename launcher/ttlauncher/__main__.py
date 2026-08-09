"""Launcher entry point.

    python -m ttlauncher              # GUI
    python -m ttlauncher --headless   # update and exit, no window
    python -m ttlauncher --check      # report status, change nothing

``--headless`` exists so the whole update path can be exercised from a terminal
(and from ``tools/test_client_updater.py``) without a display.
"""

import argparse
import sys


def main(argv=None):
    parser = argparse.ArgumentParser(description='Toontown launcher')
    parser.add_argument('--headless', action='store_true',
                        help='apply any update and exit without a window')
    parser.add_argument('--check', action='store_true',
                        help='report update status and exit')
    parser.add_argument('--repair', action='store_true',
                        help='re-verify every installed file')
    parser.add_argument('--play', action='store_true',
                        help='with --headless, start the game afterwards')
    parser.add_argument('--username', default=None,
                        help='ignored; the game asks for credentials itself')
    parser.add_argument('--access-key', default=None)
    parser.add_argument('--install-dir', default=None)
    parser.add_argument('--manifest-url', action='append', default=None)
    parser.add_argument('--public-key', default=None,
                        help='base64 signing key, for testing a build before '
                             'build_launcher.py bakes one in')
    args = parser.parse_args(argv)

    from . import config as config_mod
    config = config_mod.load()
    if args.install_dir:
        config.install_dir = args.install_dir
    if args.manifest_url:
        config.manifest_urls = args.manifest_url
    if args.public_key:
        config.public_key_b64 = args.public_key

    if not (args.headless or args.check or args.repair):
        from .ui import run
        return run()

    from .updater import AccessDenied, UpdateError, Updater

    def log(message):
        print(message)

    # Carriage-return progress only makes sense on a terminal. Redirected to a
    # file it appends thousands of lines instead of overwriting one, which buries
    # the messages that matter -- so fall back to occasional milestones.
    interactive = sys.stdout.isatty()
    last_decile = {}

    def progress(label, done, total):
        if not total:
            return
        fraction = 100.0 * done / total
        if interactive:
            print('\r  %-34s %5.1f%%' % (label[:34], fraction),
                  end='', flush=True)
            return
        decile = int(fraction // 25)
        if last_decile.get(label) != decile:
            last_decile[label] = decile
            print('  %-34s %5.1f%%' % (label[:34], fraction), flush=True)

    updater = Updater(config.install_dir, config.manifest_urls,
                      config.public_key, log=log)
    settings = updater.load_settings()
    key = args.access_key or settings.get('access_key', '')

    try:
        body = updater.fetch_manifest()
        updater.check_access(body, key)
        plan = updater.plan(body, repair=args.repair)
        print('Published version : %s' % body['version'])
        print('Installed version : %s' % (updater.load_installed().get('version')
                                          or '(none)'))
        print('Plan              : %s' % plan.reason)
        if args.check:
            return 0
        if not plan.up_to_date:
            print('Downloading %d payload(s), %d file(s)...'
                  % (len(plan.payloads), len(plan.needed)))
            # No status= here: the updater's own log already prints to stdout,
            # and passing both would report every step twice. The GUI wants them
            # separate (status line vs detail line); a terminal does not.
            updater.apply(plan, progress=progress)
            print()
        else:
            print('Nothing to do.')
        if args.play:
            # launch() takes no identity any more -- the game asks for
            # credentials itself -- so neither does this.
            process = updater.launch(body)
            return process.wait()
        return 0
    except AccessDenied as exc:
        print('Access denied: %s' % exc, file=sys.stderr)
        return 3
    except UpdateError as exc:
        print('Update failed: %s' % exc, file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
