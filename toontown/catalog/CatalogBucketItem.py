from . import CatalogItem
from toontown.toonbase import ToontownGlobals
from toontown.fishing import FishGlobals
from toontown.toonbase import TTLocalizer
from panda3d.core import Vec3

class CatalogBucketItem(CatalogItem.CatalogItem):

    def makeNewItem(self, bucketId):
        self.bucketId = bucketId
        CatalogItem.CatalogItem.makeNewItem(self)

    def getPurchaseLimit(self):
        return 1

    def reachedPurchaseLimit(self, avatar):
        return FishGlobals.getBucketId(avatar.getMaxFishTank()) >= self.bucketId or self in avatar.onOrder or self in avatar.mailboxContents

    def saveHistory(self):
        return 1

    def getTypeName(self):
        return TTLocalizer.BucketTypeName

    def getName(self):
        return TTLocalizer.FishingBucket % TTLocalizer.FishingBucketNameDict[self.bucketId]

    def recordPurchase(self, avatar, optional):
        if self.bucketId < 0 or self.bucketId > FishGlobals.MaxBucketId:
            self.notify.warning('Invalid fishing bucket: %s for avatar %s' % (self.bucketId, avatar.doId))
            return ToontownGlobals.P_InvalidIndex
        if FishGlobals.getBucketSize(self.bucketId) <= avatar.getMaxFishTank():
            self.notify.warning('Avatar already has bucket: %s for avatar %s' % (self.bucketId, avatar.doId))
            return ToontownGlobals.P_ItemUnneeded
        avatar.b_setMaxFishTank(FishGlobals.getBucketSize(self.bucketId))
        return ToontownGlobals.P_ItemAvailable

    def isGift(self):
        return 0

    def getDeliveryTime(self):
        return 24 * 60

    def getPicture(self, avatar):
        gui = loader.loadModel(FishGlobals.BucketModel)
        bucket = gui.find(FishGlobals.BucketModelNode)
        frame = self.makeFrame()
        if not bucket.isEmpty():
            bucket.setDepthTest(1)
            bucket.setDepthWrite(1)
            scale = frame.attachNewNode('scale')
            bucket.reparentTo(scale)
            bMin, bMax = bucket.getTightBounds()
            center = (bMin + bMax) / 2.0
            bucket.setPos(-center[0], 2, -center[2])
            corner = Vec3(bMax - center)
            fit = 1.0 / max(corner[0], corner[2])
            scale.setScale(fit * FishGlobals.getBucketPictureScale(self.bucketId))
        gui.removeNode()
        self.hasPicture = True
        return (frame, None)

    def getAcceptItemErrorText(self, retcode):
        if retcode == ToontownGlobals.P_ItemAvailable:
            return TTLocalizer.CatalogAcceptBucket
        elif retcode == ToontownGlobals.P_ItemUnneeded:
            return TTLocalizer.CatalogAcceptBucketUnneeded
        return CatalogItem.CatalogItem.getAcceptItemErrorText(self, retcode)

    def output(self, store = -1):
        return 'CatalogBucketItem(%s%s)' % (self.bucketId, self.formatOptionalData(store))

    def compareTo(self, other):
        return self.bucketId - other.bucketId

    def getHashContents(self):
        return self.bucketId

    def getBasePrice(self):
        return FishGlobals.BucketPriceDict[self.bucketId]

    def decodeDatagram(self, di, versionNumber, store):
        CatalogItem.CatalogItem.decodeDatagram(self, di, versionNumber, store)
        self.bucketId = di.getUint8()
        price = FishGlobals.BucketPriceDict[self.bucketId]

    def encodeDatagram(self, dg, store):
        CatalogItem.CatalogItem.encodeDatagram(self, dg, store)
        dg.addUint8(self.bucketId)


def nextAvailableBucket(avatar, duplicateItems):
    bucketId = FishGlobals.getBucketId(avatar.getMaxFishTank()) + 1
    if bucketId > FishGlobals.MaxBucketId:
        return None
    item = CatalogBucketItem(bucketId)
    while item in avatar.onOrder or item in avatar.mailboxContents:
        bucketId += 1
        if bucketId > FishGlobals.MaxBucketId:
            return None
        item = CatalogBucketItem(bucketId)

    return item


def getAllBuckets():
    list = []
    for bucketId in range(1, FishGlobals.MaxBucketId + 1):
        list.append(CatalogBucketItem(bucketId))

    return list
