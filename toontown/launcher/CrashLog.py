"""Tee the client's output to a crash log, without taking it off the console.

Player builds are started by the launcher with no output capture, so until this
existed every traceback a player hit was written to a handle that went nowhere.
There was no log to ask them for.

``install()`` wraps ``sys.stdout``/``sys.stderr`` so everything still appears in
the console window that runs alongside the client *and* lands in a file under
``<user folder>\\Crash Logs``.  Unhandled exceptions -- on the main thread and on
worker threads -- are written there too, via the excepthooks.

Deliberately plain: no Panda imports, no game imports, nothing that can itself
fail.  It runs before the engine is up, and a logger that crashes the client it
is meant to diagnose would be worse than no logger at all.  Every operation that
touches the filesystem or the console is wrapped, and any failure downgrades to
"carry on without a log" rather than raising.

One limitation worth knowing: Panda's own notify output (the ``:collide(warning):``
lines) is written by C++ to its own stream, so replacing the Python-level
``sys.stderr`` does not capture it.  Python tracebacks -- which is what a crash
actually looks like -- are captured in full.
"""

import os
import sys
import time
import traceback

FOLDER_NAME = 'Crash Logs'
KEEP_LOGS = 20

_installed = False
_log_path = None
_handle = None


def log_dir():
    """``<user folder>\\Crash Logs``, e.g. ``C:\\Users\\Bob\\Crash Logs``."""
    return os.path.join(os.path.expanduser('~'), FOLDER_NAME)


def log_path():
    """Path of the log for this run, or None if logging could not start."""
    return _log_path


class _Tee(object):
    """Write to the real stream and the log file; never raise at either."""

    def __init__(self, stream, handle):
        self._stream = stream
        self._handle = handle

    def write(self, text):
        if self._stream is not None:
            try:
                self._stream.write(text)
            except Exception:
                # A closed or redirected console must not stop the log.
                pass
        try:
            self._handle.write(text)
            # Flushed per write on purpose: a hard crash (or a player closing
            # the window) must not lose the last few lines, which are the ones
            # that say what went wrong.
            self._handle.flush()
        except Exception:
            pass

    def writelines(self, lines):
        for line in lines:
            self.write(line)

    def flush(self):
        for target in (self._stream, self._handle):
            try:
                if target is not None:
                    target.flush()
            except Exception:
                pass

    def isatty(self):
        try:
            return self._stream is not None and self._stream.isatty()
        except Exception:
            return False

    @property
    def encoding(self):
        return getattr(self._stream, 'encoding', 'utf-8')

    def fileno(self):
        # Some libraries probe for a real fd. Hand them the console's, so
        # subprocess redirection keeps working.
        if self._stream is None:
            raise OSError('no file descriptor')
        return self._stream.fileno()


def _prune(directory):
    """Keep the newest ``KEEP_LOGS`` files so the folder cannot grow forever."""
    try:
        names = [n for n in os.listdir(directory)
                 if n.startswith('client-') and n.endswith('.log')]
        for name in sorted(names)[:-KEEP_LOGS]:
            try:
                os.unlink(os.path.join(directory, name))
            except OSError:
                pass
    except OSError:
        pass


def _write_header(handle):
    handle.write('Toontown client log\n')
    handle.write('started  : %s\n' % time.strftime('%Y-%m-%d %H:%M:%S'))
    handle.write('python   : %s\n' % sys.version.replace('\n', ' '))
    handle.write('exe      : %s\n' % sys.executable)
    handle.write('cwd      : %s\n' % os.getcwd())
    handle.write('-' * 70 + '\n')
    handle.flush()


def install():
    """Start teeing. Returns the log path, or None if it could not start."""
    global _installed, _log_path, _handle
    if _installed:
        return _log_path
    _installed = True

    directory = log_dir()
    try:
        os.makedirs(directory, exist_ok=True)
        # Timestamped so a player can send "the one from when it crashed", and
        # so two clients running at once do not fight over one file.
        name = 'client-%s.log' % time.strftime('%Y%m%d-%H%M%S')
        path = os.path.join(directory, name)
        handle = open(path, 'w', encoding='utf-8', errors='replace')
        _write_header(handle)
        # After creating this run's file, not before, so the cap counts it.
        _prune(directory)
    except Exception as exc:
        # No log is survivable; a failed launch is not.
        try:
            sys.stderr.write('Could not open a crash log in %s (%s)\n'
                             % (directory, exc))
        except Exception:
            pass
        return None

    _handle = handle
    _log_path = path
    sys.stdout = _Tee(sys.stdout, handle)
    sys.stderr = _Tee(sys.stderr, handle)

    _install_excepthooks()

    print('Crash log: %s' % path)
    return path


def _report(kind, value, tb, what='Unhandled exception'):
    text = ''.join(traceback.format_exception(kind, value, tb))
    banner = '\n%s\n%s at %s\n%s\n' % (
        '=' * 70, what, time.strftime('%Y-%m-%d %H:%M:%S'), '=' * 70)
    # Straight to stderr, which is the tee -- so this lands in the console the
    # player is looking at and in the file at the same time.
    try:
        sys.stderr.write(banner)
        sys.stderr.write(text)
        sys.stderr.write('\nThis was written to: %s\n' % (_log_path or '(no log)'))
        sys.stderr.flush()
    except Exception:
        pass


def _install_excepthooks():
    previous = sys.excepthook

    def hook(kind, value, tb):
        _report(kind, value, tb)
        # Only chain to a hook somebody else installed. The *default* hook
        # writes to sys.stderr, which is now the tee, so chaining to it would
        # print every traceback twice -- in the console and in the file.
        try:
            if previous not in (None, hook, sys.__excepthook__):
                previous(kind, value, tb)
        except Exception:
            pass

    sys.excepthook = hook

    # Exceptions on worker threads never reach sys.excepthook.
    try:
        import threading
    except Exception:
        return
    if hasattr(threading, 'excepthook'):
        def on_thread(args):
            _report(args.exc_type, args.exc_value, args.exc_traceback,
                    'Unhandled exception on thread %r'
                    % getattr(args.thread, 'name', '?'))
        threading.excepthook = on_thread
