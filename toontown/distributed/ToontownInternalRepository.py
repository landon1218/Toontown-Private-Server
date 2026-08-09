from direct.directnotify import DirectNotifyGlobal
from otp.distributed.OTPInternalRepository import OTPInternalRepository
from otp.distributed.OtpDoGlobals import *

class ToontownInternalRepository(OTPInternalRepository):
    notify = DirectNotifyGlobal.directNotify.newCategory('ToontownInternalRepository')
    GameGlobalsId = OTP_DO_ID_TOONTOWN

    def __init__(self, baseChannel, serverId=None, dcFileNames=None, dcSuffix='AI', connectMethod=None, threadedNet=None):
        OTPInternalRepository.__init__(self, baseChannel, serverId, dcFileNames, dcSuffix, connectMethod, threadedNet)

    def _isValidPlayerLocation(self, parentId, zoneId):
        if zoneId < 1000 and zoneId != 1:
            return False

        return True

    def sendUpdateToDoId(self, dclassName, fieldName, doId, args):
        """Send a server-only field update through an object's channel."""
        dclass = (self.dclassesByName.get(dclassName + self.dcSuffix) or
                  self.dclassesByName.get(dclassName + 'AI') or
                  self.dclassesByName.get(dclassName + 'UD') or
                  self.dclassesByName.get(dclassName))
        if dclass is None:
            self.notify.warning('No dclass named %s for %s.' % (dclassName, fieldName))
            return False
        field = dclass.getFieldByName(fieldName)
        if field is None:
            self.notify.warning('%s has no field named %s.' % (dclassName, fieldName))
            return False
        self.send(field.aiFormatUpdate(doId, doId, self.ourChannel, args))
        return True

    # Older Toontown services use both names for the same directed update.
    dispatchUpdateToDoId = sendUpdateToDoId
