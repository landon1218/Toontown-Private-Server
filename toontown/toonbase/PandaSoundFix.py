"""Runtime fix for a client crash in Panda3D's positional-sound helpers.

``SfxPlayer.setFinalVolume`` tests the ``node`` argument two different ways:

    if node:                            # False for an empty/removed NodePath
        finalVolume = self.getLocalizedVolume(...)
    ...
    if node is not None:                # True for an empty/removed NodePath
        finalVolume *= node.getNetAudioVolume()

A NodePath that has been removed (``NodePath::remove_node``) is *not* ``None``
but *is* empty, so it slips past the second test and ``getNetAudioVolume()``
trips the C++ assertion ``_error_type == ET_ok`` in ``nodePath.I``.  Under
``assert``-enabled builds that raises ``AssertionError`` out of the interval
loop, which kills the whole client.

``SoundInterval.privStep`` already guards against this case explicitly, but
``privInitialize`` (via ``playSfx``) and ``privFinalize`` do not.  That gap is
easy to hit in battle movies: sound tracks routinely outlive the node they are
attached to.  The cog death track is the common one -- all three of its sounds
use ``node=deathSuit``, while ``MovieUtil.removeDeathSuit`` calls
``Suit.cleanupLoseActor()``, which does ``loseActor.cleanup()`` and leaves that
very Actor as a removed NodePath.  Any pending sound then crashes the client.

Dropping the node reference once it is empty gives the behaviour the movie
wants anyway: the sound keeps playing to its natural end at its explicit
volume, just without distance attenuation, instead of taking the game down.

Patching ``setFinalVolume`` covers all three call sites at once.  We sanitize
the argument rather than reimplement the method so the fix stays correct across
Panda3D point releases.
"""

from direct.directnotify import DirectNotifyGlobal
from direct.showbase import SfxPlayer

notify = DirectNotifyGlobal.directNotify.newCategory('PandaSoundFix')

_PATCH_FLAG = '_toontownEmptyNodeGuard'


def _isUsableNode(node):
    """True if ``node`` can safely be queried for audio volume/distance."""
    if node is None:
        return False
    isEmpty = getattr(node, 'isEmpty', None)
    if isEmpty is None:
        # Not a NodePath; leave it alone and let Panda handle it as before.
        return True
    try:
        return not isEmpty()
    except Exception:
        # A NodePath in an error state (ET_removed/ET_fail) can raise here.
        return False


def applyPatch():
    """Idempotently install the empty-node guard on SfxPlayer."""
    original = SfxPlayer.SfxPlayer.setFinalVolume
    if getattr(original, _PATCH_FLAG, False):
        return

    def setFinalVolume(self, sfx, node, volume, listenerNode, cutoff=None):
        if not _isUsableNode(node):
            node = None
        if not _isUsableNode(listenerNode):
            listenerNode = None
        return original(self, sfx, node, volume, listenerNode, cutoff)

    setattr(setFinalVolume, _PATCH_FLAG, True)
    SfxPlayer.SfxPlayer.setFinalVolume = setFinalVolume
    notify.info('installed empty-NodePath guard on SfxPlayer.setFinalVolume')
