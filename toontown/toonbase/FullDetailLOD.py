"""Globally keep every rendered model on its highest available LOD.

Open Toontown's original LOD ranges were chosen for much older hardware.  The
client now deliberately renders the highest-detail child of every LODNode.
For Toons this is the 1000 model; a few classic characters use 1200 or 1500
as their highest authored tier, so selecting by switch metadata is safer than
hard-coding a model name.
"""

from direct.actor import Actor
from panda3d.core import ConfigVariableBool, LODNode, NodePath


_installed = False
_originalAddLOD = None
_originalSetLODNode = None
_originalUseLOD = None


def isEnabled():
    return ConfigVariableBool('force-full-detail-lod', True).value


def _asNodePaths(value):
    if value is None:
        return ()
    if isinstance(value, NodePath):
        return (value,)
    if isinstance(value, (list, tuple)):
        paths = []
        for item in value:
            paths.extend(_asNodePaths(item))
        return tuple(paths)
    return ()


def _forceLODNode(node):
    if not isinstance(node, LODNode):
        return False
    if node.getNumSwitches() <= 0:
        return False
    highest = node.getHighestSwitch()
    if highest < 0:
        return False
    node.forceSwitch(highest)
    return True


def forceHighestDetail(value):
    """Force every LODNode at or below ``value`` to its highest-detail child."""
    if not isEnabled():
        return 0
    forced = 0
    if isinstance(value, LODNode):
        return 1 if _forceLODNode(value) else 0
    for root in _asNodePaths(value):
        try:
            if _forceLODNode(root.node()):
                forced += 1
        except Exception:
            pass
        try:
            lod_paths = root.findAllMatches('**/+LODNode')
        except Exception:
            lod_paths = ()
        for lod_path in lod_paths:
            try:
                if _forceLODNode(lod_path.node()):
                    forced += 1
            except Exception:
                pass
    return forced


def _forceActorHighestDetail(actor):
    try:
        lod_node = actor.getLODNode()
    except Exception:
        return False
    if not isEnabled():
        return False
    return _forceLODNode(lod_node)


def _fullDetailAddLOD(self, *args, **kwargs):
    result = _originalAddLOD(self, *args, **kwargs)
    _forceActorHighestDetail(self)
    return result


def _fullDetailSetLODNode(self, *args, **kwargs):
    result = _originalSetLODNode(self, *args, **kwargs)
    _forceActorHighestDetail(self)
    return result


def _fullDetailUseLOD(self, lodName):
    if isEnabled() and _forceActorHighestDetail(self):
        return None
    return _originalUseLOD(self, lodName)


def install(base=None):
    """Install the Actor policy once and upgrade any already-loaded scene LODs."""
    global _installed
    global _originalAddLOD
    global _originalSetLODNode
    global _originalUseLOD

    if not isEnabled():
        return False
    if not _installed:
        _originalAddLOD = Actor.Actor.addLOD
        _originalSetLODNode = Actor.Actor.setLODNode
        _originalUseLOD = Actor.Actor.useLOD
        Actor.Actor.addLOD = _fullDetailAddLOD
        Actor.Actor.setLODNode = _fullDetailSetLODNode
        Actor.Actor.useLOD = _fullDetailUseLOD
        _installed = True

    if base is not None:
        roots = []
        for name in ('render', 'render2d', 'aspect2d', 'pixel2d'):
            root = getattr(base, name, None)
            if root is not None:
                roots.append(root)
        forceHighestDetail(roots)
    return True
