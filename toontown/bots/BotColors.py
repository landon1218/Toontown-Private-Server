"""Random SpeedChat colour selection for Toon Bots.

A toon's nametag name colour and chat-balloon frame colour are both driven by
its ``speedChatStyleIndex`` (see ``toontown.toon.Toon.__getNametagNameColor`` and
``DistributedToon.setSpeedChatStyleIndex``).  Giving each bot a random valid
index is all it takes to make the whole cast colourful.

The set of valid indices is the length of ``speedChatStyles`` in
``toontown/shtiker/OptionsPage.py``.  That module is client UI (it imports
DirectGui), so we must not import it on a headless AI.  Instead we read the file
and ``ast``-parse just the ``speedChatStyles`` literal -- the same no-import
pattern the ToonTask editor uses on Quests.py.
"""

import ast
import os

from toontown.bots.BotLog import getBotLog

# Matches the ten entries (2000..2009) in OptionsPage.speedChatStyles today; used
# only if the file cannot be read/parsed for some reason.
_FALLBACK_STYLE_COUNT = 10

_styleCount = None


def _optionsPagePath():
    """Locate OptionsPage.py via the package path (cwd-independent)."""
    try:
        import toontown.shtiker as shtikerPkg
        base = list(shtikerPkg.__path__)[0]
        return os.path.join(base, 'OptionsPage.py')
    except Exception:
        # Last-ditch relative guess from the repo root.
        return os.path.join('toontown', 'shtiker', 'OptionsPage.py')


def _parseStyleCount():
    """Number of entries in OptionsPage.speedChatStyles, without importing it."""
    path = _optionsPagePath()
    try:
        with open(path, 'r', encoding='utf-8', errors='replace') as f:
            tree = ast.parse(f.read(), filename=path)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Assign):
                continue
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == 'speedChatStyles':
                    if isinstance(node.value, (ast.Tuple, ast.List)):
                        count = len(node.value.elts)
                        if count > 0:
                            return count
    except Exception as e:
        getBotLog().warning('COLORS', 'Could not parse speedChatStyles from %s: '
                            '%s; using fallback count %s'
                            % (path, e, _FALLBACK_STYLE_COUNT))
    return _FALLBACK_STYLE_COUNT


def numSpeedChatStyles():
    global _styleCount
    if _styleCount is None:
        _styleCount = _parseStyleCount()
    return _styleCount


def randomSpeedChatStyleIndex(rng):
    """A random valid SpeedChat style index (nametag + chat balloon colour)."""
    return rng.randrange(numSpeedChatStyles())
