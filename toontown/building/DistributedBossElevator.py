from panda3d.core import *
from direct.distributed.ClockDelta import *
from direct.interval.IntervalGlobal import *
from .ElevatorConstants import *
from .ElevatorUtils import *
from . import DistributedElevator
from . import DistributedElevatorExt
from toontown.toonbase import ToontownGlobals
from direct.directnotify import DirectNotifyGlobal
from direct.fsm import ClassicFSM
from direct.fsm import State
from toontown.hood import ZoneUtil
from toontown.toonbase import TTLocalizer
from toontown.toontowngui import TTDialog
from toontown.coghq import CogDisguiseGlobals
from toontown.suit import SuitDNA

class DistributedBossElevator(DistributedElevatorExt.DistributedElevatorExt):

    def __init__(self, cr):
        DistributedElevatorExt.DistributedElevatorExt.__init__(self, cr)
        self.elevatorPoints = BigElevatorPoints
        self.openSfx = base.loader.loadSfx('phase_9/audio/sfx/CHQ_FACT_door_open_sliding.ogg')
        self.finalOpenSfx = base.loader.loadSfx('phase_9/audio/sfx/CHQ_FACT_door_open_final.ogg')
        self.closeSfx = base.loader.loadSfx('phase_9/audio/sfx/CHQ_FACT_door_open_sliding.ogg')
        self.finalCloseSfx = base.loader.loadSfx('phase_9/audio/sfx/CHQ_FACT_door_open_final.ogg')
        self.type = ELEVATOR_VP
        self.countdownTime = ElevatorData[self.type]['countdown']


    def __getDeptIndexForBossElevator(self):
        if self.type == ELEVATOR_BB:
            return ToontownGlobals.cogHQZoneId2deptIndex(ToontownGlobals.BossbotHQ)
        if self.type == ELEVATOR_CJ:
            return ToontownGlobals.cogHQZoneId2deptIndex(ToontownGlobals.LawbotHQ)
        if self.type == ELEVATOR_CFO:
            return ToontownGlobals.cogHQZoneId2deptIndex(ToontownGlobals.CashbotHQ)
        return ToontownGlobals.cogHQZoneId2deptIndex(ToontownGlobals.SellbotHQ)

    def __cleanupV2Prompt(self):
        if hasattr(self, 'v2Prompt') and self.v2Prompt:
            self.v2Prompt.cleanup()
            self.v2Prompt = None

    def __sendBossBoardRequest(self):
        self.__cleanupV2Prompt()
        self.sendUpdate('requestBoard', [])

    def __sendBoardingPartyBossBoardRequest(self):
        self.__cleanupV2Prompt()
        if hasattr(localAvatar, 'boardingParty') and localAvatar.boardingParty and localAvatar.boardingParty.getGroupLeader(localAvatar.doId) == localAvatar.doId:
            localAvatar.boardingParty.handleEnterElevator(self)

    def __sendConfirmedBossBoardRequest(self):
        if getattr(self, '_v2PromptBoardingParty', 0):
            self.__sendBoardingPartyBossBoardRequest()
        else:
            self.__sendBossBoardRequest()

    def __handleV2FirstPrompt(self):
        doneStatus = getattr(self.v2Prompt, 'doneStatus', 'cancel')
        self.__cleanupV2Prompt()
        if doneStatus != 'ok':
            return
        dept = self.__getDeptIndexForBossElevator()
        deptName = SuitDNA.suitDeptFullnames[SuitDNA.suitDepts[dept]]
        self.v2Prompt = TTDialog.TTGlobalDialog(
            doneEvent=self.uniqueName('confirmV2PromptDone'),
            message='Are you absolutely sure?\n\nIf you win this boss fight, your %s suit will be reset to a V2.0 Level 1 Cog. V2.0 suits use double merits, earn 5 more laff while climbing, and get 2x boss rewards. Once the V2.0 final suit reaches Level 15, it can keep climbing to Level 9999 without merits, with boss rewards scaling up to 4x every 100 levels.' % deptName,
            style=TTDialog.YesNo,
            text_wordwrap=18)
        self.acceptOnce(self.uniqueName('confirmV2PromptDone'), self.__handleV2ConfirmPrompt)

    def __handleV2ConfirmPrompt(self):
        doneStatus = getattr(self.v2Prompt, 'doneStatus', 'cancel')
        self.__cleanupV2Prompt()
        if doneStatus == 'ok':
            self.__sendConfirmedBossBoardRequest()

    def __showV2Prompt(self, boardingParty=0):
        self._v2PromptBoardingParty = boardingParty
        dept = self.__getDeptIndexForBossElevator()
        deptName = SuitDNA.suitDeptFullnames[SuitDNA.suitDepts[dept]]
        self.v2Prompt = TTDialog.TTGlobalDialog(
            doneEvent=self.uniqueName('v2PromptDone'),
            message='Your %s suit is maxed at Level 15.\n\nDo you want to fight this boss for your V2.0 promotion? Choosing No will cancel boarding and leave your current suit untouched.' % deptName,
            style=TTDialog.YesNo,
            text_wordwrap=18)
        self.acceptOnce(self.uniqueName('v2PromptDone'), self.__handleV2FirstPrompt)

    def handleEnterElevator(self):
        hasBoardingParty = hasattr(localAvatar, 'boardingParty') and localAvatar.boardingParty and localAvatar.boardingParty.getGroupLeader(localAvatar.doId)
        isBoardingPartyLeader = hasBoardingParty and localAvatar.boardingParty.getGroupLeader(localAvatar.doId) == localAvatar.doId
        if self.elevatorTripId and localAvatar.lastElevatorLeft == self.elevatorTripId:
            self.rejectBoard(base.localAvatar.doId, REJECT_SHUFFLE)
        elif base.localAvatar.hp > 0:
            dept = self.__getDeptIndexForBossElevator()
            if CogDisguiseGlobals.isEligibleForV2Promotion(base.localAvatar, dept):
                self.__showV2Prompt(boardingParty=1 if isBoardingPartyLeader else 0)
            elif isBoardingPartyLeader:
                localAvatar.boardingParty.handleEnterElevator(self)
            elif not hasBoardingParty:
                self.__sendBossBoardRequest()
        else:
            self.notify.warning('Tried to board elevator with hp: %d' % base.localAvatar.hp)

    def disable(self):
        self.__cleanupV2Prompt()
        DistributedElevatorExt.DistributedElevatorExt.disable(self)

    def generate(self):
        DistributedElevatorExt.DistributedElevatorExt.generate(self)

    def delete(self):
        self.elevatorModel.removeNode()
        del self.elevatorModel
        DistributedElevatorExt.DistributedElevatorExt.delete(self)

    def setupElevator(self):
        self.elevatorModel = loader.loadModel('phase_9/models/cogHQ/cogHQ_elevator')
        icon = self.elevatorModel.find('**/big_frame/')
        icon.hide()
        self.leftDoor = self.elevatorModel.find('**/left-door')
        self.rightDoor = self.elevatorModel.find('**/right-door')
        geom = base.cr.playGame.hood.loader.geom
        locator = geom.find('**/elevator_locator')
        self.elevatorModel.reparentTo(locator)
        self.elevatorModel.setH(180)
        DistributedElevator.DistributedElevator.setupElevator(self)

    def getElevatorModel(self):
        return self.elevatorModel

    def gotBldg(self, buildingList):
        return DistributedElevator.DistributedElevator.gotBldg(self, buildingList)

    def getZoneId(self):
        return 0

    def __doorsClosed(self, zoneId):
        pass

    def setBossOfficeZone(self, zoneId):
        if self.localToonOnBoard:
            hoodId = self.cr.playGame.hood.hoodId
            doneStatus = {'loader': 'cogHQLoader',
             'where': 'cogHQBossBattle',
             'how': 'movie',
             'zoneId': zoneId,
             'hoodId': hoodId}
            self.cr.playGame.getPlace().elevator.signalDone(doneStatus)

    def setBossOfficeZoneForce(self, zoneId):
        place = self.cr.playGame.getPlace()
        if place:
            place.fsm.request('elevator', [self, 1])
            hoodId = self.cr.playGame.hood.hoodId
            doneStatus = {'loader': 'cogHQLoader',
             'where': 'cogHQBossBattle',
             'how': 'movie',
             'zoneId': zoneId,
             'hoodId': hoodId}
            if hasattr(place, 'elevator') and place.elevator:
                place.elevator.signalDone(doneStatus)
            else:
                self.notify.warning("setMintInteriorZoneForce: Couldn't find playGame.getPlace().elevator, zoneId: %s" % zoneId)
        else:
            self.notify.warning("setBossOfficeZoneForce: Couldn't find playGame.getPlace(), zoneId: %s" % zoneId)

    def getDestName(self):
        return TTLocalizer.ElevatorSellBotBoss
