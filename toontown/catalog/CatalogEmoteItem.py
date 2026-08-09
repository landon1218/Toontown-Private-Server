from . import CatalogItem
from toontown.toonbase import ToontownGlobals
from toontown.toonbase import TTLocalizer
from otp.otpbase import OTPLocalizer
from direct.interval.IntervalGlobal import *
LoyaltyEmoteItems = (20, 21, 22, 23, 24)

class CatalogEmoteItem(CatalogItem.CatalogItem):
    sequenceNumber = 0
    pictureToon = None

    def makeNewItem(self, emoteIndex, loyaltyDays = 0):
        self.emoteIndex = emoteIndex
        self.loyaltyDays = loyaltyDays
        CatalogItem.CatalogItem.makeNewItem(self)

    def getPurchaseLimit(self):
        return 1

    def reachedPurchaseLimit(self, avatar):
        if self in avatar.onOrder or self in avatar.mailboxContents or self in avatar.onGiftOrder or self in avatar.awardMailboxContents or self in avatar.onAwardOrder:
            return 1
        if self.emoteIndex >= len(avatar.emoteAccess):
            return 0
        return avatar.emoteAccess[self.emoteIndex] != 0

    def getAcceptItemErrorText(self, retcode):
        if retcode == ToontownGlobals.P_ItemAvailable:
            return TTLocalizer.CatalogAcceptEmote
        return CatalogItem.CatalogItem.getAcceptItemErrorText(self, retcode)

    def saveHistory(self):
        return 1

    def getTypeName(self):
        return TTLocalizer.EmoteTypeName

    def getName(self):
        return OTPLocalizer.EmoteList[self.emoteIndex]

    def recordPurchase(self, avatar, optional):
        if self.emoteIndex < 0 or self.emoteIndex > len(avatar.emoteAccess):
            self.notify.warning('Invalid emote access: %s for avatar %s' % (self.emoteIndex, avatar.doId))
            return ToontownGlobals.P_InvalidIndex
        avatar.emoteAccess[self.emoteIndex] = 1
        avatar.d_setEmoteAccess(avatar.emoteAccess)
        return ToontownGlobals.P_ItemAvailable

    def getPicture(self, avatar):
        from toontown.toon import Toon
        from toontown.toon import ToonHead
        from otp.avatar import Emote
        self.hasPicture = True
        if self.emoteIndex in Emote.globalEmote.getHeadEmotes():
            toon = ToonHead.ToonHead()
            toon.setupHead(avatar.style, forGui=1)
        else:
            toon = Toon.Toon()
            toon.setDNA(avatar.style)
            toon.loop('neutral')
        toon.setH(180)
        model, ival = self.makeFrameModel(toon, 0)
        self.pictureToon = toon
        return (model, self.__makeEmotePreviewIval(toon, self.volume))

    def __makeEmotePreviewIval(self, toon, volume):
        from otp.avatar import Emote
        try:
            func = Emote.globalEmote.emoteFunc[self.emoteIndex][0]
        except Exception:
            return Sequence()
        try:
            track, duration, exitTrack = func(toon, volume)
        except TypeError:
            track, duration, exitTrack = func(toon)
        if duration == None:
            duration = 0
        name = 'emote-item-%s' % self.sequenceNumber
        CatalogEmoteItem.sequenceNumber += 1
        if track != None:
            preview = Sequence(name=name)
            preview.append(Sequence(track, duration=0))
            if duration > 0:
                preview.append(Wait(duration))
            if exitTrack != None:
                preview.append(exitTrack)
            preview.append(Wait(2))
            return preview
        return Sequence(Func(self.__playOneShotEmote, toon, volume), Wait(duration + 4), name=name)

    def __playOneShotEmote(self, toon, volume):
        from otp.avatar import Emote
        try:
            func = Emote.globalEmote.emoteFunc[self.emoteIndex][0]
            func(toon, volume)
        except TypeError:
            func(toon)
        except Exception:
            pass

    def changeIval(self, volume):
        self.volume = volume
        if not hasattr(self, 'pictureToon') or self.pictureToon == None:
            return Sequence()
        return self.__makeEmotePreviewIval(self.pictureToon, self.volume)

    def cleanupPicture(self):
        CatalogItem.CatalogItem.cleanupPicture(self)
        if self.pictureToon:
            if hasattr(self.pictureToon, 'emote') and self.pictureToon.emote:
                self.pictureToon.emote.finish()
                self.pictureToon.emote = None
            self.pictureToon.delete()
            self.pictureToon = None
        return

    def output(self, store = -1):
        return 'CatalogEmoteItem(%s%s)' % (self.emoteIndex, self.formatOptionalData(store))

    def compareTo(self, other):
        return self.emoteIndex - other.emoteIndex

    def getHashContents(self):
        return self.emoteIndex

    def getBasePrice(self):
        return 550

    def decodeDatagram(self, di, versionNumber, store):
        CatalogItem.CatalogItem.decodeDatagram(self, di, versionNumber, store)
        self.emoteIndex = di.getUint8()
        if versionNumber >= 6:
            self.loyaltyDays = di.getUint16()
        else:
            self.loyaltyDays = 0
        if self.emoteIndex > len(OTPLocalizer.EmoteList):
            raise ValueError

    def encodeDatagram(self, dg, store):
        CatalogItem.CatalogItem.encodeDatagram(self, dg, store)
        dg.addUint8(self.emoteIndex)
        dg.addUint16(self.loyaltyDays)

    def isGift(self):
        if self.getEmblemPrices():
            return 0
        if self.loyaltyRequirement() > 0:
            return 0
        elif self.emoteIndex in LoyaltyEmoteItems:
            return 0
        else:
            return 1
