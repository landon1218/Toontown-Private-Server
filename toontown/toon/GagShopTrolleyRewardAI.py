import json
import os
import time

from direct.distributed import ClockDelta
from direct.task.Task import Task
from direct.task.TaskManagerGlobal import taskMgr
from panda3d.core import ConfigVariableString, ConfigVariableDouble

from toontown.toon import NPCToons
from toontown.toonbase import HiddenSpeedChatGlobals


def _getDataPath(air):
    defaultFolder = getattr(air, 'dataFolder', '') or os.path.join('astron', 'databases')
    if defaultFolder.endswith(os.sep):
        defaultPath = defaultFolder + 'gag-shop-trolley-reward.json'
    else:
        defaultPath = os.path.join(defaultFolder, 'gag-shop-trolley-reward.json')
    return ConfigVariableString('gag-shop-trolley-reward-file', defaultPath).getValue()


def _loadData(air):
    path = _getDataPath(air)
    if not os.path.exists(path):
        return {'lastRewardTime': 0.0}
    try:
        with open(path, 'r') as dataFile:
            data = json.load(dataFile)
    except Exception as e:
        air.writeServerEvent('gagShopTrolleyRewardError', 0, 'load failed: %s' % e)
        return {'lastRewardTime': 0.0}
    if not isinstance(data, dict):
        return {'lastRewardTime': 0.0}
    try:
        data['lastRewardTime'] = float(data.get('lastRewardTime', 0.0))
    except Exception:
        data['lastRewardTime'] = 0.0
    return data


def _saveData(air, data):
    path = _getDataPath(air)
    folder = os.path.dirname(path)
    if folder and not os.path.exists(folder):
        os.makedirs(folder)
    tempPath = path + '.tmp'
    try:
        with open(tempPath, 'w') as dataFile:
            json.dump(data, dataFile, indent=2, sort_keys=True)
        if os.path.exists(path):
            os.remove(path)
        os.rename(tempPath, path)
    except Exception as e:
        air.writeServerEvent('gagShopTrolleyRewardError', 0, 'save failed: %s' % e)
        try:
            if os.path.exists(tempPath):
                os.remove(tempPath)
        except Exception:
            pass


def _getCooldownSeconds():
    return ConfigVariableDouble(
        'gag-shop-trolley-reward-cooldown',
        HiddenSpeedChatGlobals.GAG_SHOP_TROLLEY_REWARD_COOLDOWN).getValue()



def _getResponseDelaySeconds():
    return ConfigVariableDouble(
        'gag-shop-trolley-reward-response-delay',
        1.0).getValue()


def _getRewardRadius():
    return ConfigVariableDouble(
        'gag-shop-trolley-reward-radius',
        HiddenSpeedChatGlobals.GAG_SHOP_TROLLEY_REWARD_RADIUS).getValue()


def _isGagShopClerk(obj):
    return obj.__class__.__name__ == 'DistributedNPCClerkAI'


def _getZoneId(obj):
    try:
        return obj.getLocation()[1]
    except Exception:
        return getattr(obj, 'zoneId', None)


def _isSameZone(av, obj):
    return _getZoneId(av) == _getZoneId(obj)


def _getDistance(av, obj):
    try:
        return av.getDistance(obj)
    except Exception:
        return None


def _findNearbyGagShopClerk(av):
    # NPC clerks are positioned on the client from npc_origin_* nodes.  On the
    # AI server they often sit at their default transform, so a pure getDistance()
    # check can fail even while the player is standing right beside the clerk.
    # Treat being in the same gag-shop interior zone as the authoritative server
    # check, and prefer a real distance match when the server has usable positions.
    radius = _getRewardRadius()
    closest = None
    closestDistance = None
    sameZoneClerk = None
    for obj in list(av.air.doId2do.values()):
        if not _isGagShopClerk(obj):
            continue
        if not _isSameZone(av, obj):
            continue
        if sameZoneClerk is None:
            sameZoneClerk = obj
        distance = _getDistance(av, obj)
        if distance is None or distance > radius:
            continue
        if closest is None or distance < closestDistance:
            closest = obj
            closestDistance = distance
    if closest is not None:
        return closest
    return sameZoneClerk


def _sendClerkResponse(clerk, avId):
    clerk.sendUpdate('setMovie', [
        NPCToons.PURCHASE_MOVIE_TROLLEY_REWARD,
        getattr(clerk, 'npcId', 0),
        avId,
        ClockDelta.globalClockDelta.getRealNetworkTime()])


def _finishDelayedReward(*args):
    # doMethodLater() calls the callback with exactly extraArgs unless
    # appendTask=True is requested.  The original delayed reward callback had
    # a leading task parameter, so it crashed the AI district when the reward
    # fired.  Accept both shapes to keep this safe if the task call is ever
    # changed later.
    if len(args) == 5:
        _task, air, clerkDoId, avId, amount = args
    elif len(args) == 4:
        air, clerkDoId, avId, amount = args
    else:
        raise TypeError('_finishDelayedReward expected 4 or 5 args, got %s' % (len(args),))

    av = air.doId2do.get(avId)
    clerk = air.doId2do.get(clerkDoId)
    if av is None:
        air.writeServerEvent('gagShopTrolleyRewardError', avId, 'avatar left before delayed trolley reward finished')
        return Task.done
    grantedAmount = av.addMoney(amount)
    if clerk is not None:
        _sendClerkResponse(clerk, avId)
    else:
        air.writeServerEvent('gagShopTrolleyRewardError', avId, 'clerk left before delayed trolley reward response')
    data = _loadData(air)
    data.update({
        'lastRewardDeliveredTime': time.time(),
        'lastRewardDeliveredAmount': int(grantedAmount)
    })
    _saveData(air, data)
    air.writeServerEvent('gagShopTrolleyReward', avId, 'npcDoId=%s amount=%s delivered=%s' % (
        clerkDoId,
        amount,
        grantedAmount))
    return Task.done


def tryGrantTrolleyReward(av):
    if not getattr(av, 'isPlayerControlled', lambda: False)():
        return False
    clerk = _findNearbyGagShopClerk(av)
    if clerk is None:
        return False
    now = time.time()
    data = _loadData(av.air)
    cooldown = _getCooldownSeconds()
    lastRewardTime = float(data.get('lastRewardTime', 0.0))
    if cooldown > 0 and now - lastRewardTime < cooldown:
        return False
    amount = HiddenSpeedChatGlobals.GAG_SHOP_TROLLEY_REWARD_AMOUNT
    data.update({
        'lastRewardTime': now,
        'lastRewardBy': int(av.doId),
        'lastRewardNpcId': int(getattr(clerk, 'npcId', 0)),
        'lastRewardNpcDoId': int(getattr(clerk, 'doId', 0)),
        'lastRewardZoneId': int(getattr(clerk, 'zoneId', 0)),
        'cooldownSeconds': cooldown,
        'rewardAmount': amount,
        'responseDelaySeconds': _getResponseDelaySeconds()
    })
    _saveData(av.air, data)
    delay = max(0.0, _getResponseDelaySeconds())
    taskName = 'gagShopTrolleyReward-%s-%s' % (av.doId, int(now * 1000))
    taskMgr.doMethodLater(delay, _finishDelayedReward, taskName, extraArgs=[av.air, clerk.doId, av.doId, amount])
    return True
