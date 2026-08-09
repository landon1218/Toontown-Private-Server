from panda3d.core import ConfigVariableBool

from direct.directnotify import DirectNotifyGlobal
from direct.distributed.AstronInternalRepository import AstronInternalRepository
from direct.distributed.PyDatagram import *
from direct.distributed.MsgTypes import *
from direct.showbase.PythonUtil import makeList


# TODO: Remove Astron dependence.

class OTPInternalRepository(AstronInternalRepository):
    notify = DirectNotifyGlobal.directNotify.newCategory('OTPInternalRepository')
    dbId = 4003

    def __init__(self, baseChannel, serverId, dcFileNames, dcSuffix, connectMethod, threadedNet):
        # avId -> set of doIds we have declared to that avatar's ClientAgent.
        # See declareObjectToAvatar().  Set up before connecting so it exists
        # for anything that runs off the connection itself.
        self._declaredObjects = {}
        AstronInternalRepository.__init__(self, baseChannel, serverId=serverId, dcFileNames=dcFileNames,
                                          dcSuffix=dcSuffix, connectMethod=connectMethod, threadedNet=threadedNet)

    def handleConnected(self):
        AstronInternalRepository.handleConnected(self)

    def getAccountIdFromSender(self):
        return (self.getMsgSender() >> 32) & 0xFFFFFFFF

    def getAvatarIdFromSender(self):
        return self.getMsgSender() & 0xFFFFFFFF

    def sendSetZone(self, distObj, zoneId):
        distObj.setLocation(distObj.parentId, zoneId)
        self.sendSetLocation(distObj, distObj.parentId, zoneId)

    def setAllowClientSend(self, avId, distObj, fieldNameList=[]):
        dg = PyDatagram()
        dg.addServerHeader(distObj.GetPuppetConnectionChannel(avId), self.ourChannel, CLIENTAGENT_SET_FIELDS_SENDABLE)
        fieldIds = []
        for fieldName in fieldNameList:
            field = distObj.dclass.getFieldByName(fieldName)
            if field:
                fieldIds.append(field.getNumber())

        dg.addUint32(distObj.getDoId())
        dg.addUint16(len(fieldIds))
        for fieldId in fieldIds:
            dg.addUint16(fieldId)

        self.send(dg)

    def getPuppetConnectionChannel(self, avId):
        # Same channel DistributedObjectAI.GetPuppetConnectionChannel builds;
        # duplicated here because undeclaring needs the channel after the
        # object it refers to may already be gone.
        if ConfigVariableBool('astron-support', True):
            return avId + (1001 << 32)
        return avId + (1 << 32)

    def declareObjectToAvatar(self, avId, distObj):
        """Let ``avId``'s client address ``distObj`` without seeing it.

        Astron accepts a client field update only for an object in that
        client's own interest; anything else is a hard disconnect
        (CLIENT_DISCONNECT_MISSING_OBJECT, error 117 -- the client is kicked,
        the update is not merely dropped).  That is fatal for the classic
        friends-list traffic, which is addressed straight at another avatar's
        object: whisper, SpeedChat whisper, the teleport handshake and battle
        SOS all reach a friend who is by definition usually standing in some
        other zone.

        Declaring adds the object to the ClientAgent's sendable set without
        making it visible, so those `clsend` fields route normally while the
        client still receives nothing it has no interest in.

        Repeat declarations are suppressed -- Astron logs a warning for those.
        """
        if not avId or distObj is None:
            return False
        doId = distObj.getDoId()
        if not doId:
            return False
        declared = self._declaredObjects.setdefault(avId, set())
        if doId in declared:
            return True
        dg = PyDatagram()
        dg.addServerHeader(self.getPuppetConnectionChannel(avId),
                           self.ourChannel, CLIENTAGENT_DECLARE_OBJECT)
        dg.addUint32(doId)
        dg.addUint16(distObj.dclass.getNumber())
        self.send(dg)
        declared.add(doId)
        return True

    def undeclareObjectFromAvatar(self, avId, doId):
        """Revoke a declaration made by declareObjectToAvatar()."""
        declared = self._declaredObjects.get(avId)
        if not declared or doId not in declared:
            return False
        dg = PyDatagram()
        dg.addServerHeader(self.getPuppetConnectionChannel(avId),
                           self.ourChannel, CLIENTAGENT_UNDECLARE_OBJECT)
        dg.addUint32(doId)
        self.send(dg)
        declared.discard(doId)
        if not declared:
            del self._declaredObjects[avId]
        return True

    def forgetAvatarDeclarations(self, avId):
        """Drop our record of what ``avId`` was told about.

        Declarations live in the ClientAgent session, so they die with the
        connection.  Forgetting here keeps a reconnecting avatar from being
        skipped as "already declared" against a session that no longer has it.
        """
        self._declaredObjects.pop(avId, None)


    def _getMsgName(self, msgId):
        # TODO: Remove Astron dependence.
        return makeList(MsgId2Names.get(msgId, f'UNKNOWN MESSAGE: {msgId}'))[0]
