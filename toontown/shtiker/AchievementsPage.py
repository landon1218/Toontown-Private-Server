from direct.gui.DirectGui import DGG, DirectButton, DirectFrame, DirectLabel
from direct.interval.IntervalGlobal import Func, LerpPosInterval, Sequence, Wait
from direct.task.Task import Task
from panda3d.core import TextNode
from toontown.coderedemption import TTCodeRedemptionConsts
from toontown.shtiker import ShtikerPage
from toontown.toonbase import AchievementGlobals
from toontown.toonbase import TTLocalizer


class AchievementsPage(ShtikerPage.ShtikerPage):
    """Client-side milestone stamps derived from data the Toon already owns."""

    CARD_COLORS = (
        (0.31, 0.65, 0.92, 1),
        (0.80, 0.48, 0.25, 1),
        (0.94, 0.70, 0.20, 1),
        (0.43, 0.76, 0.45, 1),
        (0.75, 0.46, 0.78, 1),
        (0.37, 0.72, 0.70, 1),
    )
    LOCKED_COLOR = (0.67, 0.69, 0.72, 1)
    SETTINGS_NAME = 'achievement-unlocks'

    def __init__(self):
        ShtikerPage.ShtikerPage.__init__(self)
        self.loaded = 0
        self.cards = []
        self.knownUnlocked = None
        self.pendingClaims = set()
        self.confirmedClaims = set()
        self.hoverAchievementId = None
        self.toastQueue = []
        self.toast = None
        self.toastTrack = None
        self.checkTaskName = 'achievement-check-%s' % id(self)

    def load(self):
        if self.loaded:
            return
        self.loaded = 1
        self.title = DirectLabel(
            parent=self, relief=None, text=TTLocalizer.AchievePageTitle,
            text_scale=0.12, text_fg=(0.05, 0.14, 0.4, 1),
            pos=(0, 0, 0.66), text_align=TextNode.ACenter)
        self.subtitle = DirectLabel(
            parent=self, relief=None, text=TTLocalizer.AchievePageSubtitle,
            text_scale=0.043, text_fg=(0.25, 0.3, 0.38, 1),
            pos=(0, 0, 0.55), text_align=TextNode.ACenter)
        self.bodyFrame = DirectFrame(
            parent=self, relief=None, frameColor=(0.82, 0.91, 1, 0.48),
            frameSize=(-0.72, 0.72, -0.49, 0.49), pos=(0, 0, 0.0))
        self.detailFrame = DirectFrame(
            parent=self, relief=DGG.FLAT,
            frameColor=(0.08, 0.22, 0.38, 0.96),
            frameSize=(-0.63, 0.63, -0.065, 0.065),
            pos=(0, 0, -0.59))
        self.detailRequirement = DirectLabel(
            parent=self.detailFrame, relief=None, text='',
            text_scale=0.036, text_fg=(1, 1, 1, 1),
            text_align=TextNode.ACenter, textMayChange=1,
            pos=(0, 0, 0.022))
        self.detailReward = DirectLabel(
            parent=self.detailFrame, relief=None, text='',
            text_scale=0.032, text_fg=(1.0, 0.82, 0.18, 1),
            text_align=TextNode.ACenter, textMayChange=1,
            pos=(0, 0, -0.028))
        self.detailFrame.hide()

        starModel = loader.loadModel('phase_3.5/models/gui/name_star')
        definitions = self.__getDefinitions()
        for index, definition in enumerate(definitions):
            column = index % 3
            row = index // 3
            x = -0.47 + column * 0.47
            z = 0.35 - row * 0.225
            card = DirectFrame(
                parent=self.bodyFrame, relief=DGG.FLAT,
                state=DGG.NORMAL,
                frameColor=self.LOCKED_COLOR,
                frameSize=(-0.215, 0.215, -0.092, 0.092),
                borderWidth=(0.008, 0.008), pos=(x, 0, z))
            stamp = starModel.copyTo(card)
            stamp.setPos(-0.168, 0, 0.004)
            stamp.setScale(0.055)
            stamp.setColor(0.4, 0.42, 0.45, 1)
            title = DirectLabel(
                parent=card, relief=None, text=definition[2],
                text_scale=0.041, text_fg=(0.08, 0.12, 0.2, 1),
                text_align=TextNode.ALeft, text_wordwrap=8.8,
                pos=(-0.125, 0, 0.025))
            progress = DirectLabel(
                parent=card, relief=None, text='',
                text_scale=0.031, text_fg=(0.18, 0.22, 0.28, 1),
                text_align=TextNode.ALeft, textMayChange=1,
                pos=(-0.125, 0, -0.045))
            claimButton = DirectButton(
                parent=card, relief=DGG.FLAT,
                frameColor=(0.16, 0.54, 0.24, 1),
                frameSize=(-0.072, 0.072, -0.025, 0.025),
                text=TTLocalizer.AchievementClaim,
                text_scale=0.026, text_fg=(1, 1, 1, 1),
                text2_fg=(1.0, 0.91, 0.35, 1),
                textMayChange=1, pressEffect=0,
                pos=(0.125, 0, -0.045),
                command=self.__claimAchievement,
                extraArgs=[definition[0]])
            claimButton.hide()
            card.bind(
                DGG.WITHIN, self.__showRequirement,
                extraArgs=[definition])
            card.bind(
                DGG.WITHOUT, self.__hideRequirement,
                extraArgs=[definition[0]])
            self.cards.append((card, stamp, title, progress, claimButton))
        starModel.removeNode()

        self.__checkAchievements()
        taskMgr.doMethodLater(
            2.0, self.__checkAchievementsTask, self.checkTaskName)

    def unload(self):
        if self.loaded:
            taskMgr.remove(self.checkTaskName)
            self.__cleanupToast()
            self.title.destroy()
            self.subtitle.destroy()
            self.bodyFrame.destroy()
            self.detailFrame.destroy()
            self.cards = []
            self.pendingClaims = set()
            self.confirmedClaims = set()
            self.hoverAchievementId = None
            self.loaded = 0
        ShtikerPage.ShtikerPage.unload(self)

    def enter(self):
        self.hoverAchievementId = None
        self.detailFrame.hide()
        self.__checkAchievements()
        ShtikerPage.ShtikerPage.enter(self)

    def exit(self):
        self.hoverAchievementId = None
        self.detailFrame.hide()
        ShtikerPage.ShtikerPage.exit(self)

    def __getDefinitions(self):
        titles = {
            'fish-10': TTLocalizer.AchievementFish10,
            'fish-50': TTLocalizer.AchievementFish50,
            'cogs-100': TTLocalizer.AchievementCogs100,
            'cogs-1000': TTLocalizer.AchievementCogs1000,
            'race-1': TTLocalizer.AchievementRace1,
            'race-10': TTLocalizer.AchievementRace10,
            'golf-1': TTLocalizer.AchievementGolf1,
            'golf-10': TTLocalizer.AchievementGolf10,
            'flowers-10': TTLocalizer.AchievementFlowers10,
            'flowers-30': TTLocalizer.AchievementFlowers30,
            'tasks-dd': TTLocalizer.AchievementTasksDD,
            'tasks-dl': TTLocalizer.AchievementTasksDL,
        }
        colorIndexes = {
            'fish': 0,
            'cogs': 1,
            'race': 2,
            'golf': 3,
            'flowers': 4,
            'tasks': 5,
        }
        definitions = []
        for sharedDefinition in AchievementGlobals.Definitions:
            achievementId = sharedDefinition[AchievementGlobals.ID_INDEX]
            progressKey = sharedDefinition[
                AchievementGlobals.PROGRESS_INDEX]
            definitions.append((
                achievementId,
                colorIndexes[progressKey],
                titles[achievementId],
                progressKey,
                AchievementGlobals.getGoal(sharedDefinition),
                sharedDefinition[AchievementGlobals.REWARD_INDEX],
                sharedDefinition[AchievementGlobals.TOKEN_INDEX],
            ))
        return tuple(definitions)

    def __getRequirement(self, achievementId, progressKey, goal):
        if progressKey == 'fish':
            return TTLocalizer.AchievementRequirementFish % goal
        if progressKey == 'cogs':
            return TTLocalizer.AchievementRequirementCogs % goal
        if progressKey == 'race':
            return TTLocalizer.AchievementRequirementRace % goal
        if progressKey == 'golf':
            return TTLocalizer.AchievementRequirementGolf % goal
        if progressKey == 'flowers':
            return TTLocalizer.AchievementRequirementFlowers % goal
        if achievementId == 'tasks-dd':
            return TTLocalizer.AchievementRequirementTasks % (
                TTLocalizer.lDonaldsDock)
        return TTLocalizer.AchievementRequirementTasks % (
            TTLocalizer.lDonaldsDreamland)

    def __showRequirement(self, definition, event):
        achievementId, colorIndex, title, progressKey, goal, reward, token = (
            definition)
        progress = self.__getProgress()
        value = progress.get(progressKey, 0)
        requirement = self.__getRequirement(
            achievementId, progressKey, goal)
        self.hoverAchievementId = achievementId
        self.detailRequirement['text'] = (
            TTLocalizer.AchievementRequirementProgress % {
                'requirement': requirement,
                'current': min(value, goal),
                'goal': goal,
            })
        self.detailReward['text'] = (
            TTLocalizer.AchievementReward % reward)
        self.detailFrame.show()

    def __hideRequirement(self, achievementId, event):
        if self.hoverAchievementId == achievementId:
            self.hoverAchievementId = None
            self.detailFrame.hide()

    def __getProgress(self):
        av = getattr(base, 'localAvatar', None)
        if av is None:
            return {}

        def countTrophies(methodName):
            method = getattr(av, methodName, None)
            if method is None:
                return 0
            try:
                return sum([1 for trophy in method() if trophy])
            except Exception:
                return 0

        try:
            fish = len(av.fishCollection)
        except Exception:
            fish = 0
        try:
            flowers = len(av.flowerCollection)
        except Exception:
            flowers = 0
        try:
            cogs = sum(getattr(av, 'cogCounts', []) or [])
        except Exception:
            cogs = 0
        return {
            'fish': fish,
            'cogs': cogs,
            'race': countTrophies('getKartingTrophies'),
            'golf': countTrophies('getGolfTrophies'),
            'flowers': flowers,
            'tasks': int(getattr(av, 'rewardTier', 0) or 0),
        }

    def __getSavedUnlocks(self):
        settings = getattr(base, 'settings', None)
        av = getattr(base, 'localAvatar', None)
        if settings is None or av is None:
            return None
        saved = settings.getSetting(self.SETTINGS_NAME, {})
        if not isinstance(saved, dict):
            saved = {}
        return saved.get(str(av.doId))

    def __saveUnlocks(self, unlocks):
        settings = getattr(base, 'settings', None)
        av = getattr(base, 'localAvatar', None)
        if settings is None or av is None:
            return
        saved = settings.getSetting(self.SETTINGS_NAME, {})
        if not isinstance(saved, dict):
            saved = {}
        saved[str(av.doId)] = sorted(unlocks)
        settings.updateSetting(self.SETTINGS_NAME, saved)
        settings.writeSettings()

    def __checkAchievementsTask(self, task):
        self.__checkAchievements()
        task.delayTime = 2.0
        return Task.again

    def __checkAchievements(self):
        if not self.loaded:
            return
        progress = self.__getProgress()
        if not progress:
            return
        definitions = self.__getDefinitions()
        av = getattr(base, 'localAvatar', None)
        redeemedCodes = set()
        if av is not None:
            redeemedCodes = set(
                str(code).strip().upper()
                for code in (getattr(av, 'redeemedCodes', []) or []))
        unlocked = set()
        for index, definition in enumerate(definitions):
            achievementId, colorIndex, title, progressKey, goal, reward, token = (
                definition)
            value = progress.get(progressKey, 0)
            isUnlocked = value >= goal
            isClaimed = (
                token in redeemedCodes or
                achievementId in self.confirmedClaims)
            if isUnlocked:
                unlocked.add(achievementId)
            card, stamp, titleLabel, progressLabel, claimButton = (
                self.cards[index])
            if isUnlocked:
                card['frameColor'] = self.CARD_COLORS[colorIndex]
                stamp.setColor(1.0, 0.88, 0.2, 1)
                titleLabel['text_fg'] = (1, 1, 1, 1)
                progressLabel['text_fg'] = (1, 1, 1, 0.9)
                if isClaimed:
                    progressLabel['text'] = TTLocalizer.AchievementClaimed
                    claimButton.hide()
                else:
                    progressLabel['text'] = TTLocalizer.AchievementComplete
                    claimButton.show()
                    if achievementId in self.pendingClaims:
                        claimButton['state'] = DGG.DISABLED
                        claimButton['text'] = TTLocalizer.AchievementClaiming
                    else:
                        claimButton['state'] = DGG.NORMAL
                        claimButton['text'] = TTLocalizer.AchievementClaim
            else:
                card['frameColor'] = self.LOCKED_COLOR
                stamp.setColor(0.4, 0.42, 0.45, 1)
                titleLabel['text_fg'] = (0.08, 0.12, 0.2, 1)
                progressLabel['text_fg'] = (0.18, 0.22, 0.28, 1)
                progressLabel['text'] = TTLocalizer.AchievementProgress % (
                    min(value, goal), goal)
                claimButton.hide()

        if self.knownUnlocked is None:
            saved = self.__getSavedUnlocks()
            if saved is None:
                # Establish a quiet baseline for existing Toons; only
                # achievements earned after this feature is first seen toast.
                self.knownUnlocked = set(unlocked)
                self.__saveUnlocks(self.knownUnlocked)
                return
            self.knownUnlocked = set(saved)

        newUnlocks = unlocked - self.knownUnlocked
        if newUnlocks:
            for definition in definitions:
                if definition[0] in newUnlocks:
                    self.toastQueue.append((
                        TTLocalizer.AchievementToastTitle,
                        definition[2]))
            self.knownUnlocked.update(newUnlocks)
            self.__saveUnlocks(self.knownUnlocked)
            self.__showNextToast()

    def __claimAchievement(self, achievementId):
        if achievementId in self.pendingClaims:
            return
        definition = AchievementGlobals.getDefinition(achievementId)
        manager = getattr(base, 'codeRedemptionMgr', None)
        if definition is None or manager is None:
            self.__queueToast(
                TTLocalizer.AchievementRewardTitle,
                TTLocalizer.AchievementClaimUnavailable)
            return

        token = definition[AchievementGlobals.TOKEN_INDEX]
        self.pendingClaims.add(achievementId)
        self.__checkAchievements()
        manager.redeemCode(
            token,
            lambda result, awardResult, achievementId=achievementId:
            self.__handleClaimResult(
                achievementId, result, awardResult))

    def __handleClaimResult(self, achievementId, result, awardResult):
        self.pendingClaims.discard(achievementId)
        if not self.loaded:
            return
        definition = AchievementGlobals.getDefinition(achievementId)
        if definition is None:
            return
        reward = definition[AchievementGlobals.REWARD_INDEX]
        result = int(result)
        awardResult = int(awardResult)
        if result == int(TTCodeRedemptionConsts.RedeemErrors.Success):
            self.confirmedClaims.add(achievementId)
            message = TTLocalizer.AchievementRewardReceived % reward
        elif result == int(
                TTCodeRedemptionConsts.RedeemErrors.CodeAlreadyRedeemed):
            self.confirmedClaims.add(achievementId)
            message = TTLocalizer.AchievementAlreadyClaimed
        elif awardResult == TTCodeRedemptionConsts.AwardJellybeanBankFull:
            message = TTLocalizer.AchievementRewardBankFull
        elif awardResult == TTCodeRedemptionConsts.AwardCriteriaNotMet:
            message = TTLocalizer.AchievementNotComplete
        else:
            message = TTLocalizer.AchievementClaimUnavailable
        self.__checkAchievements()
        self.__queueToast(TTLocalizer.AchievementRewardTitle, message)

    def __queueToast(self, heading, message):
        self.toastQueue.append((heading, message))
        self.__showNextToast()

    def __showNextToast(self):
        if self.toast is not None or not self.toastQueue:
            return
        heading, message = self.toastQueue.pop(0)
        self.toast = DirectFrame(
            parent=aspect2d, relief=DGG.FLAT,
            frameColor=(0.08, 0.22, 0.38, 0.96),
            frameSize=(-0.42, 0.42, -0.10, 0.10),
            pos=(0, 0, 1.18), sortOrder=DGG.FOREGROUND_SORT_INDEX)
        DirectLabel(
            parent=self.toast, relief=None,
            text=heading,
            text_scale=0.045, text_fg=(1.0, 0.82, 0.18, 1),
            pos=(0, 0, 0.035))
        DirectLabel(
            parent=self.toast, relief=None, text=message,
            text_scale=0.052, text_fg=(1, 1, 1, 1),
            text_wordwrap=14, pos=(0, 0, -0.035))
        self.toastTrack = Sequence(
            LerpPosInterval(self.toast, 0.25, (0, 0, 0.88)),
            Wait(2.75),
            LerpPosInterval(self.toast, 0.25, (0, 0, 1.18)),
            Func(self.__finishToast))
        self.toastTrack.start()

    def __finishToast(self):
        if self.toast is not None:
            self.toast.destroy()
            self.toast = None
        self.toastTrack = None
        self.__showNextToast()

    def __cleanupToast(self):
        if self.toastTrack is not None:
            self.toastTrack.pause()
            self.toastTrack = None
        if self.toast is not None:
            self.toast.destroy()
            self.toast = None
        self.toastQueue = []
