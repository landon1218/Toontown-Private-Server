"""Stage a distributable Toontown client from the development tree.

    python -m tools.client_dist.build_client --out dist/client

What comes out is a self-contained folder a player can run with no Python and no
Panda3D installed: the game code, the resources, a client-only ``Configrc.prc``,
and the Panda3D 1.11 runtime.  ``publish_update.py`` hashes that folder, packs
what changed, and uploads it.

Three things about this tree are not obvious and are worth stating once:

*  **The runtime is not optional.** ``toontown/battle/_preserved_pyc`` holds
   ``cpython-39`` bytecode for four battle modules whose sources are gone, and
   its loader refuses to run under any other Python.  A player cannot bring
   their own interpreter, so we ship ours.
*  **Exclusion, not inclusion.** The copy takes everything except a blocklist.
   That way a new root-level registry (``custom_toon_anims.json`` and friends)
   ships automatically instead of silently going missing on the next release.
*  **Server code is stripped only on request.** ``--strip-server-code`` removes
   the AI, UberDOG and bot modules and then statically resolves every import in
   what remains; if anything the client needs was in there, the build fails and
   names it rather than shipping a client that dies on a traceback.

The blocklist below is the security boundary.  ``astron/databases`` holds every
account, and ``tools/client_dist`` holds the manifest signing key -- neither may
ever reach a player, which is why both whole trees are excluded rather than
filtered file by file.
"""

import argparse
import ast
import json
import os
import re
import shutil
import sys
import time

# Directories never copied, matched against the path relative to the repo root.
EXCLUDE_DIRS = frozenset({
    # Server-side state and secrets.
    'astron',           # server config + databases/accounts.json
    'data',             # per-district building persistence
    'logs',
    # Excluded wholesale, then selectively re-added by
    # include_referenced_config(): it holds the admin roster, the redemption
    # codes and the district list, and only two of its files are client-side.
    'config',
    # Development tooling. Also where the signing key and access key list live.
    'tools',
    'anim_work',
    'screenshots',
    'errorCode',
    'OpenToontown_Model_Browser',
    'Prop Bams Converted 2 Egg',
    'freemocap-main',
    # Bundled or vendored trees that are not the client.
    'blender-2.92.0-windows64',
    'Panda COPY',
    'Panda3D-1.11',
    'darwin',
    'linux',
    'win32',            # server/dev batch files; the launcher replaces them
    # Housekeeping.
    '.git',
    '.vscode',
    '.idea',
    '__pycache__',
    'toontask_editor_backups',
    'dist',
})

# Root-level files never copied.
EXCLUDE_ROOT_FILES = frozenset({
    'PPYTHON_PATH',         # points at a path only this machine has
    'useropt.json',         # per-player settings; the client writes its own
    'requirements.txt',
    'CLAUDE.md',
    'AGENTS.md',
    'README.md',
    'LICENSE',
    'vscode.code-workspace',
    'run_toontask_editor.bat',
    'Resources tree -f.txt',
})

# Glob-ish suffixes never copied, at any depth.
EXCLUDE_SUFFIXES = ('.zip', '.lnk', '.pyo', '.log', '.bak', '.orig', '.rej',
                    '.pdb', '.ilk', '.exp')

# Python modules that only ever run server-side. Removed by --strip-server-code.
SERVER_CODE_DIRS = (
    'toontown/ai',
    'toontown/uberdog',
    'toontown/bots',
    'otp/ai',
    'otp/uberdog',
)

# Suffixes marking a server-side distributed class. The client repository uses
# no dcSuffix (only ToontownInternalRepository sets dcSuffix='AI'/'UD'), so the
# client never imports these by name.
SERVER_CODE_SUFFIXES = ('AI.py', 'UD.py', 'AIRepository.py', 'UDRepository.py')

# Never stripped regardless of name: the preserved bytecode and its loaders are
# client-side, and one of them is literally called DistributedBattleBase.
STRIP_EXEMPT = (
    'toontown/battle/_preserved_pyc',
)

# Config variables that only mean something to the AI/UberDOG. Dropped from the
# client's Configrc.prc: they leak the shape of the server and, worse, invite a
# player to "fix" their game by editing values the client never reads.
SERVER_ONLY_PRC_PREFIXES = (
    'bot-', 'want-bot', 'district-', 'memory-probe-', 'want-memory-probe',
)
# ...except these, which match a prefix above but are read by the CLIENT, in
# ToontownClientRepository's waitForShardList. Stripping them shipped a client
# whose only copy of these timings was the code default, so tuning how long a
# player waits for the district list meant a new build.
CLIENT_PRC_NAMES = frozenset({
    'district-list-startup-timeout', 'district-list-retry-delay',
    'district-stats-timeout',
})
SERVER_ONLY_PRC_NAMES = frozenset({
    'want-bots', 'server-data-folder', 'accountdb-local-file',
    'reset-buildings-on-startup', 'state-cache-sweep-interval',
    'show-welcome-valley-district', 'console-login',
    'default-access-level',   # read by the UberDOG only; do not hint at it
    # The signup gate and machine lock are enforced server-side. Shipping their
    # settings would tell a player exactly which knob to look for, and the
    # client never reads them anyway.
    'want-access-key-gate', 'allow-account-creation', 'access-key-single-use',
    'access-key-revoke-locks-account', 'want-hwid-lock',
    'hwid-lock-legacy-accounts', 'allow-legacy-playtoken-login',
    'access-key-file', 'access-key-claims-file',
    # NOT stripped: account-min-name-length / account-min-password-length. The
    # signup screen reads them to check the form before sending it, so shipping
    # them is what keeps the client's complaint and the server's ruling the
    # same. They give nothing away.
})

_CONFIG_REF = re.compile(r"""['"]config/([A-Za-z0-9_.\-]+)['"]""")

# Config files that must never reach a player even though client-side code
# mentions their path. Auto-discovery found admin_book_roles.json this way:
# MagicWordIndex names it, but the file lists who holds admin on the server and
# the word it gates runs at EXEC_LOC_SERVER anyway. Every read of these is
# guarded by os.path.isfile, so withholding them is safe.
SENSITIVE_CONFIG_FILES = frozenset({
    'admin_book_roles.json',        # who is an admin
    'redemption_codes.json',        # unredeemed promo codes
    'spellbook.json',               # magic word configuration
    'districts.txt',                # server district roster
    'admin_invasion_orders.json',
    'automatic_invasion_registry.json',
    'cj_contest_state.json',        # private scores and unclaimed awards
    'boss_battle_waves.json',       # server-side wave composition
})

# ...plus anything matching these, so a new server-side registry does not get
# swept into the client by accident.
SENSITIVE_CONFIG_PREFIXES = ('bot_',)


class BuildError(Exception):
    pass


def _rel(root, path):
    return os.path.relpath(path, root).replace(os.sep, '/')


def _excluded(rel_path, name, is_dir):
    if is_dir:
        return name in EXCLUDE_DIRS or rel_path in EXCLUDE_DIRS
    if name in EXCLUDE_ROOT_FILES and '/' not in rel_path:
        return True
    if name in EXCLUDE_ROOT_FILES:
        return True
    return name.endswith(EXCLUDE_SUFFIXES)


def _should_strip(rel_path):
    if any(rel_path.startswith(keep) for keep in STRIP_EXEMPT):
        return False
    if any(rel_path == d or rel_path.startswith(d + '/')
           for d in SERVER_CODE_DIRS):
        return True
    return rel_path.endswith(SERVER_CODE_SUFFIXES)


def _copy_if_changed(src, dst, stats):
    """copy2 unless destination already matches on size and mtime.

    Rebuilds are the common case (edit two .py files, republish) and the
    resources tree is 759 MB, so skipping unchanged files turns a multi-minute
    copy into a few seconds.
    """
    try:
        s = os.stat(src)
    except OSError as exc:
        raise BuildError('cannot read %s: %s' % (src, exc))
    try:
        d = os.stat(dst)
        if d.st_size == s.st_size and abs(d.st_mtime - s.st_mtime) < 2:
            stats['skipped'] += 1
            return False
    except OSError:
        pass
    parent = os.path.dirname(dst)
    if parent:
        os.makedirs(parent, exist_ok=True)
    shutil.copy2(src, dst)
    stats['copied'] += 1
    stats['bytes'] += s.st_size
    return True


def stage(source_root, out_dir, strip_server_code=False, verbose=False,
          progress=None):
    """Copy the client subset of ``source_root`` into ``out_dir``."""
    source_root = os.path.abspath(source_root)
    out_dir = os.path.abspath(out_dir)
    if out_dir.startswith(source_root + os.sep) and \
            _rel(source_root, out_dir).split('/')[0] not in EXCLUDE_DIRS:
        raise BuildError(
            'output directory %s is inside the source tree but not excluded; '
            'use dist/ or a path outside the repo' % out_dir)

    stats = {'copied': 0, 'skipped': 0, 'stripped': 0, 'bytes': 0}
    kept = set()

    for dirpath, dirnames, filenames in os.walk(source_root):
        rel_dir = _rel(source_root, dirpath)
        if rel_dir == '.':
            rel_dir = ''
        dirnames[:] = sorted(
            d for d in dirnames
            if not _excluded('%s/%s' % (rel_dir, d) if rel_dir else d, d, True))
        if strip_server_code:
            dirnames[:] = [
                d for d in dirnames
                if not _should_strip('%s/%s' % (rel_dir, d) if rel_dir else d)]

        for name in sorted(filenames):
            rel_path = '%s/%s' % (rel_dir, name) if rel_dir else name
            if _excluded(rel_path, name, False):
                continue
            if strip_server_code and _should_strip(rel_path):
                stats['stripped'] += 1
                continue
            src = os.path.join(dirpath, name)
            dst = os.path.join(out_dir, rel_path.replace('/', os.sep))
            if _copy_if_changed(src, dst, stats) and verbose:
                print('  + %s' % rel_path)
            kept.add(rel_path)
            if progress and (stats['copied'] + stats['skipped']) % 500 == 0:
                progress('staging', stats['copied'] + stats['skipped'], None)

    return stats, kept


def prune_removed(out_dir, kept, extra_keep=()):
    """Delete files in ``out_dir`` that the current build no longer produces.

    Without this, a file renamed in the repo would linger in every player's
    install forever, and the manifest would keep listing it.
    """
    out_dir = os.path.abspath(out_dir)
    keep = set(kept) | set(extra_keep)
    removed = []
    for dirpath, dirnames, filenames in os.walk(out_dir, topdown=False):
        for name in filenames:
            rel = _rel(out_dir, os.path.join(dirpath, name))
            if rel not in keep:
                os.unlink(os.path.join(dirpath, name))
                removed.append(rel)
        if not os.listdir(dirpath) and os.path.abspath(dirpath) != out_dir:
            os.rmdir(dirpath)
    return removed


def include_referenced_config(source_root, out_dir, kept):
    """Ship the ``config/*.json`` files the staged client code actually reads.

    ``config/`` as a whole is excluded because it holds the admin role list, the
    redemption codes and the district roster.  But a few entries are read by
    Globals modules that the client imports too, so scan the staged sources for
    ``'config/<name>'`` literals and copy exactly those.
    """
    wanted = set()
    for dirpath, _dirnames, filenames in os.walk(out_dir):
        for name in filenames:
            if not name.endswith('.py'):
                continue
            path = os.path.join(dirpath, name)
            try:
                with open(path, 'r', encoding='utf-8', errors='replace') as fh:
                    wanted.update(_CONFIG_REF.findall(fh.read()))
            except OSError:
                continue

    added = []
    withheld = []
    for name in sorted(wanted):
        if name in SENSITIVE_CONFIG_FILES or \
                name.startswith(SENSITIVE_CONFIG_PREFIXES):
            withheld.append(name)
            continue
        src = os.path.join(source_root, 'config', name)
        if not os.path.isfile(src):
            continue
        rel = 'config/%s' % name
        dst = os.path.join(out_dir, 'config', name)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
        kept.add(rel)
        added.append(rel)
    return added, withheld


def write_client_config(source_root, out_dir, game_server=None,
                        server_version=None):
    """Write a client-only ``etc/Configrc.prc`` derived from the dev one."""
    src = os.path.join(source_root, 'etc', 'Configrc.prc')
    if not os.path.isfile(src):
        raise BuildError('missing %s' % src)
    with open(src, 'r', encoding='utf-8', errors='replace') as fh:
        lines = fh.read().splitlines()

    out_lines = []
    dropped = []
    pending_comments = []
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith('#'):
            pending_comments.append(line)
            continue
        name = stripped.split()[0]
        server_only = name not in CLIENT_PRC_NAMES and \
            (name in SERVER_ONLY_PRC_NAMES or
             any(name.startswith(prefix) for prefix in SERVER_ONLY_PRC_PREFIXES))
        if server_only:
            dropped.append(name)
            # Drop the comment block that documented it, too.
            pending_comments = []
            continue
        if name == 'server-version' and server_version:
            out_lines.extend(pending_comments)
            pending_comments = []
            out_lines.append('server-version %s' % server_version)
            continue
        out_lines.extend(pending_comments)
        pending_comments = []
        out_lines.append(line)
    out_lines.extend(pending_comments)

    header = [
        '# Toontown client configuration -- GENERATED by',
        '# tools/client_dist/build_client.py. Do not edit here; edit',
        '# etc/Configrc.prc in the development tree and rebuild.',
        '#',
        '# Server-only variables (bot-*, district-*, accountdb-local-file, ...)',
        '# are stripped: the client never reads them.',
        '',
    ]
    footer = ['', '# --- client overrides ---']
    if game_server:
        footer.append('# Default server; the launcher overrides this via the')
        footer.append('# GAME_SERVER environment variable at launch.')
        footer.append('# %s' % game_server)
    # A player's machine is not ours: never leave a dev console flag on.
    footer.append('want-dev 0')
    footer.append('console-output 1')

    dst = os.path.join(out_dir, 'etc', 'Configrc.prc')
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write('\n'.join(header + out_lines + footer) + '\n')
    return dropped


def bundle_runtime(panda_root, out_dir, verbose=False):
    """Copy the Panda3D runtime into ``<out>/python`` and ``<out>/panda3d`` etc.

    The layout mirrors the Panda3D install so that ``python/ppython.exe`` finds
    its own libraries exactly as it does on this machine.
    """
    panda_root = os.path.abspath(panda_root)
    if not os.path.isdir(panda_root):
        raise BuildError('Panda3D root not found: %s' % panda_root)
    ppython = os.path.join(panda_root, 'python', 'ppython.exe')
    if not os.path.isfile(ppython):
        raise BuildError('no python/ppython.exe under %s' % panda_root)

    stats = {'copied': 0, 'skipped': 0, 'bytes': 0}
    kept = set()
    # Everything the interpreter and the engine need at runtime. 'etc' is
    # Panda's own prc dir and must not collide with the game's etc/, so it is
    # remapped under panda_etc/.
    subdirs = ('python', 'bin', 'panda3d', 'direct', 'pandac', 'models', 'plugins')
    for sub in subdirs:
        src_dir = os.path.join(panda_root, sub)
        if not os.path.isdir(src_dir):
            continue
        for dirpath, dirnames, filenames in os.walk(src_dir):
            dirnames[:] = sorted(d for d in dirnames if d != '__pycache__')
            for name in sorted(filenames):
                if name.endswith(EXCLUDE_SUFFIXES):
                    continue
                src = os.path.join(dirpath, name)
                rel = _rel(panda_root, src)
                dst = os.path.join(out_dir, rel.replace('/', os.sep))
                if _copy_if_changed(src, dst, stats) and verbose:
                    print('  + %s' % rel)
                kept.add(rel)

    panda_etc = os.path.join(panda_root, 'etc')
    if os.path.isdir(panda_etc):
        for name in sorted(os.listdir(panda_etc)):
            src = os.path.join(panda_etc, name)
            if not os.path.isfile(src):
                continue
            rel = 'panda_etc/%s' % name
            _copy_if_changed(src, os.path.join(out_dir, 'panda_etc', name), stats)
            kept.add(rel)

    return stats, kept


def _handles_import_error(handler):
    """True if an ``except`` clause would swallow a failed import."""
    exc = handler.type
    if exc is None:
        return True  # bare except
    names = []
    if isinstance(exc, ast.Tuple):
        names = [e.id for e in exc.elts if isinstance(e, ast.Name)]
    elif isinstance(exc, ast.Name):
        names = [exc.id]
    elif isinstance(exc, ast.Attribute):
        names = [exc.attr]
    return any(name in ('ImportError', 'ModuleNotFoundError', 'Exception',
                        'BaseException') for name in names)


class _ImportScanner(ast.NodeVisitor):
    """Collect imports, recording whether each one is certain to execute.

    A module-level ``import`` runs the moment the file is imported, so a missing
    target is a guaranteed crash.  An import inside a function body, or inside a
    ``try`` that catches ImportError, may never run -- ``otp.switchboard`` in
    this codebase is exactly that: referenced from a method behind a runtime
    flag, and absent from the tree for as long as the repo has existed.  Treating
    both cases as fatal would mean no build ever passes, so they are separated.
    """

    def __init__(self):
        self.found = []  # (module_or_None, level, conditional)
        self._in_function = 0
        self._guarded = 0
        self._branch = 0

    def visit_FunctionDef(self, node):
        self._in_function += 1
        self.generic_visit(node)
        self._in_function -= 1

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_If(self, node):
        # A module-level ``if ConfigVariableBool(...)`` guard is every bit as
        # conditional as an import inside a method -- the condition cannot be
        # evaluated here, so the import cannot be assumed to run.
        self._branch += 1
        self.generic_visit(node)
        self._branch -= 1

    visit_While = visit_If

    def visit_Try(self, node):
        guarded = any(_handles_import_error(h) for h in node.handlers)
        if guarded:
            self._guarded += 1
        for stmt in node.body:
            self.visit(stmt)
        if guarded:
            self._guarded -= 1
        for handler in node.handlers:
            self.visit(handler)
        for stmt in list(node.orelse) + list(node.finalbody):
            self.visit(stmt)

    # Python 3.11+ names this TryStar; harmless to alias.
    visit_TryStar = visit_Try

    def _conditional(self):
        return bool(self._in_function or self._guarded or self._branch)

    def visit_Import(self, node):
        for alias in node.names:
            self.found.append((alias.name, 0, self._conditional(), []))

    def visit_ImportFrom(self, node):
        # The imported names matter as much as the module: in
        # ``from otp.uberdog import OtpAvatarManager`` the package resolving
        # proves nothing, because OtpAvatarManager is itself a module that may
        # have been stripped.
        names = [alias.name for alias in node.names if alias.name != '*']
        self.found.append((node.module, node.level or 0, self._conditional(),
                           names))


def verify_imports(out_dir, source_root=None):
    """Statically resolve every ``import`` in the staged tree.

    Returns ``(errors, warnings)``, each a sorted list of
    ``(importer, missing_module)``.  Errors are module-level imports that will
    fail the moment the file loads; warnings are conditional ones that might
    not.  This is the gate that makes ``--strip-server-code`` safe to use: if
    removing the AI modules broke a client import, it shows up here instead of
    in a player's crash log.

    Limits worth knowing: it does not follow imports inside the preserved
    ``.pyc`` battle modules (no source to parse), and it cannot see a module
    reached only through ``__import__`` or a string passed to importlib.  A
    smoke launch of the staged client remains the real proof.
    """
    out_dir = os.path.abspath(out_dir)
    local_roots = ('toontown', 'otp')

    available = set()
    for root in local_roots:
        root_dir = os.path.join(out_dir, root)
        if not os.path.isdir(root_dir):
            continue
        for dirpath, dirnames, filenames in os.walk(root_dir):
            dirnames[:] = [d for d in dirnames if d != '__pycache__']
            rel_dir = _rel(out_dir, dirpath)
            available.add(rel_dir.replace('/', '.'))
            for name in filenames:
                if name.endswith('.py'):
                    mod = '%s.%s' % (rel_dir.replace('/', '.'), name[:-3])
                    available.add(mod[:-9] if mod.endswith('.__init__') else mod)

    errors = []
    warnings = []
    for dirpath, dirnames, filenames in os.walk(out_dir):
        dirnames[:] = [d for d in dirnames if d != '__pycache__']
        rel_dir = _rel(out_dir, dirpath)
        if not any(rel_dir == r or rel_dir.startswith(r + '/')
                   for r in local_roots):
            continue
        package = rel_dir.replace('/', '.')
        for name in sorted(filenames):
            if not name.endswith('.py'):
                continue
            path = os.path.join(dirpath, name)
            importer = '%s/%s' % (rel_dir, name)
            try:
                with open(path, 'r', encoding='utf-8', errors='replace') as fh:
                    tree = ast.parse(fh.read(), filename=path)
            except SyntaxError as exc:
                errors.append((importer, 'SYNTAX ERROR: %s' % exc))
                continue

            scanner = _ImportScanner()
            scanner.visit(tree)
            for module, level, conditional, names in scanner.found:
                if level:
                    # Relative import: resolve against the containing package.
                    parts = package.split('.')
                    base = parts[:len(parts) - level + 1]
                    prefix = '.'.join(base)
                    target = '%s.%s' % (prefix, module) if module else prefix
                elif module:
                    target = module
                else:
                    continue
                if target.split('.')[0] not in local_roots:
                    continue

                if target in available or \
                        any(a.startswith(target + '.') for a in available):
                    # The package resolves. Now check the names taken from it:
                    # any that exist as modules in the source tree but not in
                    # the staged one were stripped, and importing them will
                    # fail at runtime even though the package itself is here.
                    if names and source_root:
                        for name in names:
                            sub = '%s.%s' % (target, name)
                            if sub in available:
                                continue
                            parts = sub.split('.')
                            in_source = (
                                os.path.isfile(os.path.join(
                                    source_root, *parts) + '.py') or
                                os.path.isfile(os.path.join(
                                    source_root, *parts, '__init__.py')))
                            if in_source:
                                (warnings if conditional else errors).append(
                                    (importer, sub))
                    continue

                (warnings if conditional else errors).append((importer, target))
    return sorted(set(errors)), sorted(set(warnings))


def restore_modules(source_root, out_dir, missing, kept, verbose=False):
    """Copy back the specific server-tree modules the client provably needs.

    ``--strip-server-code`` removes ``toontown/ai``, ``otp/uberdog`` and friends
    wholesale, but a dozen genuinely client-side modules live in those packages:
    ``toontown.ai.ToonBarrier``, ``toontown.ai.NewsManager``,
    ``otp.uberdog.RejectCode``, ``otp.uberdog.AccountDetailRecord``,
    ``otp.ai.GarbageLeakServerEventAggregator``.  Hard-coding that list would rot
    the first time a new client module imports from one of those packages, so
    instead the build strips everything and then calls this with whatever the
    import checker says is missing, looping until the tree resolves.

    Returns the list of restored paths.
    """
    restored = []
    for _importer, module in missing:
        if module.startswith('SYNTAX ERROR'):
            continue
        parts = module.split('.')
        candidates = ['/'.join(parts) + '.py', '/'.join(parts) + '/__init__.py']
        # Every parent package needs its __init__ for the import to resolve.
        for depth in range(1, len(parts)):
            candidates.append('/'.join(parts[:depth]) + '/__init__.py')
        for rel in candidates:
            src = os.path.join(source_root, rel.replace('/', os.sep))
            if not os.path.isfile(src):
                continue
            if rel in kept:
                continue
            dst = os.path.join(out_dir, rel.replace('/', os.sep))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
            kept.add(rel)
            restored.append(rel)
            if verbose:
                print('  ~ restored %s' % rel)
    return sorted(set(restored))


def write_build_metadata(out_dir, version, server_version, game_server,
                         launch_module):
    """Drop a ``client_build.json`` describing this build, plus a fallback .bat."""
    meta = {
        'version': version,
        'server_version': server_version,
        'game_server': game_server,
        'launch_module': launch_module,
        'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'python': 'python/ppython.exe',
    }
    path = os.path.join(out_dir, 'client_build.json')
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(meta, fh, indent=2, sort_keys=True)
        fh.write('\n')

    # A hand-runnable fallback for when someone needs to start the game without
    # the launcher (debugging a player's install, mainly).
    bat = os.path.join(out_dir, 'PlayToontown.bat')
    # Built by concatenation rather than %-formatting: batch's %~dp0 collides
    # with Python's format syntax, and the fix is easy to reintroduce as a bug.
    body = [
        '@echo off',
        'rem Fallback launch, bypassing the updater. Normally you',
        'rem should run ToontownLauncher.exe instead.',
        'setlocal',
        'cd /d "%~dp0"',
        'if not defined GAME_SERVER set "GAME_SERVER=' + (game_server or '') + '"',
        '"%~dp0python\\ppython.exe" -m ' + launch_module,
        'if errorlevel 1 pause',
    ]
    with open(bat, 'w', encoding='utf-8', newline='\r\n') as fh:
        fh.write('\n'.join(body) + '\n')

    # Accounts are pinned to the machine that made them, so "it says I'm on the
    # wrong computer" is a support question that will come up. This lets the
    # player read their own id off and send it, instead of the server owner
    # having to fish it out of a log.
    show_id = os.path.join(out_dir, 'ShowMachineId.bat')
    id_body = [
        '@echo off',
        'rem Prints the machine id this computer sends when you log in.',
        'rem Send it to the server owner if your account says it belongs to a',
        'rem different computer.',
        'setlocal',
        'cd /d "%~dp0"',
        '"%~dp0python\\ppython.exe" -c "from otp.login import HardwareId;'
        ' print(); print(\'Machine id:\', HardwareId.getHardwareId()); print()"',
        'pause',
    ]
    with open(show_id, 'w', encoding='utf-8', newline='\r\n') as fh:
        fh.write('\n'.join(id_body) + '\n')
    return meta, ['client_build.json', 'PlayToontown.bat', 'ShowMachineId.bat']


def default_panda_root(source_root):
    """Read PPYTHON_PATH to find the Panda3D install this repo runs on."""
    marker = os.path.join(source_root, 'PPYTHON_PATH')
    if os.path.isfile(marker):
        with open(marker, 'r') as fh:
            ppython = fh.read().strip()
        if ppython:
            # <root>/python/ppython.exe -> <root>
            return os.path.dirname(os.path.dirname(ppython))
    return None


def build(source_root, out_dir, version, game_server=None, server_version=None,
          strip_server_code=False, panda_root=None, skip_runtime=False,
          verbose=False, launch_module='toontown.launcher.QuickStartLauncher'):
    """Full staging run. Returns a summary dict."""
    source_root = os.path.abspath(source_root)
    started = time.time()

    print('Staging client from %s' % source_root)
    stats, kept = stage(source_root, out_dir, strip_server_code, verbose)
    print('  game files: %d copied, %d unchanged, %d server modules stripped'
          % (stats['copied'], stats['skipped'], stats['stripped']))

    added_config, withheld_config = include_referenced_config(
        source_root, out_dir, kept)
    if added_config:
        print('  config files referenced by client code: %s'
              % ', '.join(added_config))
    if withheld_config:
        print('  config files WITHHELD as server-only: %s'
              % ', '.join(withheld_config))

    dropped = write_client_config(source_root, out_dir, game_server,
                                 server_version)
    kept.add('etc/Configrc.prc')
    print('  Configrc.prc: %d server-only variables stripped' % len(dropped))

    runtime_stats = None
    if not skip_runtime:
        panda_root = panda_root or default_panda_root(source_root)
        if not panda_root:
            raise BuildError(
                'cannot locate the Panda3D runtime: pass --panda-root, or make '
                'sure PPYTHON_PATH exists in the repo root')
        print('Bundling Panda3D runtime from %s' % panda_root)
        runtime_stats, runtime_kept = bundle_runtime(panda_root, out_dir, verbose)
        kept |= runtime_kept
        print('  runtime: %d copied, %d unchanged'
              % (runtime_stats['copied'], runtime_stats['skipped']))

    meta, meta_files = write_build_metadata(
        out_dir, version, server_version, game_server, launch_module)
    kept.update(meta_files)

    # Prune before restoring, not after. Restored modules are by definition not
    # in `kept` when a rebuild starts (stage() stripped them), so pruning later
    # deletes exactly the files the restore loop just put back -- and because
    # the loop exits early on an already-clean tree, the second rebuild would
    # then fail with the imports the first one fixed.
    removed = prune_removed(out_dir, kept)
    if removed:
        print('  pruned %d stale file(s) from the staging tree' % len(removed))

    # Strip first, then pull back exactly what the client turns out to need.
    # Each restored module can drag in another, so iterate until it settles.
    restored = []
    if strip_server_code:
        for _round in range(6):
            errors, _warnings = verify_imports(out_dir, source_root)
            if not errors:
                break
            gained = restore_modules(source_root, out_dir, errors, kept, verbose)
            if not gained:
                break
            restored.extend(gained)
        if restored:
            print('  restored %d client-needed module(s) from the server tree'
                  % len(restored))
            for rel in restored[:12]:
                print('      %s' % rel)
            if len(restored) > 12:
                print('      ... and %d more' % (len(restored) - 12))

    errors, warnings = verify_imports(out_dir, source_root)
    if warnings:
        print('  import check: %d conditional import(s) unresolved '
              '(may never run):' % len(warnings))
        for importer, missing in warnings[:10]:
            print('      %-48s -> %s' % (importer, missing))
        if len(warnings) > 10:
            print('      ... and %d more' % (len(warnings) - 10))
    if errors:
        print('')
        print('IMPORT CHECK FAILED -- the staged client has module-level '
              'imports that are not in the bundle:')
        for importer, missing in errors[:40]:
            print('  %-52s needs  %s' % (importer, missing))
        if len(errors) > 40:
            print('  ... and %d more' % (len(errors) - 40))
        if strip_server_code:
            print('')
            print('This is what --strip-server-code removed. Either drop that '
                  'flag, or add the needed paths to STRIP_EXEMPT in '
                  'tools/client_dist/build_client.py and rebuild.')
        raise BuildError('%d unresolved import(s); refusing to publish a client '
                         'that will crash' % len(errors))
    print('  import check: OK')

    total_bytes = 0
    file_count = 0
    for dirpath, _dirnames, filenames in os.walk(out_dir):
        for name in filenames:
            file_count += 1
            total_bytes += os.path.getsize(os.path.join(dirpath, name))

    summary = {
        'out_dir': os.path.abspath(out_dir),
        'version': version,
        'files': file_count,
        'bytes': total_bytes,
        'stripped': stats['stripped'],
        'restored': restored,
        'dropped_prc': dropped,
        'removed': removed,
        'seconds': round(time.time() - started, 1),
        'metadata': meta,
    }
    print('')
    print('Client staged: %d files, %.1f MB, in %.1fs'
          % (file_count, total_bytes / (1024.0 * 1024.0), summary['seconds']))
    print('  -> %s' % summary['out_dir'])
    print('')
    print('Before publishing, smoke-test it once:')
    print('  %s' % os.path.join(summary['out_dir'], 'PlayToontown.bat'))
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='Stage a distributable Toontown client.')
    parser.add_argument('--source', default=os.getcwd(),
                        help='repository root (default: cwd)')
    parser.add_argument('--out', default='dist/client',
                        help='staging directory (default: dist/client)')
    parser.add_argument('--version', default=None,
                        help='client version string (default: date-based)')
    parser.add_argument('--game-server', default=None,
                        help='host:port players connect to, e.g. 1.2.3.4:7198')
    parser.add_argument('--server-version', default=None,
                        help="override server-version; must match astron's "
                             'ClientAgent version')
    parser.add_argument('--strip-server-code', action='store_true',
                        help='remove AI/UberDOG/bot modules (import-checked)')
    parser.add_argument('--panda-root', default=None,
                        help='Panda3D install to bundle (default: from PPYTHON_PATH)')
    parser.add_argument('--skip-runtime', action='store_true',
                        help='do not bundle Panda3D (much faster; not shippable)')
    parser.add_argument('--verbose', action='store_true')
    args = parser.parse_args(argv)

    version = args.version or time.strftime('%Y.%m.%d.%H%M', time.gmtime())
    try:
        build(args.source, args.out, version, args.game_server,
              args.server_version, args.strip_server_code, args.panda_root,
              args.skip_runtime, args.verbose)
    except BuildError as exc:
        print('')
        print('BUILD FAILED: %s' % exc, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
