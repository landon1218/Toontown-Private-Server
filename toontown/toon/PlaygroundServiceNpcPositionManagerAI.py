"""Synchronizes persistent playground service-NPC positions in each district."""

import json

from direct.directnotify import DirectNotifyGlobal
from direct.task import Task
from otp.ai.AIBaseGlobal import *

from toontown.toon import GloveShopGlobals
from toontown.toon import PlaygroundServiceNpcPositions
from toontown.toon import TeleporterGlobals


class PlaygroundServiceNpcPositionManagerAI:
    notify = DirectNotifyGlobal.directNotify.newCategory(
        'PlaygroundServiceNpcPositionManagerAI')
    POLL_SECONDS = 2.0

    def __init__(self, air):
        self.air = air
        self.serializedOverrides = None
        self.lastReadError = None
        districtName = getattr(air, 'districtName', 'district').replace(' ', '-')
        self.pollTaskName = 'playgroundServiceNpcPositionPoll-%s' % districtName

    def start(self):
        self.refreshFromDisk(force=True)
        taskMgr.remove(self.pollTaskName)
        taskMgr.doMethodLater(self.POLL_SECONDS, self._poll, self.pollTaskName)

    def stop(self):
        taskMgr.remove(self.pollTaskName)

    def _poll(self, task):
        self.refreshFromDisk()
        return Task.again

    def refreshFromDisk(self, force=False):
        try:
            overrides = PlaygroundServiceNpcPositions.loadOverrides()
        except Exception as error:
            errorText = str(error)
            if errorText != self.lastReadError:
                self.notify.warning(
                    'Could not read playground service NPC positions from %s: %s' %
                    (PlaygroundServiceNpcPositions.CONFIG_PATH, errorText))
                self.lastReadError = errorText
            return False

        self.lastReadError = None
        serialized = json.dumps(overrides, sort_keys=True, separators=(',', ':'))
        if not force and serialized == self.serializedOverrides:
            return False

        self.serializedOverrides = serialized
        self._applyAllPositions()
        return True

    def _getServiceInfo(self, service):
        if service == PlaygroundServiceNpcPositions.SERVICE_MITTS:
            return (GloveShopGlobals.GLOVE_SHOP_NPC_IDS,
                    GloveShopGlobals.GLOVE_SHOP_POSITIONS)
        if service == PlaygroundServiceNpcPositions.SERVICE_TELEPORTER:
            return (TeleporterGlobals.TELEPORTER_NPC_IDS,
                    TeleporterGlobals.TELEPORTER_POSITIONS)
        return ({}, {})

    def _findNpc(self, npcId, zoneId=None):
        fallback = None
        for distributedObject in list(self.air.doId2do.values()):
            try:
                objectNpcId = int(getattr(distributedObject, 'npcId', -1))
            except (TypeError, ValueError):
                continue
            if objectNpcId != int(npcId):
                continue
            if zoneId is not None:
                try:
                    if int(getattr(distributedObject, 'zoneId', -1)) == int(zoneId):
                        return distributedObject
                except (TypeError, ValueError):
                    pass
            fallback = distributedObject
        return fallback

    @staticmethod
    def _broadcastSpot(npc, spot):
        if hasattr(npc, 'b_setSpot'):
            npc.b_setSpot(*spot)
        else:
            npc.setSpot(*spot)
            npc.sendUpdate('setSpot', list(spot))

    def _applyAllPositions(self):
        for service in PlaygroundServiceNpcPositions.SERVICES:
            npcIds, defaultPositions = self._getServiceInfo(service)
            for hoodId, npcId in npcIds.items():
                npc = self._findNpc(npcId)
                if npc is None:
                    continue
                spot = PlaygroundServiceNpcPositions.getSpot(
                    service, hoodId, defaultPositions.get(hoodId))
                if spot is None:
                    continue
                try:
                    currentSpot = tuple(npc.getSpot())
                except Exception:
                    currentSpot = None
                if currentSpot != tuple(spot):
                    try:
                        self._broadcastSpot(npc, spot)
                    except Exception as error:
                        self.notify.warning(
                            'Could not update playground service NPC %s: %s' %
                            (npcId, error))

    def moveNpcTo(self, service, hoodId, zoneId, spot):
        npcIds, unusedDefaults = self._getServiceInfo(service)
        npcId = npcIds.get(int(hoodId))
        if npcId is None:
            return None, 'That NPC is not available in this playground.'

        npc = self._findNpc(npcId, zoneId)
        if npc is None:
            return None, 'The NPC is not currently generated in this playground.'
        if getattr(npc, 'busy', 0):
            return None, 'That NPC is serving a Toon right now. Try again after the interaction ends.'

        try:
            normalized = PlaygroundServiceNpcPositions.saveSpot(service, hoodId, spot)
        except Exception as error:
            self.notify.warning('Could not save playground service NPC position: %s' % error)
            return None, 'The new position could not be saved. Check the AI log for details.'

        try:
            self._broadcastSpot(npc, normalized)
        except Exception as error:
            self.notify.warning('Saved NPC position but could not broadcast it: %s' % error)
            return normalized, ('The position was saved, but the live NPC could not be moved. '
                                'Restart the district and check the AI log.')
        # Mark this exact file state as applied so the local poll does not send
        # the same update again; other districts will pick it up on their polls.
        try:
            overrides = PlaygroundServiceNpcPositions.loadOverrides()
            self.serializedOverrides = json.dumps(
                overrides, sort_keys=True, separators=(',', ':'))
        except Exception:
            self.serializedOverrides = None
        return normalized, None
