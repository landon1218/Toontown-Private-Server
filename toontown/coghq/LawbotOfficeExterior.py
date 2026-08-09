from direct.directnotify import DirectNotifyGlobal
from direct.fsm import ClassicFSM
from direct.fsm import State
from toontown.toonbase import ToontownGlobals
from toontown.building import Elevator
from panda3d.core import *
from . import FactoryExterior
from toontown.battle import BattlePlace

class LawbotOfficeExterior(FactoryExterior.FactoryExterior):
    notify = DirectNotifyGlobal.directNotify.newCategory('LawbotOfficeExterior')

    def enterTeleportIn(self, requestStatus):
        # FactoryExterior hard-codes the *Sellbot* factory courtyard spot, which
        # has no floor under it in LB_DA_Lobby -- arriving there drops the Toon
        # out of the world.  This is just inside door_origin_0, the doorway back
        # to the Lawbot courtyard, facing the elevators.
        base.localAvatar.setPosHpr(105.9, -246.9, 31.89, 0, 0, 0)
        BattlePlace.BattlePlace.enterTeleportIn(self, requestStatus)

    def enterWalk(self, teleportIn = 0):
        FactoryExterior.FactoryExterior.enterWalk(self, teleportIn)
        self.ignore('teleportQuery')
        base.localAvatar.setTeleportAvailable(0)
