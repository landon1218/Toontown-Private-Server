"""Headless playground collision geometry shared by AI-controlled toons."""

import builtins
import re
import weakref

from panda3d.core import CSDefault, NodePath
from panda3d.toontown import DNAStorage, loadDNAFile

from direct.task import Task
from direct.task.TaskManagerGlobal import taskMgr
from otp.ai.AIZoneData import AIZoneData
from otp.otpbase import OTPGlobals
from toontown.bots.BotSuitObstacles import SuitObstacleField
from toontown.hood import ZoneUtil
from toontown.toonbase import ToontownGlobals


# These are the same storage/final DNA files loaded by each client hood and
# safe-zone loader.  A custom bot zone can override them with
# ``collisionStorage`` and ``collisionDna`` in bot_waypoints.json.
SAFE_ZONE_DNA = {
    ToontownGlobals.DonaldsDock: (
        ('phase_4/dna/storage.dna',
         'phase_6/dna/storage_DD.dna',
         'phase_6/dna/storage_DD_sz.dna'),
        'phase_6/dna/donalds_dock_sz.dna'),
    ToontownGlobals.ToontownCentral: (
        ('phase_4/dna/storage.dna',
         'phase_4/dna/storage_TT.dna',
         'phase_4/dna/storage_TT_sz.dna'),
        'phase_4/dna/toontown_central_sz.dna'),
    ToontownGlobals.TheBrrrgh: (
        ('phase_4/dna/storage.dna',
         'phase_8/dna/storage_BR.dna',
         'phase_8/dna/storage_BR_sz.dna'),
        'phase_8/dna/the_burrrgh_sz.dna'),
    ToontownGlobals.MinniesMelodyland: (
        ('phase_4/dna/storage.dna',
         'phase_6/dna/storage_MM.dna',
         'phase_6/dna/storage_MM_sz.dna'),
        'phase_6/dna/minnies_melody_land_sz.dna'),
    ToontownGlobals.DaisyGardens: (
        ('phase_4/dna/storage.dna',
         'phase_8/dna/storage_DG.dna',
         'phase_8/dna/storage_DG_sz.dna'),
        'phase_8/dna/daisys_garden_sz.dna'),
    ToontownGlobals.OutdoorZone: (
        ('phase_4/dna/storage.dna',
         'phase_6/dna/storage_OZ.dna',
         'phase_6/dna/storage_OZ_sz.dna'),
        'phase_6/dna/outdoor_zone_sz.dna'),
    ToontownGlobals.GoofySpeedway: (
        ('phase_4/dna/storage.dna',
         'phase_6/dna/storage_GS.dna',
         'phase_6/dna/storage_GS_sz.dna'),
        'phase_6/dna/goofy_speedway_sz.dna'),
    ToontownGlobals.DonaldsDreamland: (
        ('phase_4/dna/storage.dna',
         'phase_8/dna/storage_DL.dna',
         'phase_8/dna/storage_DL_sz.dna'),
        'phase_8/dna/donalds_dreamland_sz.dna'),
}

# Per-hood street ("town") storage DNA, matching each town loader's
# ``townStorageDNAFile``.  Streets also share ``phase_5/dna/storage_town.dna``.
# The street scene DNA itself (e.g. ``phase_5/dna/toontown_central_2100.dna``)
# comes from ``air.genDNAFileName(branchZone)``.
STREET_TOWN_STORAGE = {
    ToontownGlobals.ToontownCentral: 'phase_5/dna/storage_TT_town.dna',
    ToontownGlobals.DonaldsDock: 'phase_6/dna/storage_DD_town.dna',
    ToontownGlobals.MinniesMelodyland: 'phase_6/dna/storage_MM_town.dna',
    ToontownGlobals.DaisyGardens: 'phase_8/dna/storage_DG_town.dna',
    ToontownGlobals.TheBrrrgh: 'phase_8/dna/storage_BR_town.dna',
    ToontownGlobals.DonaldsDreamland: 'phase_8/dna/storage_DL_town.dna',
}
SHARED_STREET_STORAGE = 'phase_5/dna/storage_town.dna'


def collisionZoneFor(zoneId, zoneConfig):
    """Return the zone whose render owns the collision scene for ``zoneId``.

    Panda resolves a collision only when the moving collider and the geometry
    it hits share one scene graph, and every AI zone gets its own isolated
    ``render-<parent>-<zone>`` from AIZoneData.  A street branch is split across
    many visgroup zones, so keying a world on the toon's own zone would load a
    separate full copy of the same street for each of them -- roughly 5,400
    nodes and the better part of a second of blocking load, repeated per
    visgroup.  Streets therefore collapse onto their branch zone: one scene per
    street, shared by every bot walking it, which is also what lets a bot cross
    from one visgroup zone into the next without rebuilding its walker.

    Playgrounds and configured interiors already load exactly one scene for the
    zone the bot stands in, so they key on themselves.
    """
    if zoneConfig.get('collisionModel') or zoneConfig.get('collisionDna'):
        return zoneId
    try:
        # A positive test, not "everything that is not a playground": a
        # dynamic zone id can land on a street-looking suffix by arithmetic
        # accident (61234 % 1000 -> 234), and collapsing an estate onto a
        # nonexistent branch would ask for street DNA that cannot exist.
        isStreet = (not ZoneUtil.isDynamicZone(zoneId) and
                    ZoneUtil.getWhereName(zoneId, True) == 'street')
    except Exception:
        isStreet = False
    if isStreet:
        return ZoneUtil.getBranchZone(zoneId)
    return zoneId


class BotCollisionWorld:
    """Loads one collision scene and ordered traversers for a bot zone."""

    WALL_TRAV_NAME = 'bot-walls'
    FLOOR_TRAV_NAME = 'bot-floors'

    def __init__(self, air, parentId, zoneId, zoneConfig, log):
        self.air = air
        self.parentId = parentId
        self.zoneId = zoneId
        self.log = log
        self.zoneData = AIZoneData(air, parentId, zoneId)
        self.render = self.zoneData.getRender()
        self.storage = DNAStorage()
        self.geom = None
        self.wallTrav = None
        self.floorTrav = None
        # Compatibility alias for diagnostics that expect one primary cTrav.
        self.collTrav = None
        self.taskName = 'botCollisions-%s-%s' % (parentId, zoneId)
        self.taskStarted = False
        # Solid Cogs, for street branches only; playgrounds and interiors have
        # no suit planner and never build one.
        self.suitObstacles = None
        self.__tunnelOrigins = None
        # Weak, so a brain dropping its walker is enough to make this zone
        # collectable; the world never keeps a departed bot's walker alive.
        self.walkers = weakref.WeakSet()

        try:
            modelPath = zoneConfig.get('collisionModel')
            if modelPath:
                # Building interiors are ordinary BAM models rather than DNA,
                # but their floor, ramp, counter, and wall CollisionNodes use
                # the same masks as the playground.  Loading that model here
                # lets an interior bot use the real GravityWalker-style floor
                # following instead of linearly floating from door Z to NPC Z.
                self.geom = builtins.loader.loadModel(modelPath)
                if self.geom is None or self.geom.isEmpty():
                    raise RuntimeError('could not load collision model: %s' %
                                       modelPath)
                source = modelPath
            else:
                storageFiles, dnaFile = self.__getDnaFiles(zoneConfig)
                for storageFile in storageFiles:
                    # Storage DNA populates DNAStorage and normally returns no node.
                    loadDNAFile(self.storage, storageFile, CSDefault, 0)

                node = loadDNAFile(self.storage, dnaFile, CSDefault, 0)
                if node is None:
                    raise RuntimeError('collision DNA did not produce a scene: %s' % dnaFile)

                if node.getNumParents() == 1:
                    self.geom = NodePath(node.getParent(0))
                else:
                    self.geom = NodePath(node)
                source = dnaFile
            self.geom.setName('botCollisionGeom-%s' % zoneId)
            self.geom.reparentTo(self.render)

            collisionCount = self.geom.findAllMatches('**/+CollisionNode').getNumPaths()
            if collisionCount == 0:
                # ``source`` covers both branches; ``dnaFile`` is unset for the
                # BAM interior path and would mask this error with a NameError.
                raise RuntimeError('collision scene contains no CollisionNodes: %s' % source)

            # Match GravityWalker ordering: swept wall pushing first, then an
            # unswept floor/gravity pass against the corrected position.
            self.wallTrav = self.zoneData.getCollTrav(self.WALL_TRAV_NAME)
            self.floorTrav = self.zoneData.getCollTrav(self.FLOOR_TRAV_NAME)
            self.zoneData.setRespectPrevTransform(
                1, cTravName=self.WALL_TRAV_NAME)
            self.zoneData.setRespectPrevTransform(
                0, cTravName=self.FLOOR_TRAV_NAME)
            self.collTrav = self.wallTrav
            # Street Cogs are solid, exactly as they are on the client.  The
            # world zone for a street is already its branch zone, which is also
            # how suit planners are keyed, so this is the planner that owns
            # every Cog walking the scene just loaded.
            if self.zoneId in self.air.suitPlanners:
                self.suitObstacles = SuitObstacleField(
                    self.air, self.zoneId, self.render, self.log)
            # Collision traversal is started lazily when the first live walker
            # enters this world.  Keeping a task running while a cached zone is
            # empty is extremely expensive: bots visit many streets/interiors,
            # and each abandoned world used to traverse its entire DNA scene
            # twice per AI frame for the full cache grace period.
        except Exception:
            if self.geom is not None:
                self.geom.removeNode()
            if self.taskStarted:
                taskMgr.remove(self.taskName)
            if self.wallTrav is not None:
                self.zoneData.removeCollTrav(self.WALL_TRAV_NAME)
            if self.floorTrav is not None:
                self.zoneData.removeCollTrav(self.FLOOR_TRAV_NAME)
            self.zoneData.destroy()
            raise

        self.log.info('WORLD', 'Loaded %s collision node(s) for bot zone %s '
                      'from %s.' % (collisionCount, zoneId, source))

    def __startTraversalTask(self):
        if self.taskStarted or self.zoneData is None:
            return
        taskMgr.remove(self.taskName)
        taskMgr.add(self.__traverse, self.taskName,
                    priority=OTPGlobals.AICollisionPriority)
        self.taskStarted = True

    def __traverse(self, task):
        # A walker can be destroyed by its brain earlier in this same frame.
        # Stop immediately instead of burning collision time until the manager's
        # three-minute geometry-cache sweep eventually destroys the world.
        if self.activeWalkerCount() == 0:
            self.taskStarted = False
            if self.suitObstacles is not None:
                # No bots here means no one to collide with the Cogs; drop the
                # proxies rather than leave them in a scene nobody traverses.
                self.suitObstacles.clear()
            return Task.done
        if self.suitObstacles is not None:
            # Before the traversal, never after: the pusher must resolve against
            # where the Cogs are this frame.
            self.suitObstacles.update()
        self.wallTrav.traverse(self.render)
        self.floorTrav.traverse(self.render)
        return Task.cont

    def __getDnaFiles(self, zoneConfig):
        storageFiles = zoneConfig.get('collisionStorage')
        dnaFile = zoneConfig.get('collisionDna')
        if storageFiles is not None or dnaFile is not None:
            if not isinstance(storageFiles, list) or not storageFiles or not dnaFile:
                raise ValueError('collisionStorage must be a non-empty list and '
                                 'collisionDna must be set for bot zone %s' % self.zoneId)
            return tuple(storageFiles), dnaFile

        files = SAFE_ZONE_DNA.get(self.zoneId)
        if files is not None:
            return files

        # Not a playground: treat the zone as a street branch and build the
        # street collision scene the same way the client town loader does.
        if not ZoneUtil.isPlayground(self.zoneId):
            return self.__getStreetDnaFiles()

        raise ValueError('no collision DNA configured for bot zone %s' % self.zoneId)

    def __getStreetDnaFiles(self):
        """Storage + scene DNA for a street branch (mirrors TownLoader.createHood)."""
        hoodId = ZoneUtil.getCanonicalHoodId(self.zoneId)
        szEntry = SAFE_ZONE_DNA.get(hoodId)
        # Base storage.dna + this hood's storage_<HOOD>.dna (first two entries of
        # the playground storage tuple); the third (_sz) is playground-only.
        if szEntry is not None:
            storageFiles = list(szEntry[0][:2])
        else:
            storageFiles = ['phase_4/dna/storage.dna']
        storageFiles.append(SHARED_STREET_STORAGE)
        townStorage = STREET_TOWN_STORAGE.get(hoodId)
        if townStorage:
            storageFiles.append(townStorage)

        branchZone = ZoneUtil.getCanonicalBranchZone(self.zoneId)
        dnaFile = self.air.genDNAFileName(branchZone)
        if not dnaFile:
            raise ValueError('no street DNA for bot zone %s (hood %s)' %
                             (self.zoneId, hoodId))
        return tuple(storageFiles), dnaFile

    # Matches HoodMgr.addLinkTunnelName: linktunnel_<hoodAbbrev>_<zone>_DNARoot.
    TUNNEL_RE = re.compile(r'^linktunnel_\w+?_(\d+)_DNARoot$')

    def tunnelOrigins(self):
        """``{destinationZone: (x, y, z, h)}`` for every tunnel in this scene.

        Read straight out of the DNA this world already loaded, from the same
        ``tunnel_origin`` node the client builds its ``toph_*`` placeholders
        from, so a bot's tunnel movie is played in exactly the frame a player's
        would be.  Built once and cached; a scene has a handful of tunnels.
        """
        if self.__tunnelOrigins is not None:
            return self.__tunnelOrigins
        origins = {}
        if self.geom is not None:
            for np in self.geom.findAllMatches('**/linktunnel_*'):
                match = self.TUNNEL_RE.match(np.getName())
                if not match:
                    continue
                origin = np.find('**/tunnel_origin')
                if origin.isEmpty():
                    continue
                pos = origin.getPos(self.render)
                origins[int(match.group(1))] = (pos[0], pos[1], pos[2],
                                                origin.getHpr(self.render)[0])
        self.__tunnelOrigins = origins
        return origins

    def makeWalker(self, toon):
        from toontown.bots.BotWalker import BotWalker
        walker = BotWalker(toon, self.wallTrav, self.floorTrav, self.render)
        self.walkers.add(walker)
        self.__startTraversalTask()
        return walker

    def activeWalkerCount(self):
        """How many walkers built here are still driving a bot."""
        return sum(1 for walker in self.walkers if not walker.destroyed)

    def destroy(self):
        if self.zoneData is None:
            return
        if self.taskStarted:
            taskMgr.remove(self.taskName)
            self.taskStarted = False
        if self.suitObstacles is not None:
            self.suitObstacles.destroy()
            self.suitObstacles = None
        self.zoneData.removeCollTrav(self.WALL_TRAV_NAME)
        self.zoneData.removeCollTrav(self.FLOOR_TRAV_NAME)
        if self.geom is not None:
            self.geom.removeNode()
            self.geom = None
        self.zoneData.destroy()
        self.zoneData = None
        self.storage = None
        self.render = None
        self.wallTrav = None
        self.floorTrav = None
        self.collTrav = None
        self.air = None
