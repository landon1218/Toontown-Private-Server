import itertools
import json
import os
import time

from direct.directnotify import DirectNotifyGlobal
from direct.distributed.DistributedObjectGlobalUD import DistributedObjectGlobalUD
from direct.task import Task

from toontown.coderedemption import TTCodeRedemptionConsts
from toontown.suit import CjContestGlobals
from toontown.toonbase import AchievementGlobals


class TTCodeRedemptionMgrUD(DistributedObjectGlobalUD):
    notify = DirectNotifyGlobal.directNotify.newCategory('TTCodeRedemptionMgrUD')
    CodeConfigPath = os.path.join('config', 'redemption_codes.json')
    CjStatePath = os.path.join('config', 'cj_contest_state.json')
    CjSweepTask = 'tt-code-redemption-cj-contest-sweep'
    AwardTimeout = 10.0
    FailureWindow = 60.0
    MaxFailures = 5

    def __init__(self, air):
        DistributedObjectGlobalUD.__init__(self, air)
        self._codes = None
        self._codesMtime = None
        self._contextGen = itertools.count(1)
        self._pending = {}
        self._cjAwardPending = {}
        self._failures = {}
        self._cjState = self._loadCjState()
        self._cjWriteToken = '%s-%s' % (os.getpid(), id(self))

    def announceGenerate(self):
        DistributedObjectGlobalUD.announceGenerate(self)
        self._rollCjPeriod()
        taskMgr.remove(self.CjSweepTask)
        taskMgr.doMethodLater(
            CjContestGlobals.SweepSeconds,
            self._cjSweep,
            self.CjSweepTask,
        )

    def delete(self):
        taskMgr.remove(self.CjSweepTask)
        DistributedObjectGlobalUD.delete(self)

    def redeemCode(self, clientContext, code):
        avId = self.air.getAvatarIdFromSender()
        if not avId:
            return

        normalized = str(code or '').strip().upper()
        achievement = AchievementGlobals.getDefinitionByToken(normalized)
        if not normalized or len(normalized) > TTCodeRedemptionConsts.MaxCustomCodeLen:
            self._recordFailure(avId)
            self._sendResult(avId, clientContext, TTCodeRedemptionConsts.RedeemErrors.CodeDoesntExist)
            return
        if achievement is None and self._tooManyFailures(avId):
            self._sendResult(avId, clientContext, TTCodeRedemptionConsts.RedeemErrors.TooManyAttempts)
            return
        if achievement is not None:
            reward = AchievementGlobals.REDEMPTION_REWARD
        else:
            if not self._loadCodes():
                self._sendResult(avId, clientContext, TTCodeRedemptionConsts.RedeemErrors.SystemUnavailable)
                return

            definition = self._codes.get(normalized)
            if definition is None:
                self._recordFailure(avId)
                self._sendResult(avId, clientContext, TTCodeRedemptionConsts.RedeemErrors.CodeDoesntExist)
                return
            if not definition.get('active', True):
                self._sendResult(avId, clientContext, TTCodeRedemptionConsts.RedeemErrors.CodeIsInactive)
                return

            reward = str(definition.get('reward', '')).strip()
            if not reward:
                self._sendResult(avId, clientContext, TTCodeRedemptionConsts.RedeemErrors.SystemUnavailable)
                return

        internalContext = self._nextContext()
        self._pending[internalContext] = (avId, clientContext)
        taskMgr.doMethodLater(
            self.AwardTimeout,
            self._awardTimedOut,
            self._timeoutTaskName(internalContext),
            extraArgs=[internalContext],
        )
        self.air.sendUpdateToDoId(
            'DistributedToon',
            'applyCodeRedemption',
            avId,
            [internalContext, normalized, reward],
        )

    def giveAwardToToonResult(self, internalContext, awardResult):
        cjAward = self._cjAwardPending.pop(internalContext, None)
        if cjAward is not None:
            taskMgr.remove(self._timeoutTaskName(internalContext))
            avId, period, reward = cjAward
            if awardResult in (
                    TTCodeRedemptionConsts.AwardSuccess,
                    TTCodeRedemptionConsts.AwardAlreadyRedeemed):
                self._finishCjAward(avId, period, reward)
            else:
                self.notify.warning(
                    'Could not give C.J. contest reward %s to avatar %s: %s' %
                    (reward, avId, awardResult))
            return

        pending = self._pending.pop(internalContext, None)
        if pending is None:
            return
        taskMgr.remove(self._timeoutTaskName(internalContext))
        avId, clientContext = pending
        if awardResult == TTCodeRedemptionConsts.AwardSuccess:
            result = TTCodeRedemptionConsts.RedeemErrors.Success
            awardMgrResult = 0
            self._failures.pop(avId, None)
        elif awardResult == TTCodeRedemptionConsts.AwardAlreadyRedeemed:
            result = TTCodeRedemptionConsts.RedeemErrors.CodeAlreadyRedeemed
            awardMgrResult = 0
        else:
            result = TTCodeRedemptionConsts.RedeemErrors.AwardCouldntBeGiven
            awardMgrResult = awardResult
        self._sendResult(avId, clientContext, result, awardMgrResult)

    def _loadCodes(self):
        try:
            mtime = os.path.getmtime(self.CodeConfigPath)
            if self._codes is not None and mtime == self._codesMtime:
                return True
            with open(self.CodeConfigPath, 'r') as stream:
                data = json.load(stream)
            if not isinstance(data, dict):
                raise ValueError('top-level value must be an object')
            self._codes = {str(key).strip().upper(): value for key, value in data.items()
                           if isinstance(value, dict)}
            self._codesMtime = mtime
            self.notify.info('Loaded %d redemption code(s).' % len(self._codes))
            return True
        except Exception as error:
            self.notify.warning('Could not load %s: %s' % (self.CodeConfigPath, error))
            self._codes = None
            return False

    def _nextContext(self):
        while True:
            context = next(self._contextGen) & 0xFFFFFFFF
            if (context and context not in self._pending and
                    context not in self._cjAwardPending):
                return context

    def _recordFailure(self, avId):
        now = time.time()
        started, count = self._failures.get(avId, (now, 0))
        if now - started > self.FailureWindow:
            started, count = now, 0
        self._failures[avId] = (started, count + 1)

    def _tooManyFailures(self, avId):
        started, count = self._failures.get(avId, (0, 0))
        if time.time() - started > self.FailureWindow:
            self._failures.pop(avId, None)
            return False
        return count >= self.MaxFailures

    def _awardTimedOut(self, internalContext):
        pending = self._pending.pop(internalContext, None)
        if pending is not None:
            avId, clientContext = pending
            self._sendResult(avId, clientContext, TTCodeRedemptionConsts.RedeemErrors.SystemUnavailable)
        else:
            cjAward = self._cjAwardPending.pop(internalContext, None)
            if cjAward is not None:
                avId, period, reward = cjAward
                self.notify.warning(
                    'C.J. contest reward %s for avatar %s timed out.' %
                    (reward, avId))
        return Task.done

    def _timeoutTaskName(self, context):
        return 'code-redemption-timeout-%s' % context

    def _sendResult(self, avId, clientContext, result, awardMgrResult=0):
        self.sendUpdateToAvatarId(
            avId,
            'redeemCodeResult',
            [clientContext, int(result), int(awardMgrResult)],
        )

    def redeemCodeAiToUd(self, context, avId, accountId, code, senderId):
        """Receive trusted C.J. contest notices over the legacy AI-to-UD path."""
        notice = str(code or '')
        if notice.startswith(CjContestGlobals.DefeatEventPrefix):
            name = notice[len(CjContestGlobals.DefeatEventPrefix):]
            self._recordCjDefeat(avId, name)
        elif notice.startswith(CjContestGlobals.PresenceEventPrefix):
            name = notice[len(CjContestGlobals.PresenceEventPrefix):]
            self._recordCjPresence(avId, name)
        else:
            self.notify.warning(
                'Ignoring unknown AI code-redemption notice from %s: %s' %
                (senderId, notice))

    def _loadCjState(self):
        currentPeriod = CjContestGlobals.getPeriodKey()
        default = {
            'version': CjContestGlobals.StateVersion,
            'period': currentPeriod,
            'scores': {},
            'pending': {},
        }
        if not os.path.exists(self.CjStatePath):
            return default
        try:
            with open(self.CjStatePath, 'r') as stream:
                data = json.load(stream)
            if not isinstance(data, dict):
                raise ValueError('top-level value must be an object')
            if not isinstance(data.get('scores'), dict):
                data['scores'] = {}
            if not isinstance(data.get('pending'), dict):
                data['pending'] = {}
            if not data.get('period'):
                data['period'] = currentPeriod
            data['version'] = CjContestGlobals.StateVersion
            return data
        except Exception as error:
            self.notify.warning(
                'Could not load %s: %s' % (self.CjStatePath, error))
            return default

    def _writeCjState(self):
        directory = os.path.dirname(self.CjStatePath)
        if directory and not os.path.isdir(directory):
            os.makedirs(directory)
        temporaryPath = self.CjStatePath + '.tmp.' + self._cjWriteToken
        try:
            with open(temporaryPath, 'w') as stream:
                json.dump(self._cjState, stream, indent=2, sort_keys=True)
            os.replace(temporaryPath, self.CjStatePath)
            return True
        except Exception as error:
            self.notify.warning(
                'Could not write %s: %s' % (self.CjStatePath, error))
            try:
                if os.path.exists(temporaryPath):
                    os.remove(temporaryPath)
            except Exception:
                pass
            return False

    def _rollCjPeriod(self):
        currentPeriod = CjContestGlobals.getPeriodKey()
        oldPeriod = str(self._cjState.get('period') or currentPeriod)
        if oldPeriod == currentPeriod:
            return False

        scores = self._cjState.get('scores', {})
        positiveScores = []
        for avId, entry in scores.items():
            try:
                score = int(entry.get('score', 0))
            except Exception:
                score = 0
            if score > 0:
                positiveScores.append((score, str(avId), entry))

        if positiveScores:
            winningScore = max(item[0] for item in positiveScores)
            pending = self._cjState.setdefault('pending', {})
            winners = []
            for score, avId, entry in positiveScores:
                if score != winningScore:
                    continue
                winnerPending = pending.setdefault(avId, {})
                winnerPending.setdefault(
                    oldPeriod, list(CjContestGlobals.AwardRewards))
                winners.append(avId)
            self.notify.info(
                'C.J. contest %s ended at %s win(s); winner(s): %s' %
                (oldPeriod, winningScore, ', '.join(winners)))
            self.air.writeServerEvent(
                'cj-contest-winners', 0,
                '%s|%s|%s' % (oldPeriod, winningScore, winners))

        self._cjState['period'] = currentPeriod
        self._cjState['scores'] = {}
        self._writeCjState()
        return True

    def _recordCjDefeat(self, avId, name):
        if not avId:
            return
        self._rollCjPeriod()
        avKey = str(int(avId))
        scores = self._cjState.setdefault('scores', {})
        entry = scores.setdefault(avKey, {'name': '', 'score': 0})
        entry['name'] = str(name or '')[:256]
        entry['score'] = max(0, int(entry.get('score', 0))) + 1
        self._writeCjState()
        self._deliverCjAwards(int(avId))

    def _recordCjPresence(self, avId, name):
        if not avId:
            return
        self._rollCjPeriod()
        self._deliverCjAwards(int(avId))

    def _deliverCjAwards(self, avId):
        avKey = str(int(avId))
        pending = self._cjState.get('pending', {}).get(avKey, {})
        active = set(
            (award[0], award[1], award[2])
            for award in self._cjAwardPending.values())
        for period, rewards in list(pending.items()):
            for reward in list(rewards):
                if (avId, period, reward) in active:
                    continue
                context = self._nextContext()
                self._cjAwardPending[context] = (avId, period, reward)
                taskMgr.doMethodLater(
                    self.AwardTimeout,
                    self._awardTimedOut,
                    self._timeoutTaskName(context),
                    extraArgs=[context],
                )
                self.air.sendUpdateToDoId(
                    'DistributedToon',
                    'applyCodeRedemption',
                    avId,
                    [context,
                     CjContestGlobals.getAwardCode(period, reward),
                     reward],
                )

    def _finishCjAward(self, avId, period, reward):
        avKey = str(int(avId))
        pendingByAvatar = self._cjState.get('pending', {}).get(avKey, {})
        rewards = pendingByAvatar.get(period, [])
        if reward in rewards:
            rewards.remove(reward)
        if not rewards:
            pendingByAvatar.pop(period, None)
        if not pendingByAvatar:
            self._cjState.get('pending', {}).pop(avKey, None)
        self._writeCjState()
        self.air.writeServerEvent(
            'cj-contest-award', avId, '%s|%s' % (period, reward))

    def _cjSweep(self, task):
        self._rollCjPeriod()
        return Task.again
