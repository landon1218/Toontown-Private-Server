from .BattleBase import *
from .DistributedBattleAI import *
from toontown.toonbase.ToontownBattleGlobals import *
import random
import math
from toontown.suit import DistributedSuitBaseAI
from . import SuitBattleGlobals, BattleExperienceAI, CogStatusEffects
from toontown.toon import NPCToons
from toontown.hood import ZoneUtil
from toontown.pets import PetTricks, DistributedPetProxyAI
from toontown.suit import SuitDNA
from direct.showbase.PythonUtil import lerp

class BattleCalculatorAI:
    AccuracyBonuses = [
     0, 20, 40, 60]
    DamageBonuses = [
     0, 20, 20, 20]
    AttackExpPerTrack = [
     0, 10, 20, 30, 30, 40, 40, 50, 60]
    NumRoundsLured = [
     2, 2, 3, 3, 3, 4, 4, 4, 15]
    TRAP_CONFLICT = -2
    APPLY_HEALTH_ADJUSTMENTS = 1
    TOONS_TAKE_NO_DAMAGE = 0
    CAP_HEALS = 1
    CLEAR_SUIT_ATTACKERS = 1
    SUITS_UNLURED_IMMEDIATELY = 1
    CLEAR_MULTIPLE_TRAPS = 0
    KBBONUS_LURED_FLAG = 0
    KBBONUS_TGT_LURED = 1
    notify = DirectNotifyGlobal.directNotify.newCategory('BattleCalculatorAI')
    toonsAlwaysHit = simbase.config.GetBool('toons-always-hit', 0)
    toonsAlwaysMiss = simbase.config.GetBool('toons-always-miss', 0)
    toonsAlways5050 = simbase.config.GetBool('toons-always-5050', 0)
    suitsAlwaysHit = simbase.config.GetBool('suits-always-hit', 0)
    suitsAlwaysMiss = simbase.config.GetBool('suits-always-miss', 0)
    immortalSuits = simbase.config.GetBool('immortal-suits', 0)
    propAndOrganicBonusStack = simbase.config.GetBool('prop-and-organic-bonus-stack', 0)

    def __init__(self, battle, tutorialFlag=0):
        self.battle = battle
        self.SuitAttackers = {}
        self.currentlyLuredSuits = {}
        self.successfulLures = {}
        self.toonAtkOrder = []
        self.toonHPAdjusts = {}
        self.toonSkillPtsGained = {}
        self.traps = {}
        self.npcTraps = {}
        self.suitAtkStats = {}
        self.suitDemotions = {}
        # Authoritative self/recoil damage produced by risky gag tracks.  The
        # movie commits this alongside Cog damage after every client finishes.
        self.gagRecoilDamages = {}
        self.boomBackfireData = {}
        # Hammer rewards Lure setup with lifesteal.  Record which Cogs were
        # actually lured when each Hammer connected so later unlure processing
        # cannot erase the information before final damage bonuses are known.
        self.hammerLuredTargets = {}
        self.hammerLuredHeals = {}
        self.knockbackLureLevels = {}
        # Cog doId -> {effectName: {'level': zeroBasedGagLevel,
        #                            'value': percentOrDamage}}.  These
        # one-shot debuffs are battle-scoped and server authoritative.
        self.cogDebuffs = {}
        # Cog doId -> [damage, outcomeFlags] for Scorched ticks that fire at
        # the beginning of the current round.  Kept until movieDone so the
        # server can remove lethal Cogs after the client shows the tick.
        self.scorchedMovieData = {}
        # toonId -> [rounds remaining, damage bonus percent, accuracy points].
        # This lives on the battle calculator so it is authoritative and is
        # naturally discarded when the battle ends.
        self.wizardHatBuffs = {}
        # Battle-wide Protection Spell shield: [rounds remaining, cog damage
        # reduction percent] or None.  Also authoritative and battle-scoped.
        self.protectionShield = None
        # Cog doId -> number of that Cog's upcoming attacks still jinxed to miss
        # by the Star Wand (Magic level 1).  The count scales with the caster's
        # Magic experience and is decremented each time the Cog takes a (missed)
        # swing.  Authoritative and battle-scoped; cleared when a Cog leaves.
        self.hexedSuits = {}
        # Magic Lamp state (all authoritative and battle-scoped):
        # - magicLampSkippedSuits: Cog doIds dazed by a skip-turn wish this
        #   round; they take no attack and the set is cleared next __initRound.
        # - magicLampReviveBuffs: toonId -> 1 (single, non-stacking charge); a
        #   lethal Cog hit consumes it and revives the Toon at 1/3 max laff.
        # - magicLampRevivedToons: toonId -> laff they were revived to this
        #   round; read by DistributedBattleBaseAI.__movieDone to commit the
        #   revive instead of the death, cleared next __initRound.
        self.magicLampSkippedSuits = set()
        self.magicLampReviveBuffs = {}
        self.magicLampRevivedToons = {}
        # Toon doId -> [rounds remaining, reflection chance].  A successful
        # reflection leaves the Cog attack's damage in SUIT_HP_COL for movie
        # timing, marks the Toon slot in SUIT_BEFORE_TOONS_COL, and applies that
        # damage to the attacking Cog instead of the Toon.
        self.magicMirrors = {}
        # Cog doId -> [rounds remaining, HP/attack reduction percent] applied by
        # the Shrink Ray (Magic level 6).  While shrunk the Cog's max HP is
        # lowered (damage-preserving, so real combat damage sticks) and its
        # outgoing attack damage is cut by the same percent.  Authoritative and
        # battle-scoped; restored to full size/HP when the count expires.
        self.shrunkSuits = {}
        # Magical Seal state.  Stored values are percentage-point numerators
        # (damage * percent) so small hits retain their fractional contribution
        # until the simultaneous release.  Movie metadata is reset per round
        # and appended to setMovie by DistributedBattleBaseAI.
        self.magicalSeal = None
        self.magicalSealActivatedThisRound = False
        self.magicalSealMovieState = MAGICAL_SEAL_MOVIE_NONE
        self.magicalSealMovieRounds = 0
        self.magicalSealMovieSuitIds = []
        self.magicalSealMovieDamages = []
        self.magicalSealMovieFlags = []
        # V2 Cogs removed by Grand Finale skip their revive, but retain their
        # original maximum-revive metadata for Skelecog ToonTask credit.
        self.grandFinaleV2SuitIds = set()
        # Support Bot state is authoritative and battle-scoped.  Cooldowns are
        # per caster; shields are target Cog doId -> [rounds, reduction percent].
        self.supportHealCooldowns = {}
        self.supportShields = {}
        self.supportPromotedSuits = set()
        self.__clearBonuses(hp=1)
        self.__clearBonuses(hp=0)
        self.delayedUnlures = []
        self.__skillCreditMultiplier = 1
        self.tutorialFlag = tutorialFlag
        self.trainTrapTriggered = False

    def setSkillCreditMultiplier(self, mult):
        self.__skillCreditMultiplier = mult

    def getSkillCreditMultiplier(self):
        return self.__skillCreditMultiplier

    def cleanup(self):
        self.battle = None
        return

    def __getCogDebuff(self, suitId, effectName):
        return self.cogDebuffs.get(suitId, {}).get(effectName)

    def __setCogDebuff(self, suitId, effectName, level, value):
        value = max(0, int(value))
        if value <= 0:
            return
        effects = self.cogDebuffs.setdefault(suitId, {})
        oldData = effects.get(effectName)
        oldValue = CogStatusEffects.getEffectValue(oldData)
        # One-shot effects refresh instead of stacking.  Keep the strongest
        # pending result so several Toons using the same track cannot dilute it.
        if oldValue > value:
            return
        effects[effectName] = CogStatusEffects.makeEffectData(level, value)

    def __consumeCogDebuff(self, suitId, effectName):
        effects = self.cogDebuffs.get(suitId)
        if not effects:
            return None
        effectData = effects.pop(effectName, None)
        if not effects:
            self.cogDebuffs.pop(suitId, None)
        return effectData

    def __consumeSoakedAccuracyBonus(self, atkTargets, atkTrack):
        """Consume Soaked from every Cog targeted by this accuracy-rolled gag."""
        if atkTrack in (HEAL, TRAP, PETSOS, FIRE, NO_ATTACK, SOS):
            return 0
        bestBonus = 0
        for target in atkTargets:
            try:
                suitId = target.getDoId()
            except Exception:
                continue
            effectData = self.__consumeCogDebuff(
                suitId, CogStatusEffects.EFFECT_SOAKED)
            bestBonus = max(
                bestBonus, CogStatusEffects.getEffectValue(effectData))
        if bestBonus and self.notify.getDebug():
            self.notify.debug('Soaked adds %d accuracy point(s) to the next gag' %
                              bestBonus)
        return bestBonus

    def __applyGagDebuffs(self, attack):
        """Apply the five track debuffs after a successful damaging gag."""
        track, level = self.__getActualTrackLevel(attack)
        effectPercent = getGagEffectPercent(track, level)
        effectName = {
            SQUIRT: CogStatusEffects.EFFECT_SOAKED,
            THROW: CogStatusEffects.EFFECT_SPLATTERED,
            SOUND: CogStatusEffects.EFFECT_RINGING,
            DROP: CogStatusEffects.EFFECT_DAZED,
            BOOM: CogStatusEffects.EFFECT_SCORCHED,
        }.get(track)
        if effectName is None or effectPercent <= 0:
            return

        for position, suit in enumerate(self.battle.activeSuits):
            if position >= len(attack[TOON_HP_COL]):
                continue
            damage = int(attack[TOON_HP_COL][position])
            if damage <= 0 or suit.getHP() <= 0:
                continue
            value = effectPercent
            if effectName == CogStatusEffects.EFFECT_SCORCHED:
                value = max(1, int(math.ceil(
                    float(damage) * float(effectPercent) / 100.0)))
            self.__setCogDebuff(suit.getDoId(), effectName, level, value)
            if self.notify.getDebug():
                self.notify.debug('%s applied to Cog %d: level %d, value %d' %
                                  (effectName, suit.getDoId(), level, value))

    def __triggerScorchedEffects(self):
        """Deal every pending Scorched tick at the start of a new round."""
        self.scorchedMovieData = {}
        for suit in list(self.battle.activeSuits):
            suitId = suit.getDoId()
            effectData = self.__consumeCogDebuff(
                suitId, CogStatusEffects.EFFECT_SCORCHED)
            damage = CogStatusEffects.getEffectValue(effectData)
            if damage <= 0 or suit.getHP() <= 0:
                continue

            flags = 0
            if not self.immortalSuits:
                suit.setHP(suit.getHP() - damage)
                if suit.getHP() <= 0:
                    if suit.getSkeleRevives() >= 1:
                        suit.useSkeleRevive()
                        flags |= CogStatusEffects.STATUS_DAMAGE_FLAG_REVIVED
                    else:
                        self.suitLeftBattle(suitId)
                        flags |= CogStatusEffects.STATUS_DAMAGE_FLAG_DIED
            self.scorchedMovieData[suitId] = [damage, flags]
            if self.notify.getDebug():
                self.notify.debug('Scorched deals %d delayed damage to Cog %d (flags %d)' %
                                  (damage, suitId, flags))

    def getScorchedMovieData(self):
        return dict((suitId, list(data))
                    for suitId, data in self.scorchedMovieData.items())

    def getScorchedMovieSuitIds(self):
        return set(self.scorchedMovieData.keys())

    def __calcToonAtkHit(self, attackIndex, atkTargets):
        if len(atkTargets) == 0:
            return (0, 0)
        attack = self.battle.toonAttacks[attackIndex]
        atkTrack, atkLevel = self.__getActualTrackLevel(attack)
        soakedAccuracyBonus = self.__consumeSoakedAccuracyBonus(
            atkTargets, atkTrack)
        if self.tutorialFlag:
            return (1, 95)
        if self.toonsAlways5050:
            roll = random.randint(0, 99)
            if roll < 50:
                return (1, 95)
            else:
                return (0, 0)
        toon = self.battle.getToon(attackIndex)
        if self.toonsAlwaysHit or toon.instantKillMode:
            return (1, 95)
        elif self.toonsAlwaysMiss:
            return (0, 0)
        debug = self.notify.getDebug()
        if atkTrack == NPCSOS:
            return (1, 95)
        if atkTrack == FIRE:
            return (1, 95)
        if atkTrack == TRAP:
            if debug:
                self.notify.debug('Attack is a trap, so it hits regardless')
            attack[TOON_ACCBONUS_COL] = 0
            return (1, 100)
        elif atkTrack == DROP and attack[TOON_TRACK_COL] == NPCSOS:
            unluredSuits = 0
            for tgt in atkTargets:
                if not self.__suitIsLured(tgt.getDoId()):
                    unluredSuits = 1

            if unluredSuits == 0:
                attack[TOON_ACCBONUS_COL] = 1
                return (0, 0)
        elif atkTrack == DROP:
            allLured = True
            for i in range(len(atkTargets)):
                if self.__suitIsLured(atkTargets[i].getDoId()):
                    pass
                else:
                    allLured = False

            if allLured:
                attack[TOON_ACCBONUS_COL] = 1
                return (0, 0)
        elif atkTrack == PETSOS:
            return self.__calculatePetTrickSuccess(attack)
        tgtDef = 0
        numLured = 0
        if atkTrack != HEAL:
            for currTarget in atkTargets:
                thisSuitDef = self.__targetDefense(currTarget, atkTrack)
                if debug:
                    self.notify.debug('Examining suit def for toon attack: ' + str(thisSuitDef))
                tgtDef = min(thisSuitDef, tgtDef)
                if self.__suitIsLured(currTarget.getDoId()):
                    numLured += 1

        # Hammer and Boom are guaranteed to connect whenever at least one of
        # their affected Cogs is lured.  Group attacks use one shared hit roll,
        # so guaranteeing the lured target necessarily guarantees that blast's
        # adjacent targets as well.
        if atkTrack in (HAMMER, BOOM) and numLured > 0:
            if debug:
                self.notify.debug('lured Cog guarantees Hammer/Boom hit')
            attack[TOON_ACCBONUS_COL] = 0
            return (1, 100)

        trackExp = self.__toonTrackExp(attack[TOON_ID_COL], atkTrack)
        for currOtherAtk in self.toonAtkOrder:
            if currOtherAtk != attack[TOON_ID_COL]:
                nextAttack = self.battle.toonAttacks[currOtherAtk]
                nextAtkTrack = self.__getActualTrack(nextAttack)
                if atkTrack == nextAtkTrack and attack[TOON_TGT_COL] == nextAttack[TOON_TGT_COL]:
                    currTrackExp = self.__toonTrackExp(nextAttack[TOON_ID_COL], atkTrack)
                    if debug:
                        self.notify.debug('Examining toon track exp bonus: ' + str(currTrackExp))
                    trackExp = max(currTrackExp, trackExp)

        if debug:
            if atkTrack == HEAL:
                self.notify.debug('Toon attack is a heal, no target def used')
            else:
                self.notify.debug('Suit defense used for toon attack: ' + str(tgtDef))
            self.notify.debug('Toon track exp bonus used for toon attack: ' + str(trackExp))
        if attack[TOON_TRACK_COL] == NPCSOS:
            randChoice = 0
        else:
            randChoice = random.randint(0, 99)
        propAcc = getAvPropAccuracy(atkTrack, atkLevel)
        if atkTrack == LURE:
            treebonus = self.__toonCheckGagBonus(attack[TOON_ID_COL], atkTrack, atkLevel)
            propBonus = self.__checkPropBonus(atkTrack)
            if self.propAndOrganicBonusStack:
                propAcc = 0
                if treebonus:
                    self.notify.debug('using organic bonus lure accuracy')
                    propAcc += AvLureBonusAccuracy[atkLevel]
                if propBonus:
                    self.notify.debug('using prop bonus lure accuracy')
                    propAcc += AvLureBonusAccuracy[atkLevel]
            elif treebonus or propBonus:
                self.notify.debug('using oragnic OR prop bonus lure accuracy')
                propAcc = AvLureBonusAccuracy[atkLevel]
        attackAcc = propAcc + trackExp + tgtDef + soakedAccuracyBonus
        currAtk = self.toonAtkOrder.index(attackIndex)
        if currAtk > 0 and atkTrack != HEAL:
            lure = atkTrack == LURE and (not attackAffectsGroup(atkTrack, atkLevel,
             attack[TOON_TRACK_COL]) and attack[TOON_TGT_COL] in self.successfulLures or attackAffectsGroup(atkTrack, atkLevel, attack[TOON_TRACK_COL]))
            # Same-track gags aimed at the same target share one hit result.
            # Search every earlier attack in this track, since attacks against
            # two Cogs can be interleaved by Toon position and gag level.
            for prevAtkPos in range(currAtk - 1, -1, -1):
                prevAtkId = self.toonAtkOrder[prevAtkPos]
                prevAttack = self.battle.toonAttacks[prevAtkId]
                prevAtkTrack = self.__getActualTrack(prevAttack)
                if atkTrack != prevAtkTrack:
                    continue
                if attack[TOON_TGT_COL] != prevAttack[TOON_TGT_COL] and not lure:
                    continue
                if prevAttack[TOON_ACCBONUS_COL] == 1:
                    if debug:
                        self.notify.debug('DODGE: Toon attack track dodged')
                elif prevAttack[TOON_ACCBONUS_COL] == 0:
                    if debug:
                        self.notify.debug('HIT: Toon attack track hit')
                attack[TOON_ACCBONUS_COL] = prevAttack[TOON_ACCBONUS_COL]
                return (not attack[TOON_ACCBONUS_COL], attackAcc)
        atkAccResult = attackAcc
        if debug:
            self.notify.debug('setting atkAccResult to %d' % atkAccResult)
        acc = attackAcc + self.__calcToonAccBonus(attackIndex)
        wizardBuff = self.wizardHatBuffs.get(attack[TOON_ID_COL])
        if wizardBuff:
            acc += wizardBuff[2]
            if debug:
                self.notify.debug("Wizard's Hat adds %d accuracy points for Toon %d" %
                                  (wizardBuff[2], attack[TOON_ID_COL]))
        if atkTrack != LURE and atkTrack != HEAL:
            if atkTrack != DROP:
                if numLured == len(atkTargets):
                    if debug:
                        self.notify.debug('all targets are lured, attack hits')
                    attack[TOON_ACCBONUS_COL] = 0
                    return (1, 100)
                else:
                    luredRatio = float(numLured) / float(len(atkTargets))
                    accAdjust = 100 * luredRatio
                    if accAdjust > 0 and debug:
                        self.notify.debug(str(numLured) + ' out of ' + str(len(atkTargets)) + ' targets are lured, so adding ' + str(accAdjust) + ' to attack accuracy')
                    acc += accAdjust
            elif numLured == len(atkTargets):
                if debug:
                    self.notify.debug('all targets are lured, attack misses')
                attack[TOON_ACCBONUS_COL] = 0
                return (0, 0)
        if acc > MaxToonAcc:
            acc = MaxToonAcc
        if randChoice < acc:
            if debug:
                self.notify.debug('HIT: Toon attack rolled' + str(randChoice) + 'to hit with an accuracy of' + str(acc))
            attack[TOON_ACCBONUS_COL] = 0
        else:
            if debug:
                self.notify.debug('MISS: Toon attack rolled' + str(randChoice) + 'to hit with an accuracy of' + str(acc))
            attack[TOON_ACCBONUS_COL] = 1
        return (not attack[TOON_ACCBONUS_COL], atkAccResult)

    def __toonTrackExp(self, toonId, track):
        toon = self.battle.getToon(toonId)
        if toon != None:
            toonExpLvl = toon.experience.getExpLevel(track)
            exp = self.AttackExpPerTrack[toonExpLvl]
            if track == HEAL:
                exp = exp * 0.5
            self.notify.debug('Toon track exp: ' + str(toonExpLvl) + ' and resulting acc bonus: ' + str(exp))
            return exp
        else:
            return 0
        return

    def __toonCheckGagBonus(self, toonId, track, level):
        toon = self.battle.getToon(toonId)
        if toon != None:
            return toon.checkGagBonus(track, level)
        else:
            return False
        return

    def __checkPropBonus(self, track):
        result = False
        if self.battle.getInteractivePropTrackBonus() == track:
            result = True
        return result

    def __applyWizardHatDamageBonus(self, toonId, damage):
        buff = self.wizardHatBuffs.get(toonId)
        if not buff or damage <= 0:
            return damage
        boosted = int(math.ceil(float(damage) * (1.0 + float(buff[1]) / 100.0)))
        self.notify.debug("Wizard's Hat boosts Toon %d damage from %d to %d" %
                          (toonId, damage, boosted))
        return boosted

    def __applyProtectionShield(self, damage):
        """Reduce one Cog hit by the active Protection Spell shield percent."""
        if not self.protectionShield or damage <= 0:
            return damage
        reduction = self.protectionShield[1]
        reduced = max(1, int(round(float(damage) * (1.0 - float(reduction) / 100.0))))
        self.notify.debug('Protection Spell reduces Cog damage from %d to %d (-%d%%)' %
                          (damage, reduced, reduction))
        return reduced

    def __applyWizardHat(self, attack):
        toonId = attack[TOON_ID_COL]
        targetId = attack[TOON_TGT_COL]
        if targetId not in self.battle.activeToons or targetId in self.battle.runningToons:
            self.__clearAttack(toonId)
            return
        toon = self.battle.getToon(toonId)
        if toon is None:
            self.__clearAttack(toonId)
            return
        rounds, damageBonus, accuracyBonus = getWizardHatBuff(toon.experience.getExp(MAGIC_TRACK))
        oldBuff = self.wizardHatBuffs.get(targetId)
        if oldBuff:
            rounds = max(rounds, oldBuff[0])
            damageBonus = max(damageBonus, oldBuff[1])
            accuracyBonus = max(accuracyBonus, oldBuff[2])
        self.wizardHatBuffs[targetId] = [rounds, damageBonus, accuracyBonus]
        attack[TOON_ACCBONUS_COL] = 0
        # The Wizard movie uses this otherwise-unused field to keep its visible
        # hat alive for the same number of rounds as the authoritative buff.
        attack[TOON_HPBONUS_COL] = rounds
        targetIndex = self.battle.activeToons.index(targetId)
        if targetIndex < len(attack[TOON_HP_COL]):
            attack[TOON_HP_COL][targetIndex] = 0
        self.notify.debug("Wizard's Hat applied to Toon %d: %d rounds, +%d%% damage, +%d accuracy" %
                          (targetId, rounds, damageBonus, accuracyBonus))

    def __advanceWizardHatBuffs(self):
        for toonId in list(self.wizardHatBuffs.keys()):
            buff = self.wizardHatBuffs[toonId]
            buff[0] -= 1
            if buff[0] <= 0 or toonId not in self.battle.activeToons:
                del self.wizardHatBuffs[toonId]

    def __applyProtectionSpell(self, attack):
        toonId = attack[TOON_ID_COL]
        toon = self.battle.getToon(toonId)
        if toon is None:
            self.__clearAttack(toonId)
            return
        rounds, reduction = getProtectionSpellBuff(toon.experience.getExp(MAGIC_TRACK))
        if self.protectionShield:
            rounds = max(rounds, self.protectionShield[0])
            reduction = max(reduction, self.protectionShield[1])
        self.protectionShield = [rounds, reduction]
        attack[TOON_ACCBONUS_COL] = 0
        # The Protection Spell movie uses this otherwise-unused field to keep its
        # orbiting shield visible for the same number of rounds as the buff.
        attack[TOON_HPBONUS_COL] = rounds
        # This gag heals/damages nobody; zero the caster's Toon-HP slot so it is
        # never read as damage.
        targetId = attack[TOON_TGT_COL]
        if targetId in self.battle.activeToons:
            targetIndex = self.battle.activeToons.index(targetId)
            if targetIndex < len(attack[TOON_HP_COL]):
                attack[TOON_HP_COL][targetIndex] = 0
        self.notify.debug('Protection Spell applied: %d rounds, -%d%% Cog damage' %
                          (rounds, reduction))

    def __advanceProtectionShield(self):
        if not self.protectionShield:
            return
        self.protectionShield[0] -= 1
        if self.protectionShield[0] <= 0:
            self.protectionShield = None

    def __applyStarWand(self, attack):
        """Star Wand (Magic level 1): no damage, applies the jinx on a hit.

        The jinx forces the struck Cog's next N attacks to miss, where N scales
        with the caster's Magic experience (1 fresh / 2 halfway / 3 once the
        level-2 Magic gag is unlocked).  Mirrors the Wizard's Hat dispatch so the
        zero-damage attack keeps its accuracy roll but never routes through the
        damage/bonus pipeline.
        """
        toonId = attack[TOON_ID_COL]
        toon = self.battle.getToon(toonId)
        if toon is None:
            self.__clearAttack(toonId)
            return
        targetList = self.__createToonTargetList(toonId)
        # Zero every HP slot -- the Star Wand never deals damage.
        for i in range(len(attack[TOON_HP_COL])):
            attack[TOON_HP_COL][i] = 0
        atkHit, atkAcc = self.__calcToonAtkHit(toonId, targetList)
        if not atkHit or not targetList:
            # Miss: __calcToonAtkHit set the sidestep flag; carry no jinx length.
            attack[TOON_HPBONUS_COL] = 0
            return
        attacks = getStarWandJinxAttacks(toon.experience.getExp(MAGIC_TRACK))
        for currTarget in targetList:
            try:
                suitId = currTarget.getDoId()
            except Exception:
                continue
            if self.__combatantDead(suitId, toon=0):
                continue
            self.hexedSuits[suitId] = max(self.hexedSuits.get(suitId, 0), attacks)
            if self.notify.getDebug():
                self.notify.debug('Star Wand hexed Cog %d for %d attack(s)' % (suitId, attacks))
        # The client reads this hp-bonus field as "hit, and jinx length"; it also
        # drives how long the on-Cog hex sparkles linger.
        attack[TOON_HPBONUS_COL] = attacks

    def __spendStarWandHex(self, suitId):
        """Consume one jinxed attack once the Cog has taken its (missed) swing."""
        remaining = self.hexedSuits.get(suitId)
        if not remaining:
            return
        remaining -= 1
        if remaining <= 0:
            self.hexedSuits.pop(suitId, None)
        else:
            self.hexedSuits[suitId] = remaining
        if self.notify.getDebug():
            self.notify.debug('Star Wand hex on Cog %d: %d attack(s) left' % (suitId, max(0, remaining)))

    def __applyShrinkRay(self, attack):
        """Shrink Ray (Magic level 6): 0 damage, shrinks the struck Cog on a hit.

        Mirrors the Star Wand dispatch -- the zero-damage attack keeps its
        accuracy roll but never routes through the normal damage pipeline.  On a
        hit the target Cog is shrunk for N rounds: its max HP is cut
        damage-preserving (so real combat damage the team deals still sticks) and
        its outgoing attack damage is reduced by the same percent.  The tier index
        (1..3, or 0 on a miss) rides the otherwise-unused hp-bonus field so the
        client movie knows how far to shrink the Cog and how long to keep it small.
        """
        toonId = attack[TOON_ID_COL]
        toon = self.battle.getToon(toonId)
        if toon is None:
            self.__clearAttack(toonId)
            return
        targetList = self.__createToonTargetList(toonId)
        # Zero every HP slot -- the Shrink Ray never deals normal damage.
        for i in range(len(attack[TOON_HP_COL])):
            attack[TOON_HP_COL][i] = 0
        atkHit, atkAcc = self.__calcToonAtkHit(toonId, targetList)
        if not atkHit or not targetList:
            # Miss: __calcToonAtkHit set the sidestep flag; carry no shrink tier.
            attack[TOON_HPBONUS_COL] = 0
            return
        tierIndex, rounds, reduction, sizePct = getShrinkRayDebuff(toon.experience.getExp(MAGIC_TRACK))
        appliedTier = 0
        for currTarget in targetList:
            try:
                suitId = currTarget.getDoId()
            except Exception:
                continue
            if self.__combatantDead(suitId, toon=0):
                continue
            # Refresh to the strongest active shrink (max-merge, no compounding).
            newRounds, newReduction = rounds, reduction
            existing = self.shrunkSuits.get(suitId)
            if existing:
                newRounds = max(newRounds, existing[0])
                newReduction = max(newReduction, existing[1])
            self.shrunkSuits[suitId] = [newRounds, newReduction]
            self.__applyShrinkSuitHp(currTarget, newReduction)
            appliedTier = tierIndex
            if self.notify.getDebug():
                self.notify.debug('Shrink Ray shrank Cog %d for %d round(s), -%d%% HP/atk'
                                  % (suitId, newRounds, newReduction))
        attack[TOON_HPBONUS_COL] = appliedTier

    def __shrinkSuitBaseMaxHp(self, suit):
        """A Cog's true max HP, including its stable roll and form bonus."""
        try:
            return int(suit.calculateBalancedMaxHP())
        except Exception:
            return max(1, int(getattr(suit, 'maxHP', 1)))

    def __applyShrinkSuitHp(self, suit, reduction):
        """Lower a Cog's max HP to (100-reduction)% of its true base, preserving
        the damage it has already taken (so real combat damage still sticks).

        Applied internally on the AI only -- the round-start b_setHP resync and
        the client's shrink movie carry the change to the clients.
        """
        base = self.__shrinkSuitBaseMaxHp(suit)
        dmgTaken = max(0, int(getattr(suit, 'maxHP', base)) - int(getattr(suit, 'currHP', base)))
        newMax = max(1, int(round(base * (100 - reduction) / 100.0)))
        suit.maxHP = newMax
        suit.currHP = max(1, newMax - dmgTaken)

    def __restoreShrunkSuit(self, suitId):
        """Grow a Cog back to its true max HP, preserving damage taken."""
        suit = self.battle.findSuit(suitId)
        if suit is None:
            return
        base = self.__shrinkSuitBaseMaxHp(suit)
        dmgTaken = max(0, int(getattr(suit, 'maxHP', base)) - int(getattr(suit, 'currHP', base)))
        suit.maxHP = base
        suit.currHP = max(1, base - dmgTaken)

    def __applyShrinkAttackReduction(self, damage, suitId):
        """Cut one Cog attack by the active Shrink Ray reduction percent."""
        entry = self.shrunkSuits.get(suitId)
        if not entry or damage <= 0:
            return damage
        reduction = entry[1]
        reduced = max(1, int(round(float(damage) * (1.0 - float(reduction) / 100.0))))
        if self.notify.getDebug():
            self.notify.debug('Shrink Ray reduces Cog %d damage from %d to %d (-%d%%)'
                              % (suitId, damage, reduced, reduction))
        return reduced

    def __advanceShrunkSuits(self):
        """Tick every shrunk Cog down one round; restore size/HP on expiry."""
        for suitId in list(self.shrunkSuits.keys()):
            entry = self.shrunkSuits[suitId]
            entry[0] -= 1
            if entry[0] <= 0 or self.battle.findSuit(suitId) is None:
                self.__restoreShrunkSuit(suitId)
                del self.shrunkSuits[suitId]

    def __applyWitchesCauldron(self, attack):
        toonId = attack[TOON_ID_COL]
        toon = self.battle.getToon(toonId)
        if toon is None:
            self.__clearAttack(toonId)
            return
        # The cauldron restocks gags and deals no damage.  Roll a seed now and
        # stash it in the otherwise-unused hp-bonus field: the authoritative
        # restock (DistributedBattleBaseAI.__movieDone) and every client's
        # shower movie both reproduce the same gag set from this one number.
        # The hp-bonus field ships as a signed int16 in setMovie, so keep the
        # seed inside its positive range (plenty of entropy for the roll).
        seed = random.randint(1, 32767)
        attack[TOON_ACCBONUS_COL] = 0
        attack[TOON_HPBONUS_COL] = seed
        # Target is the caster (a Toon); zero their Toon-HP slot so nothing ever
        # reads it as damage.
        targetId = attack[TOON_TGT_COL]
        if targetId in self.battle.activeToons:
            targetIndex = self.battle.activeToons.index(targetId)
            if targetIndex < len(attack[TOON_HP_COL]):
                attack[TOON_HP_COL][targetIndex] = 0
        self.notify.debug('Witches Cauldron cast by Toon %d (restock seed %d)' % (toonId, seed))

    def __applyMagicLamp(self, attack):
        """Magic Lamp (Magic level 5): rub it and one weighted wish resolves.

        The outcome table slides with the caster's Magic experience (see
        getMagicLampOdds).  The rolled outcome code ships to the clients in the
        otherwise-unused hp-bonus field; the heal and jellybean payouts are
        committed by DistributedBattleBaseAI.__movieDone, while the skip-turn
        and revive effects are recorded here where they are enforced.
        """
        toonId = attack[TOON_ID_COL]
        toon = self.battle.getToon(toonId)
        if toon is None:
            self.__clearAttack(toonId)
            return
        outcome = rollMagicLampOutcome(toon.experience.getExp(MAGIC_TRACK))
        attack[TOON_ACCBONUS_COL] = 0
        attack[TOON_HPBONUS_COL] = outcome
        # This gag never reads its HP slots as damage; zero them all.
        for i in range(len(attack[TOON_HP_COL])):
            attack[TOON_HP_COL][i] = 0
        if outcome == MAGIC_LAMP_OUTCOME_SKIP:
            for suit in self.battle.activeSuits:
                suitId = getattr(suit, 'doId', None)
                if suitId is None or self.__combatantDead(suitId, toon=0):
                    continue
                if (self.battle.pendingSuits.count(suit) > 0 or
                        self.battle.joiningSuits.count(suit) > 0):
                    continue
                self.magicLampSkippedSuits.add(suitId)
            self.notify.debug('Magic Lamp: Toon %d dazed Cogs %s this round' %
                              (toonId, sorted(self.magicLampSkippedSuits)))
        elif outcome == MAGIC_LAMP_OUTCOME_REVIVE:
            # Single, non-stacking charge for the rest of the battle.
            self.magicLampReviveBuffs[toonId] = 1
            self.notify.debug('Magic Lamp: Toon %d gained the revive wish' % toonId)
        else:
            self.notify.debug('Magic Lamp: Toon %d rolled outcome %d' % (toonId, outcome))

    def getMagicLampRevivedToon(self, toonId):
        """Laff the Toon was revived to this round, or None if they were not."""
        return self.magicLampRevivedToons.get(toonId)

    def __applyMagicMirror(self, attack):
        """Apply a self-only Magic Mirror with XP-scaled duration and odds."""
        toonId = attack[TOON_ID_COL]
        toon = self.battle.getToon(toonId)
        if toon is None:
            self.__clearAttack(toonId)
            return
        # Magic Mirror always protects its caster.  Force the target here so a
        # stale/custom client cannot put the persistent prop on another Toon.
        attack[TOON_TGT_COL] = toonId
        rounds, chance = getMagicMirrorBuff(toon.experience.getExp(MAGIC_TRACK))
        oldMirror = self.magicMirrors.get(toonId)
        if oldMirror:
            rounds = max(rounds, oldMirror[0])
            chance = max(chance, oldMirror[1])
        self.magicMirrors[toonId] = [rounds, chance]
        attack[TOON_ACCBONUS_COL] = 0
        # The client needs only the lifetime; reflection outcomes are carried on
        # the individual Cog attack records.
        attack[TOON_HPBONUS_COL] = rounds
        for i in range(len(attack[TOON_HP_COL])):
            attack[TOON_HP_COL][i] = 0
        self.notify.debug('Magic Mirror applied to Toon %d: %d rounds, %d%% reflect' %
                          (toonId, rounds, chance))

    def __setMagicalSealMovieData(self, state, rounds, suitIds, damages=None, flags=None):
        suitIds = [int(suitId) for suitId in suitIds]
        self.magicalSealMovieState = int(state)
        self.magicalSealMovieRounds = max(0, int(rounds))
        self.magicalSealMovieSuitIds = suitIds
        self.magicalSealMovieDamages = list(damages or ([0] * len(suitIds)))
        self.magicalSealMovieFlags = list(flags or ([0] * len(suitIds)))

    def getMagicalSealMovieData(self):
        """Movie state appended to the battle packet for the current round."""
        return (self.magicalSealMovieState,
                self.magicalSealMovieRounds,
                self.magicalSealMovieSuitIds[:],
                self.magicalSealMovieDamages[:],
                self.magicalSealMovieFlags[:])

    def __activeMagicalSealSuitIds(self):
        state = self.magicalSeal
        if not state:
            return []
        sealed = state.get('sealed', set())
        result = []
        for suit in self.battle.activeSuits:
            suitId = suit.getDoId()
            if suitId in sealed:
                result.append(suitId)
        return result

    def __applyMagicalSeal(self, attack):
        """Stamp every current Cog with the two-round delayed-damage seal."""
        toonId = attack[TOON_ID_COL]
        toon = self.battle.getToon(toonId)
        if toon is None:
            self.__clearAttack(toonId)
            return
        rounds, percent = getMagicalSealBuff(toon.experience.getExp(MAGIC_TRACK))
        sealed = set()
        for suit in self.battle.activeSuits:
            if suit.getHP() > 0:
                sealed.add(suit.getDoId())
        if self.magicalSeal:
            old = self.magicalSeal
            old['rounds'] = max(int(old.get('rounds', 0)), rounds)
            old['percent'] = max(int(old.get('percent', 0)), percent)
            old.setdefault('sealed', set()).update(sealed)
        else:
            self.magicalSeal = {
                'rounds': rounds,
                'percent': percent,
                'sealed': sealed,
                'stored': {},
            }
        self.magicalSealActivatedThisRound = True
        attack[TOON_ACCBONUS_COL] = 0
        # The client uses hp-bonus to announce the caster's exact storage rate.
        attack[TOON_HPBONUS_COL] = percent
        for i in range(len(attack[TOON_HP_COL])):
            attack[TOON_HP_COL][i] = 0
        suitIds = self.__activeMagicalSealSuitIds()
        self.__setMagicalSealMovieData(MAGICAL_SEAL_MOVIE_ACTIVE,
                                       self.magicalSeal['rounds'], suitIds)
        self.notify.debug('Magical Seal cast by Toon %d: %d rounds at %d%% on %s' %
                          (toonId, rounds, percent, sorted(sealed)))

    def __recordMagicalSealDamage(self, suit, damage):
        state = self.magicalSeal
        if (not state or self.magicalSealActivatedThisRound or damage <= 0 or
                self.immortalSuits):
            return
        suitId = suit.getDoId()
        if suitId not in state.get('sealed', set()):
            return
        stored = state.setdefault('stored', {})
        stored[suitId] = stored.get(suitId, 0.0) + float(damage) * state['percent']
        if self.notify.getDebug():
            self.notify.debug('Magical Seal stores %.2f numerator damage on Cog %d' %
                              (stored[suitId], suitId))

    def __applyGrandFinale(self, attack):
        """Transform and permanently remove every living Cog in the battle.

        This is not conventional HP damage.  Clear remaining revives before
        setting HP to zero so Version 2.0 Cogs cannot reveal a Skelecog after
        the transformation movie.  maxSkeleRevives is intentionally preserved
        for the reward and ToonTask record.
        """
        toonId = attack[TOON_ID_COL]
        if self.battle.getToon(toonId) is None:
            self.__clearAttack(toonId)
            return
        attack[TOON_ACCBONUS_COL] = 0
        attack[TOON_HPBONUS_COL] = 0
        attack[SUIT_REVIVE_COL] = 0
        for i in range(len(attack[TOON_HP_COL])):
            attack[TOON_HP_COL][i] = 0
            attack[TOON_KBBONUS_COL][i] = 0

        removed = []
        for position, suit in enumerate(self.battle.activeSuits):
            if position >= len(attack[TOON_HP_COL]) or suit.getHP() <= 0:
                continue
            suitId = suit.getDoId()
            currentHp = max(1, int(suit.getHP()))
            hadRevives = bool(getattr(suit, 'getMaxSkeleRevives', lambda: 0)())
            isV2 = bool(getattr(suit, 'getV2Cog', lambda: 0)()) or hadRevives
            if isV2:
                self.grandFinaleV2SuitIds.add(suitId)
            if getattr(suit, 'setSkeleRevives', None):
                suit.setSkeleRevives(0)
            attack[TOON_HP_COL][position] = currentHp
            attack[SUIT_DIED_COL] |= 1 << position
            if self.immortalSuits:
                attack[TOON_HP_COL][position] = 0
                attack[SUIT_DIED_COL] &= ~(1 << position)
                continue
            suit.setHP(0)
            self.suitLeftBattle(suitId)
            removed.append(suitId)
        self.notify.debug('Grand Finale cast by Toon %d; transformed Cogs %s' %
                          (toonId, removed))

    def grandFinaleCountsAsSkelecog(self, suitId):
        return int(suitId) in self.grandFinaleV2SuitIds

    def __releaseMagicalSeal(self):
        state = self.magicalSeal
        if not state:
            return
        sealed = state.get('sealed', set())
        stored = state.get('stored', {})
        alive = []
        for suit in self.battle.activeSuits:
            if suit.getDoId() in sealed and suit.getHP() > 0:
                alive.append(suit)

        rounded = {}
        for suitId in sealed:
            # Round half-up once, at release, after both rounds have accumulated.
            rounded[suitId] = int(math.floor(float(stored.get(suitId, 0.0)) / 100.0 + 0.5))
        aliveIds = [suit.getDoId() for suit in alive]
        orphanDamage = sum(rounded.get(suitId, 0)
                           for suitId in sealed if suitId not in aliveIds)
        damages = [rounded.get(suitId, 0) for suitId in aliveIds]
        if alive and orphanDamage > 0:
            share, remainder = divmod(orphanDamage, len(alive))
            for index in range(len(damages)):
                damages[index] += share + (1 if index < remainder else 0)

        flags = []
        for suit, damage in zip(alive, damages):
            flag = 0
            if damage > 0 and not self.immortalSuits:
                suit.setHP(suit.getHP() - damage)
                if suit.getHP() <= 0:
                    if suit.getSkeleRevives() >= 1:
                        suit.useSkeleRevive()
                        flag |= MAGICAL_SEAL_FLAG_REVIVED
                    else:
                        self.suitLeftBattle(suit.getDoId())
                        flag |= MAGICAL_SEAL_FLAG_DIED
            flags.append(flag)
            if self.notify.getDebug():
                self.notify.debug('Magical Seal releases %d damage into Cog %d (flag %d)' %
                                  (damage, suit.getDoId(), flag))

        self.__setMagicalSealMovieData(MAGICAL_SEAL_MOVIE_RELEASE, 0,
                                       aliveIds, damages, flags)
        self.magicalSeal = None

    def __finishMagicalSealRound(self):
        state = self.magicalSeal
        if not state:
            return
        if self.magicalSealActivatedThisRound:
            return
        state['rounds'] = max(0, int(state.get('rounds', 0)) - 1)
        if state['rounds'] <= 0:
            self.__releaseMagicalSeal()
            return
        self.__setMagicalSealMovieData(MAGICAL_SEAL_MOVIE_ACTIVE,
                                       state['rounds'], self.__activeMagicalSealSuitIds())

    def __advanceMagicMirrors(self):
        for toonId in list(self.magicMirrors.keys()):
            mirror = self.magicMirrors[toonId]
            mirror[0] -= 1
            if mirror[0] <= 0 or toonId not in self.battle.activeToons:
                del self.magicMirrors[toonId]

    def __magicMirrorReflects(self, toonId):
        mirror = self.magicMirrors.get(toonId)
        if not mirror:
            return False
        chance = max(0, min(100, int(mirror[1])))
        reflected = random.randint(0, 99) < chance
        if self.notify.getDebug():
            self.notify.debug('Magic Mirror on Toon %d %s (%d%% chance)' %
                              (toonId, 'reflects' if reflected else 'does not reflect', chance))
        return reflected

    def __applyMagicMirrorDamage(self, attackIndex, damage):
        """Damage the attacking Cog once with the sum reflected by this attack."""
        if damage <= 0 or self.immortalSuits:
            return
        attack = self.battle.suitAttacks[attackIndex]
        suit = self.battle.findSuit(attack[SUIT_ID_COL])
        if suit is None:
            return
        suit.setHP(suit.getHP() - damage)
        if self.notify.getDebug():
            self.notify.debug('Magic Mirror reflects %d damage into Cog %d' %
                              (damage, suit.getDoId()))
        if suit.getHP() > 0:
            return
        if suit.getSkeleRevives() >= 1:
            suit.useSkeleRevive()
            attack[SUIT_BEFORE_TOONS_COL] |= SUIT_MAGIC_MIRROR_REVIVED
        else:
            self.suitLeftBattle(suit.getDoId())
            attack[SUIT_BEFORE_TOONS_COL] |= SUIT_MAGIC_MIRROR_DIED

    def __targetDefense(self, suit, atkTrack):
        if atkTrack == HEAL:
            return 0
        suitDef = SuitBattleGlobals.SuitAttributes[suit.dna.name]['def'][suit.getLevel()]
        return -suitDef

    def __isAdjacentGroupDrop(self, track, level):
        try:
            return track == DROP_TRACK and level >= 0 and level < len(AvProps[DROP_TRACK]) and AvProps[DROP_TRACK][level] == 'gagshop-sign'
        except Exception:
            return 0

    def __getAdjacentGroupDropTargets(self, attack):
        activeSuits = list(self.battle.activeSuits)
        if not activeSuits:
            return []
        try:
            centerIndex = int(attack[TOON_TGT_COL])
        except Exception:
            centerIndex = 0
        if centerIndex < 0:
            centerIndex = 0
        elif centerIndex >= len(activeSuits):
            centerIndex = len(activeSuits) - 1
        targetList = []
        for offset in (-1, 0, 1):
            targetIndex = centerIndex + offset
            if targetIndex < 0 or targetIndex >= len(activeSuits):
                continue
            suit = activeSuits[targetIndex]
            if suit not in targetList:
                targetList.append(suit)
        return targetList

    def __isShippingContainerDrop(self, track, level):
        try:
            return track == DROP_TRACK and level >= 0 and level < len(AvProps[DROP_TRACK]) and AvProps[DROP_TRACK][level] == 'shipping-container'
        except Exception:
            return 0

    def __isFlunkyLure(self, track, level):
        try:
            return track == LURE_TRACK and level >= 0 and level < len(AvProps[LURE_TRACK]) and AvProps[LURE_TRACK][level] == 'flunkylure'
        except Exception:
            return 0

    def __isGasCanBoom(self, track, level):
        try:
            return track == BOOM_TRACK and level >= 0 and level < len(AvProps[BOOM_TRACK]) and AvProps[BOOM_TRACK][level] == 'gascan'
        except Exception:
            return 0

    def __isClassicBombBoom(self, track, level):
        # The Classic Bomb aims at one Cog and splashes onto its immediate
        # neighbors -- the same adjacency set as the Gas Can.
        try:
            return track == BOOM_TRACK and level >= 0 and level < len(AvProps[BOOM_TRACK]) and AvProps[BOOM_TRACK][level] == 'bomb'
        except Exception:
            return 0

    def __getSelectedSuitIndex(self, attack, activeSuits):
        try:
            selectedSuit = self.battle.findSuit(attack[TOON_TGT_COL])
            if selectedSuit in activeSuits:
                return activeSuits.index(selectedSuit)
        except Exception:
            pass
        try:
            selectedIndex = int(attack[TOON_TGT_COL])
        except Exception:
            selectedIndex = 0
        return min(max(selectedIndex, 0), max(len(activeSuits) - 1, 0))

    def __getFlunkyLureTargets(self, attack):
        # The player selects the primary Cog.  Add its immediate right-hand
        # neighbor when possible, otherwise fall back to its left-hand neighbor.
        activeSuits = list(self.battle.activeSuits)
        if not activeSuits:
            return []
        centerIndex = self.__getSelectedSuitIndex(attack, activeSuits)
        targetList = [activeSuits[centerIndex]]
        if centerIndex + 1 < len(activeSuits):
            targetList.append(activeSuits[centerIndex + 1])
        elif centerIndex - 1 >= 0:
            targetList.append(activeSuits[centerIndex - 1])
        return targetList

    def __getGasCanTargets(self, attack):
        """Return the selected Cog and only its immediate battle neighbors."""
        activeSuits = list(self.battle.activeSuits)
        if not activeSuits:
            return []
        centerIndex = self.__getSelectedSuitIndex(attack, activeSuits)
        targetList = []
        for offset in (-1, 0, 1):
            targetIndex = centerIndex + offset
            if targetIndex < 0 or targetIndex >= len(activeSuits):
                continue
            targetList.append(activeSuits[targetIndex])
        return targetList

    def __isGasCanSecondaryTarget(self, attack, target):
        activeSuits = list(self.battle.activeSuits)
        if not activeSuits:
            return False
        centerIndex = self.__getSelectedSuitIndex(attack, activeSuits)
        return target is not activeSuits[centerIndex]

    def __getShippingContainerDropTargets(self, attack):
        # The Shipping Container hits up to three adjacent Cogs, centered on
        # the selected Cog when possible and shifted inward at battle edges.
        activeSuits = list(self.battle.activeSuits)
        if not activeSuits:
            return []
        centerIndex = self.__getSelectedSuitIndex(attack, activeSuits)
        startIndex = min(max(centerIndex - 1, 0), max(len(activeSuits) - 3, 0))
        endIndex = min(startIndex + 3, len(activeSuits))
        targetList = []
        for targetIndex in range(startIndex, endIndex):
            suit = activeSuits[targetIndex]
            if suit not in targetList:
                targetList.append(suit)
        return targetList

    def __createToonTargetList(self, attackIndex):
        attack = self.battle.toonAttacks[attackIndex]
        atkTrack, atkLevel = self.__getActualTrackLevel(attack)
        targetList = []
        if atkTrack == NPCSOS:
            return targetList
        if gagTargetsToon(atkTrack, atkLevel):
            target = attack[TOON_TGT_COL]
            if target in self.battle.activeToons:
                targetList.append(target)
            return targetList
        if not attackAffectsGroup(atkTrack, atkLevel, attack[TOON_TRACK_COL]):
            if atkTrack == HEAL:
                target = attack[TOON_TGT_COL]
            else:
                target = self.battle.findSuit(attack[TOON_TGT_COL])
            if target != None:
                targetList.append(target)
        else:
            if atkTrack == HEAL or atkTrack == PETSOS:
                if attack[TOON_TRACK_COL] == NPCSOS or atkTrack == PETSOS:
                    targetList = self.battle.activeToons
                elif gagHealsCaster(atkTrack, atkLevel):
                    targetList = list(self.battle.activeToons)
                else:
                    for currToon in self.battle.activeToons:
                        if attack[TOON_ID_COL] != currToon:
                            targetList.append(currToon)

            elif self.__isGasCanBoom(atkTrack, atkLevel):
                targetList = self.__getGasCanTargets(attack)
            elif self.__isClassicBombBoom(atkTrack, atkLevel):
                targetList = self.__getGasCanTargets(attack)
            elif self.__isAdjacentGroupDrop(atkTrack, atkLevel):
                targetList = self.__getAdjacentGroupDropTargets(attack)
            elif self.__isShippingContainerDrop(atkTrack, atkLevel):
                targetList = self.__getShippingContainerDropTargets(attack)
            elif self.__isFlunkyLure(atkTrack, atkLevel):
                targetList = self.__getFlunkyLureTargets(attack)
            else:
                targetList = self.battle.activeSuits
                maxTargets = getGagMaxTargets(atkTrack, atkLevel, None)
                if maxTargets is not None and maxTargets > 0:
                    targetList = targetList[:maxTargets]
        return targetList

    def __prevAtkTrack(self, attackerId, toon=1):
        if toon:
            prevAtkIdx = self.toonAtkOrder.index(attackerId) - 1
            if prevAtkIdx >= 0:
                prevAttackerId = self.toonAtkOrder[prevAtkIdx]
                attack = self.battle.toonAttacks[prevAttackerId]
                return self.__getActualTrack(attack)
            else:
                return NO_ATTACK

    def getSuitTrapType(self, suitId):
        if suitId in self.traps:
            if self.traps[suitId][0] == self.TRAP_CONFLICT:
                return NO_TRAP
            else:
                return self.traps[suitId][0]
        else:
            return NO_TRAP

    def __suitTrapDamage(self, suitId):
        if suitId in self.traps:
            return self.traps[suitId][2]
        else:
            return 0

    def addTrainTrapForJoiningSuit(self, suitId):
        self.notify.debug('addTrainTrapForJoiningSuit suit=%d self.traps=%s' % (suitId, self.traps))
        trapInfoToUse = None
        for trapInfo in list(self.traps.values()):
            if trapInfo[0] == UBER_GAG_LEVEL_INDEX:
                trapInfoToUse = trapInfo
                break

        if trapInfoToUse:
            self.traps[suitId] = trapInfoToUse
        else:
            self.notify.warning('huh we did not find a train trap?')
        return

    def __addSuitGroupTrap(self, suitId, trapLvl, attackerId, allSuits, npcDamage=0):
        if npcDamage == 0:
            if suitId in self.traps:
                if self.traps[suitId][0] == self.TRAP_CONFLICT:
                    pass
                else:
                    self.traps[suitId][0] = self.TRAP_CONFLICT
                for suit in allSuits:
                    id = suit.doId
                    if id in self.traps:
                        self.traps[id][0] = self.TRAP_CONFLICT
                    else:
                        self.traps[id] = [
                         self.TRAP_CONFLICT, 0, 0]

            else:
                toon = self.battle.getToon(attackerId)
                organicBonus = toon.checkGagBonus(TRAP, trapLvl)
                propBonus = self.__checkPropBonus(TRAP)
                damage = getAvPropDamage(TRAP, trapLvl, toon.experience.getExp(TRAP), organicBonus, propBonus, self.propAndOrganicBonusStack)
                damage = self.__applyWizardHatDamageBonus(attackerId, damage)
                if self.itemIsCredit(TRAP, trapLvl):
                    self.traps[suitId] = [
                     trapLvl, attackerId, damage]
                else:
                    self.traps[suitId] = [trapLvl, 0, damage]
                self.notify.debug('calling __addLuredSuitsDelayed')
                self.__addLuredSuitsDelayed(attackerId, targetId=-1, ignoreDamageCheck=True)
        else:
            if suitId in self.traps:
                if self.traps[suitId][0] == self.TRAP_CONFLICT:
                    self.traps[suitId] = [
                     trapLvl, 0, npcDamage]
            else:
                if not self.__suitIsLured(suitId):
                    self.traps[suitId] = [
                     trapLvl, 0, npcDamage]

    def __addSuitTrap(self, suitId, trapLvl, attackerId, npcDamage=0):
        if npcDamage == 0:
            if suitId in self.traps:
                if self.traps[suitId][0] == self.TRAP_CONFLICT:
                    pass
                else:
                    self.traps[suitId][0] = self.TRAP_CONFLICT
            else:
                toon = self.battle.getToon(attackerId)
                organicBonus = toon.checkGagBonus(TRAP, trapLvl)
                propBonus = self.__checkPropBonus(TRAP)
                damage = getAvPropDamage(TRAP, trapLvl, toon.experience.getExp(TRAP), organicBonus, propBonus, self.propAndOrganicBonusStack)
                damage = self.__applyWizardHatDamageBonus(attackerId, damage)
                if self.itemIsCredit(TRAP, trapLvl):
                    self.traps[suitId] = [
                     trapLvl, attackerId, damage]
                else:
                    self.traps[suitId] = [trapLvl, 0, damage]
        else:
            if suitId in self.traps:
                if self.traps[suitId][0] == self.TRAP_CONFLICT:
                    self.traps[suitId] = [
                     trapLvl, 0, npcDamage]
            else:
                if not self.__suitIsLured(suitId):
                    self.traps[suitId] = [
                     trapLvl, 0, npcDamage]

    def __removeSuitTrap(self, suitId):
        if suitId in self.traps:
            del self.traps[suitId]

    def __clearTrapCreator(self, creatorId, suitId=None):
        if suitId == None:
            for currTrap in list(self.traps.keys()):
                if creatorId == self.traps[currTrap][1]:
                    self.traps[currTrap][1] = 0

        elif suitId in self.traps:
            self.traps[suitId][1] = 0
        return

    def __trapCreator(self, suitId):
        if suitId in self.traps:
            return self.traps[suitId][1]
        else:
            return 0

    def __initTraps(self):
        self.trainTrapTriggered = False
        keysList = list(self.traps.keys())
        for currTrap in keysList:
            if self.traps[currTrap][0] == self.TRAP_CONFLICT:
                del self.traps[currTrap]

    def __calculatePlayerGagDamage(self, toonId, track, level):
        toon = self.battle.getToon(toonId)
        if toon is None:
            return 0
        organicBonus = toon.checkGagBonus(track, level)
        propBonus = self.__checkPropBonus(track)
        damage = getAvPropDamage(
            track, level, toon.experience.getExp(track), organicBonus,
            propBonus, self.propAndOrganicBonusStack)
        if track != HEAL:
            damage = self.__applyWizardHatDamageBonus(toonId, damage)
        return int(damage)

    def __getHighestLureLevel(self, suitId):
        if not self.__suitIsLured(suitId):
            return 0
        lureInfo = self.currentlyLuredSuits[suitId][3]
        levels = [info[0] for info in lureInfo.values() if info]
        return max(levels) if levels else 0

    def __setAttackRecoilRecipients(self, attack, recipients):
        toonMask = 0
        for toonId in set(recipients):
            if toonId in self.battle.activeToons:
                toonMask |= 1 << self.battle.activeToons.index(toonId)
        attack[SUIT_DIED_COL], attack[SUIT_REVIVE_COL] = encodeToonRecoilMask(
            attack[SUIT_DIED_COL], attack[SUIT_REVIVE_COL], toonMask)
        return toonMask

    def __addGagRecoil(self, toonId, damage):
        damage = max(0, int(damage))
        if damage <= 0 or toonId not in self.battle.activeToons:
            return
        if self.__getToonHp(toonId) <= 0:
            return
        self.gagRecoilDamages[toonId] = \
            self.gagRecoilDamages.get(toonId, 0) + damage
        self.toonHPAdjusts[toonId] = self.toonHPAdjusts.get(toonId, 0) - damage
        self.notify.debug('gag recoil: toon %d takes %d damage' % (toonId, damage))

    def getGagRecoilDamages(self):
        return dict(self.gagRecoilDamages)

    def getHammerLuredHeals(self):
        return dict(self.hammerLuredHeals)

    def __applyHammerLuredHeal(self, attack, toonId):
        ratio = getGagLuredHealRatio(HAMMER)
        luredTargetIds = self.hammerLuredTargets.get(toonId, set())
        if ratio <= 0.0 or not luredTargetIds:
            return 0
        targets = self.__getToonTargets(attack)
        selectedTargets = self.__createToonTargetList(toonId)
        hpBonus = max(0, int(attack[TOON_HPBONUS_COL]))
        totalDamage = 0
        for position, target in enumerate(targets):
            if target.getDoId() not in luredTargetIds:
                continue
            if position >= len(attack[TOON_HP_COL]):
                continue
            baseDamage = max(0, int(attack[TOON_HP_COL][position]))
            if baseDamage <= 0:
                continue
            kbDamage = 0
            if position < len(attack[TOON_KBBONUS_COL]):
                kbDamage = max(0, int(attack[TOON_KBBONUS_COL][position]))
            teamBonus = hpBonus if target in selectedTargets else 0
            totalDamage += baseDamage + kbDamage + teamBonus
        if totalDamage <= 0:
            return 0
        heal = int(math.ceil(float(totalDamage) * ratio))
        currentHp = self.__getToonHp(toonId)
        maxHp = self.__getToonMaxHp(toonId)
        heal = min(heal, max(0, maxHp - currentHp))
        if heal <= 0:
            return 0
        self.toonHPAdjusts[toonId] = self.toonHPAdjusts.get(toonId, 0) + heal
        self.hammerLuredHeals[toonId] = self.hammerLuredHeals.get(toonId, 0) + heal
        self.notify.debug('lured Hammer heal: toon %d restores %d laff from %d damage' %
                          (toonId, heal, totalDamage))
        return heal

    def __applyHammerMissRecoil(self, attack, toonId, level):
        ratio = getGagMissDamageRatio(HAMMER)
        if ratio <= 0.0:
            return
        intendedDamage = self.__calculatePlayerGagDamage(toonId, HAMMER, level)
        recoilDamage = int(math.ceil(float(intendedDamage) * ratio))
        if recoilDamage <= 0:
            return
        self.__setAttackRecoilRecipients(attack, [toonId])
        # A missed Hammer cannot receive a same-track HP bonus, so the otherwise
        # unused negative hp-bonus value carries the exact recoil to the client.
        attack[TOON_HPBONUS_COL] = -recoilDamage

    def __recordBoomBackfireTarget(self, toonId, targetId, damage):
        data = self.boomBackfireData.setdefault(toonId, {
            'recipients': set([toonId]),
            'hits': [],
        })
        data['recipients'].update(self.__getLurers(targetId))
        data['hits'].append((int(damage), self.__getHighestLureLevel(targetId)))

    def __finalizeBoomBackfire(self, toonId, attack):
        data = self.boomBackfireData.get(toonId)
        ratio = getGagLuredBackfireRatio(BOOM)
        if not data or ratio <= 0.0:
            return
        largestFinalDamage = 0
        for baseDamage, lureLevel in data['hits']:
            lureBonus = int(math.ceil(
                float(baseDamage) * getLureKnockbackBonus(lureLevel) * 0.01))
            largestFinalDamage = max(largestFinalDamage, baseDamage + lureBonus)
        recoilDamage = int(math.ceil(float(largestFinalDamage) * ratio))
        if recoilDamage <= 0:
            return
        recipients = [recipientId for recipientId in data['recipients']
                      if recipientId in self.battle.activeToons]
        self.__setAttackRecoilRecipients(attack, recipients)
        # In the common single-Boom case, hp-bonus is otherwise unused.  A
        # negative value carries the exact recoil amount to the client without
        # changing the distributed battle protocol.  Same-track combo bonuses
        # retain their normal positive value and are inferred client-side.
        if attack[TOON_HPBONUS_COL] <= 0:
            attack[TOON_HPBONUS_COL] = -recoilDamage
        for recipient in recipients:
            self.__addGagRecoil(recipient, recoilDamage)

    def __calcToonAtkHp(self, toonId):
        attack = self.battle.toonAttacks[toonId]
        atkTrack, atkLevel, atkHp = self.__getActualTrackLevelHp(attack)
        if isStarWandGag(atkTrack, atkLevel):
            self.__applyStarWand(attack)
            return
        if isWizardHatGag(atkTrack, atkLevel):
            self.__applyWizardHat(attack)
            return
        if isProtectionSpellGag(atkTrack, atkLevel):
            self.__applyProtectionSpell(attack)
            return
        if isWitchesCauldronGag(atkTrack, atkLevel):
            self.__applyWitchesCauldron(attack)
            return
        if isMagicLampGag(atkTrack, atkLevel):
            self.__applyMagicLamp(attack)
            return
        if isMagicMirrorGag(atkTrack, atkLevel):
            self.__applyMagicMirror(attack)
            return
        if isShrinkRayGag(atkTrack, atkLevel):
            self.__applyShrinkRay(attack)
            return
        if isMagicalSealGag(atkTrack, atkLevel):
            self.__applyMagicalSeal(attack)
            return
        if isGrandFinaleGag(atkTrack, atkLevel):
            self.__applyGrandFinale(attack)
            return
        targetList = self.__createToonTargetList(toonId)
        atkHit, atkAcc = self.__calcToonAtkHit(toonId, targetList)
        if not atkHit and atkTrack != HEAL:
            if atkTrack == HAMMER:
                self.__applyHammerMissRecoil(attack, toonId, atkLevel)
            return
        validTargetAvail = 0
        lureDidDamage = 0
        currLureId = -1
        for currTarget in range(len(targetList)):
            attackLevel = -1
            attackTrack = None
            attackDamage = 0
            toonTarget = 0
            targetLured = 0
            if atkTrack == HEAL or atkTrack == PETSOS:
                targetId = targetList[currTarget]
                toonTarget = 1
            else:
                targetId = targetList[currTarget].getDoId()
            if atkTrack == LURE:
                if self.getSuitTrapType(targetId) == NO_TRAP:
                    if self.notify.getDebug():
                        self.notify.debug('Suit lured, but no trap exists')
                    if self.SUITS_UNLURED_IMMEDIATELY:
                        if not self.__suitIsLured(targetId, prevRound=1):
                            if not self.__combatantDead(targetId, toon=toonTarget):
                                validTargetAvail = 1
                            rounds = self.NumRoundsLured[atkLevel]
                            wakeupChance = 100 - atkAcc * 2
                            npcLurer = attack[TOON_TRACK_COL] == NPCSOS
                            currLureId = self.__addLuredSuitInfo(targetId, -1, rounds, wakeupChance, toonId, atkLevel, lureId=currLureId, npc=npcLurer)
                            if self.notify.getDebug():
                                self.notify.debug('Suit lured for ' + str(rounds) + ' rounds max with ' + str(wakeupChance) + '% chance to wake up each round')
                            targetLured = 1
                else:
                    attackTrack = TRAP
                    if targetId in self.traps:
                        trapInfo = self.traps[targetId]
                        attackLevel = trapInfo[0]
                    else:
                        attackLevel = NO_TRAP
                    attackDamage = self.__suitTrapDamage(targetId)
                    trapCreatorId = self.__trapCreator(targetId)
                    if trapCreatorId > 0:
                        self.notify.debug('Giving trap EXP to toon ' + str(trapCreatorId))
                        self.__addAttackExp(attack, track=TRAP, level=attackLevel, attackerId=trapCreatorId, multiplier=self.__getV2GagExpMultiplier(targetId=targetId))
                    self.__clearTrapCreator(trapCreatorId, targetId)
                    lureDidDamage = 1
                    if self.notify.getDebug():
                        self.notify.debug('Suit lured right onto a trap! (' + str(AvProps[attackTrack][attackLevel]) + ',' + str(attackLevel) + ')')
                    if not self.__combatantDead(targetId, toon=toonTarget):
                        validTargetAvail = 1
                    targetLured = 1
                if not self.SUITS_UNLURED_IMMEDIATELY:
                    if not self.__suitIsLured(targetId, prevRound=1):
                        if not self.__combatantDead(targetId, toon=toonTarget):
                            validTargetAvail = 1
                        rounds = self.NumRoundsLured[atkLevel]
                        wakeupChance = 100 - atkAcc * 2
                        npcLurer = attack[TOON_TRACK_COL] == NPCSOS
                        currLureId = self.__addLuredSuitInfo(targetId, -1, rounds, wakeupChance, toonId, atkLevel, lureId=currLureId, npc=npcLurer)
                        if self.notify.getDebug():
                            self.notify.debug('Suit lured for ' + str(rounds) + ' rounds max with ' + str(wakeupChance) + '% chance to wake up each round')
                        targetLured = 1
                    if attackLevel != -1:
                        self.__addLuredSuitsDelayed(toonId, targetId)
                if targetLured and (targetId not in self.successfulLures or targetId in self.successfulLures and self.successfulLures[targetId][1] < atkLevel):
                    self.notify.debug('Adding target ' + str(targetId) + ' to successfulLures list')
                    self.successfulLures[targetId] = [toonId,
                     atkLevel,
                     atkAcc,
                     -1]
            else:
                if atkTrack == TRAP:
                    npcDamage = 0
                    if attack[TOON_TRACK_COL] == NPCSOS:
                        npcDamage = atkHp
                    if self.CLEAR_MULTIPLE_TRAPS:
                        if self.getSuitTrapType(targetId) != NO_TRAP:
                            self.__clearAttack(toonId)
                            return
                    if atkLevel == UBER_GAG_LEVEL_INDEX:
                        self.__addSuitGroupTrap(targetId, atkLevel, toonId, targetList, npcDamage)
                        if self.__suitIsLured(targetId):
                            self.notify.debug('Train Trap on lured suit %d, \n indicating with KBBONUS_COL flag' % targetId)
                            tgtPos = self.battle.activeSuits.index(targetList[currTarget])
                            attack[TOON_KBBONUS_COL][tgtPos] = self.KBBONUS_LURED_FLAG
                    else:
                        self.__addSuitTrap(targetId, atkLevel, toonId, npcDamage)
                elif self.__suitIsLured(targetId) and atkTrack == SOUND:
                    self.notify.debug('Sound on lured suit, ' + 'indicating with KBBONUS_COL flag')
                    tgtPos = self.battle.activeSuits.index(targetList[currTarget])
                    attack[TOON_KBBONUS_COL][tgtPos] = self.KBBONUS_LURED_FLAG
                attackLevel = atkLevel
                attackTrack = atkTrack
                toon = self.battle.getToon(toonId)
                if attack[TOON_TRACK_COL] == NPCSOS and lureDidDamage != 1 or attack[TOON_TRACK_COL] == PETSOS:
                    attackDamage = atkHp
                elif atkTrack == FIRE:
                    suit = self.battle.findSuit(targetId)
                    if suit and not suit.isFireable():
                        # The Field Office final boss cannot be fired.  Refuse
                        # without charging the pink slip - the client greys
                        # this Cog out, so getting here means a stale panel or
                        # a hand-built request, not a paid-for attack.
                        self.notify.info('%s cannot be fired; ignoring the attempt by %s'
                                         % (suit.dna.name, toonId))
                        attackDamage = 0
                    elif suit:
                        costToFire = 1
                        abilityToFire = toon.getPinkSlips()
                        toon.removePinkSlips(costToFire)
                        if costToFire > abilityToFire:
                            commentStr = 'Toon attempting to fire a %s cost cog with %s pinkslips' % (costToFire, abilityToFire)
                            simbase.air.writeServerEvent('suspicious', toonId, commentStr)
                            dislId = toon.DISLid
                            simbase.air.banManager.ban(toonId, dislId, commentStr)
                            print('Not enough PinkSlips to fire cog - print a warning here')
                        else:
                            suit.skeleRevives = 0
                            attackDamage = suit.getHP()
                    else:
                        attackDamage = 0
                    bonus = 0
                else:
                    attackDamage = self.__calculatePlayerGagDamage(
                        toonId, attackTrack, attackLevel)
                if not self.__combatantDead(targetId, toon=toonTarget):
                    if self.__suitIsLured(targetId) and atkTrack == DROP:
                        self.notify.debug('not setting validTargetAvail, since drop on a lured suit')
                    else:
                        validTargetAvail = 1
            if attackLevel == -1 and not atkTrack == FIRE:
                result = LURE_SUCCEEDED
            elif atkTrack != TRAP:
                toon = self.battle.getToon(toonId)
                if atkTrack != HEAL and toon.instantKillMode:
                    attackDamage = 32767
                if self.__isGasCanBoom(atkTrack, atkLevel) and self.__isGasCanSecondaryTarget(attack, targetList[currTarget]):
                    # The blast center takes full damage.  Each existing Cog
                    # immediately to its left/right takes half, rounded up so
                    # odd damage values never silently lose the extra point.
                    attackDamage = int(float(attackDamage) * 0.5 + 0.5)
                result = attackDamage
                if not toonTarget and result > 0:
                    result = self.__applySupportShieldReduction(result, targetId)
                if atkTrack == HEAL:
                    if not self.__attackHasHit(attack, suit=0):
                        result = result * 0.2
                    if self.notify.getDebug():
                        self.notify.debug('toon does ' + str(result) + ' healing to toon(s)')
                else:
                    if self.__suitIsLured(targetId) and atkTrack == DROP:
                        result = 0
                        self.notify.debug('setting damage to 0, since drop on a lured suit')
                    if self.notify.getDebug():
                        self.notify.debug('toon does ' + str(result) + ' damage to suit')
            else:
                result = 0
            if result != 0 or atkTrack == PETSOS:
                targets = self.__getToonTargets(attack)
                if targetList[currTarget] not in targets:
                    if self.notify.getDebug():
                        self.notify.debug('Target of toon is not accessible!')
                    continue
                targetIndex = targets.index(targetList[currTarget])
                if atkTrack == HEAL:
                    result = result / len(targetList)
                    if self.notify.getDebug():
                        self.notify.debug('Splitting heal among ' + str(len(targetList)) + ' targets')
                if targetId in self.successfulLures and atkTrack == LURE:
                    self.notify.debug('Updating lure damage to ' + str(result))
                    self.successfulLures[targetId][3] = result
                else:
                    attack[TOON_HP_COL][targetIndex] = result
                if result > 0 and atkTrack == HAMMER and self.__suitIsLured(targetId):
                    self.hammerLuredTargets.setdefault(toonId, set()).add(targetId)
                if (result > 0 and self.__suitIsLured(targetId) and
                        gagUsesLureKnockbackBonus(atkTrack)):
                    targetPos = self.battle.activeSuits.index(targetList[currTarget])
                    lureLevel = self.__getHighestLureLevel(targetId)
                    self.knockbackLureLevels[targetPos] = max(
                        self.knockbackLureLevels.get(targetPos, 0), lureLevel)
                if result > 0 and atkTrack == BOOM and self.__suitIsLured(targetId):
                    self.__recordBoomBackfireTarget(toonId, targetId, result)
                if result > 0 and atkTrack != HEAL and atkTrack != DROP and atkTrack != PETSOS:
                    attackTrack = LURE
                    lureInfos = self.__getLuredExpInfo(targetId)
                    for currInfo in lureInfos:
                        if currInfo[3]:
                            self.notify.debug('Giving lure EXP to toon ' + str(currInfo[0]))
                            self.__addAttackExp(attack, track=attackTrack, level=currInfo[1], attackerId=currInfo[0], multiplier=self.__getV2GagExpMultiplier(targetId=targetId))
                        self.__clearLurer(currInfo[0], lureId=currInfo[2])

        if lureDidDamage:
            if self.itemIsCredit(atkTrack, atkLevel):
                self.notify.debug('Giving lure EXP to toon ' + str(toonId))
                self.__addAttackExp(attack, multiplier=self.__getV2GagExpMultiplier(attack=attack))
        if not validTargetAvail and self.__prevAtkTrack(toonId) != atkTrack:
            self.__clearAttack(toonId)
        return

    def __getToonTargets(self, attack):
        track, level = self.__getActualTrackLevel(attack)
        if track == HEAL or track == PETSOS or gagTargetsToon(track, level):
            return self.battle.activeToons
        else:
            return self.battle.activeSuits

    def __attackHasHit(self, attack, suit=0):
        if suit == 1:
            for dmg in attack[SUIT_HP_COL]:
                if dmg > 0:
                    return 1

            return 0
        else:
            track = self.__getActualTrack(attack)
            return not attack[TOON_ACCBONUS_COL] and track != NO_ATTACK

    def __attackDamage(self, attack, suit=0):
        if suit:
            for dmg in attack[SUIT_HP_COL]:
                if dmg > 0:
                    return dmg

            return 0
        else:
            for dmg in attack[TOON_HP_COL]:
                if dmg > 0:
                    return dmg

            return 0

    def __attackDamageForTgt(self, attack, tgtPos, suit=0):
        if suit:
            return attack[SUIT_HP_COL][tgtPos]
        else:
            return attack[TOON_HP_COL][tgtPos]

    def __calcToonAccBonus(self, attackKey):
        numPrevHits = 0
        attackIdx = self.toonAtkOrder.index(attackKey)
        for currPrevAtk in range(attackIdx - 1, -1, -1):
            attack = self.battle.toonAttacks[attackKey]
            atkTrack, atkLevel = self.__getActualTrackLevel(attack)
            prevAttackKey = self.toonAtkOrder[currPrevAtk]
            prevAttack = self.battle.toonAttacks[prevAttackKey]
            prvAtkTrack, prvAtkLevel = self.__getActualTrackLevel(prevAttack)
            if self.__attackHasHit(prevAttack) and (attackAffectsGroup(prvAtkTrack, prvAtkLevel, prevAttack[TOON_TRACK_COL]) or attackAffectsGroup(atkTrack, atkLevel, attack[TOON_TRACK_COL]) or attack[TOON_TGT_COL] == prevAttack[TOON_TGT_COL]) and atkTrack != prvAtkTrack:
                numPrevHits += 1

        if numPrevHits > 0 and self.notify.getDebug():
            self.notify.debug('ACC BONUS: toon attack received accuracy ' + 'bonus of ' + str(self.AccuracyBonuses[numPrevHits]) + ' from previous attack by (' + str(attack[TOON_ID_COL]) + ') which hit')
        return self.AccuracyBonuses[numPrevHits]

    def __applyToonAttackDamages(self, toonId, hpbonus = 0, kbbonus = 0):
        totalDamages = 0
        if not self.APPLY_HEALTH_ADJUSTMENTS:
            return totalDamages
        attack = self.battle.toonAttacks[toonId]
        track = self.__getActualTrack(attack)
        if track != NO_ATTACK and track != SOS and track != TRAP and track != NPCSOS:
            targets = self.__getToonTargets(attack)
            for position in range(len(targets)):
                if hpbonus:
                    if targets[position] in self.__createToonTargetList(toonId):
                        damageDone = attack[TOON_HPBONUS_COL]
                    else:
                        damageDone = 0
                elif kbbonus:
                    if targets[position] in self.__createToonTargetList(toonId):
                        damageDone = attack[TOON_KBBONUS_COL][position]
                    else:
                        damageDone = 0
                else:
                    damageDone = attack[TOON_HP_COL][position]
                if damageDone <= 0 or self.immortalSuits:
                    continue
                if track == HEAL or track == PETSOS:
                    currTarget = targets[position]
                    if self.CAP_HEALS:
                        toonHp = self.__getToonHp(currTarget)
                        toonMaxHp = self.__getToonMaxHp(currTarget)
                        if toonHp + damageDone > toonMaxHp:
                            damageDone = toonMaxHp - toonHp
                            attack[TOON_HP_COL][position] = damageDone
                    self.toonHPAdjusts[currTarget] += damageDone
                    totalDamages = totalDamages + damageDone
                    continue
                currTarget = targets[position]
                currentHp = max(0, currTarget.getHP())
                self.__recordMagicalSealDamage(currTarget, min(float(damageDone), float(currentHp)))
                currTarget.setHP(currTarget.getHP() - damageDone)
                targetId = currTarget.getDoId()
                if self.notify.getDebug():
                    if hpbonus:
                        self.notify.debug(str(targetId) + ': suit takes ' + str(damageDone) + ' damage from HP-Bonus')
                    elif kbbonus:
                        self.notify.debug(str(targetId) + ': suit takes ' + str(damageDone) + ' damage from KB-Bonus')
                    else:
                        self.notify.debug(str(targetId) + ': suit takes ' + str(damageDone) + ' damage')
                totalDamages = totalDamages + damageDone
                if currTarget.getHP() <= 0:
                    if currTarget.getSkeleRevives() >= 1:
                        currTarget.useSkeleRevive()
                        attack[SUIT_REVIVE_COL] = attack[SUIT_REVIVE_COL] | 1 << position
                    else:
                        self.suitLeftBattle(targetId)
                        attack[SUIT_DIED_COL] = attack[SUIT_DIED_COL] | 1 << position
                        if self.notify.getDebug():
                            self.notify.debug('Suit' + str(targetId) + 'bravely expired in combat')

        return totalDamages

    def __combatantDead(self, avId, toon):
        if toon:
            if self.__getToonHp(avId) <= 0:
                return 1
        else:
            suit = self.battle.findSuit(avId)
            if suit.getHP() <= 0:
                return 1
        return 0

    def __combatantJustRevived(self, avId):
        suit = self.battle.findSuit(avId)
        if suit.reviveCheckAndClear():
            return 1
        else:
            return 0

    def __getV2GagExpMultiplier(self, attack=None, targetId=None):
        multiplier = 1
        targets = []
        if targetId is not None:
            suit = self.battle.findSuit(targetId)
            if suit is not None:
                targets.append(suit)
        elif attack is not None and self.__getActualTrack(attack) != HEAL:
            targets = self.__createToonTargetList(attack[TOON_ID_COL])
        for target in targets:
            if getattr(target, 'getV2GagExpMultiplier', None):
                multiplier = max(multiplier, target.getV2GagExpMultiplier())
        return multiplier

    def __addAttackExp(self, attack, track = -1, level = -1, attackerId = -1, multiplier = 1):
        trk = -1
        lvl = -1
        id = -1
        if track != -1 and level != -1 and attackerId != -1:
            trk = track
            lvl = level
            id = attackerId
        elif self.__attackHasHit(attack):
            if self.notify.getDebug():
                self.notify.debug('Attack ' + repr(attack) + ' has hit')
            trk = attack[TOON_TRACK_COL]
            lvl = attack[TOON_LVL_COL]
            id = attack[TOON_ID_COL]
        if trk != -1 and trk != NPCSOS and trk != PETSOS and lvl != -1 and id != -1:
            expList = self.toonSkillPtsGained.get(id, None)
            if expList == None:
                expList = [0] * NUM_GAG_TRACKS
                self.toonSkillPtsGained[id] = expList
            expAmount = (lvl + 1) * self.__skillCreditMultiplier * max(1, int(multiplier))
            expList[trk] = min(ExperienceCap, expList[trk] + expAmount)
        return

    def __clearTgtDied(self, tgt, lastAtk, currAtk):
        position = self.battle.activeSuits.index(tgt)
        currAtkTrack = self.__getActualTrack(currAtk)
        lastAtkTrack = self.__getActualTrack(lastAtk)
        if currAtkTrack == lastAtkTrack and lastAtk[SUIT_DIED_COL] & 1 << position and self.__attackHasHit(currAtk, suit=0):
            if self.notify.getDebug():
                self.notify.debug('Clearing suit died for ' + str(tgt.getDoId()) + ' at position ' + str(position) + ' from toon attack ' + str(lastAtk[TOON_ID_COL]) + ' and setting it for ' + str(currAtk[TOON_ID_COL]))
            lastAtk[SUIT_DIED_COL] = lastAtk[SUIT_DIED_COL] ^ 1 << position
            self.suitLeftBattle(tgt.getDoId())
            currAtk[SUIT_DIED_COL] = currAtk[SUIT_DIED_COL] | 1 << position

    def __addDmgToBonuses(self, dmg, attackIndex, hp=1):
        toonId = self.toonAtkOrder[attackIndex]
        attack = self.battle.toonAttacks[toonId]
        atkTrack = self.__getActualTrack(attack)
        TTOStyle = simbase.config.GetBool('want-tto-style-knockback', False)
        if atkTrack == HEAL or atkTrack == PETSOS:
            return
        tgts = self.__createToonTargetList(toonId)
        for currTgt in tgts:
            if not TTOStyle:
               tgtPos = self.battle.activeSuits.index(currTgt)
            else:
               tgtPos = self.battle.suits.index(currTgt)
            attackerId = self.toonAtkOrder[attackIndex]
            attack = self.battle.toonAttacks[attackerId]
            track = self.__getActualTrack(attack)
            if hp:
                if track in self.hpBonuses[tgtPos]:
                    self.hpBonuses[tgtPos][track].append([attackIndex, dmg])
                else:
                    self.hpBonuses[tgtPos][track] = [
                     [
                      attackIndex, dmg]]
            elif self.__suitIsLured(currTgt.getDoId()):
                lureLevel = self.__getHighestLureLevel(currTgt.getDoId())
                self.knockbackLureLevels[tgtPos] = max(
                    self.knockbackLureLevels.get(tgtPos, 0), lureLevel)
                if track in self.kbBonuses[tgtPos]:
                    self.kbBonuses[tgtPos][track].append([attackIndex, dmg])
                else:
                    self.kbBonuses[tgtPos][track] = [
                     [
                      attackIndex, dmg]]

    def __clearBonuses(self, hp=1):
        if hp:
            self.hpBonuses = [{}, {}, {}, {}]
        else:
            self.kbBonuses = [{}, {}, {}, {}]

    def __bonusExists(self, tgtSuit, hp=1):
        tgtPos = self.activeSuits.index(tgtSuit)
        if hp:
            bonusLen = len(self.hpBonuses[tgtPos])
        else:
            bonusLen = len(self.kbBonuses[tgtPos])
        if bonusLen > 0:
            return 1
        return 0

    def __processBonuses(self, hp=1):
        if hp:
            bonusList = self.hpBonuses
            self.notify.debug('Processing hpBonuses: ' + repr(self.hpBonuses))
        else:
            bonusList = self.kbBonuses
            self.notify.debug('Processing kbBonuses: ' + repr(self.kbBonuses))
        tgtPos = 0
        for currTgt in bonusList:
            for currAtkType in list(currTgt.keys()):
                if len(currTgt[currAtkType]) > 1 or not hp and len(currTgt[currAtkType]) > 0:
                    totalDmgs = 0
                    for currDmg in currTgt[currAtkType]:
                        totalDmgs += currDmg[1]

                    numDmgs = len(currTgt[currAtkType])
                    attackIdx = currTgt[currAtkType][numDmgs - 1][0]
                    attackerId = self.toonAtkOrder[attackIdx]
                    attack = self.battle.toonAttacks[attackerId]
                    if hp:
                        attack[TOON_HPBONUS_COL] = math.ceil(totalDmgs * (self.DamageBonuses[numDmgs - 1] * 0.01))
                        if self.notify.getDebug():
                            self.notify.debug('Applying hp bonus to track ' + str(attack[TOON_TRACK_COL]) + ' of ' + str(attack[TOON_HPBONUS_COL]))
                    elif len(attack[TOON_KBBONUS_COL]) > tgtPos:
                        lureLevel = self.knockbackLureLevels.get(tgtPos, 0)
                        bonusPercent = getLureKnockbackBonus(lureLevel)
                        attack[TOON_KBBONUS_COL][tgtPos] = int(math.ceil(
                            float(totalDmgs) * float(bonusPercent) * 0.01))
                        if self.notify.getDebug():
                            self.notify.debug('Applying level %d lure kb bonus (%d%%) to track %s: %s damage to target %d' %
                                              (lureLevel, bonusPercent,
                                               str(attack[TOON_TRACK_COL]),
                                               str(attack[TOON_KBBONUS_COL][tgtPos]),
                                               tgtPos))
                    else:
                        self.notify.warning('invalid tgtPos for knock back bonus: %d' % tgtPos)

            tgtPos += 1

        if hp:
            self.__clearBonuses()
        else:
            self.__clearBonuses(hp=0)

    def __handleBonus(self, attackIdx, hp=1):
        attackerId = self.toonAtkOrder[attackIdx]
        attack = self.battle.toonAttacks[attackerId]
        atkDmg = self.__attackDamage(attack, suit=0)
        atkTrack = self.__getActualTrack(attack)
        if atkDmg > 0:
            if hp:
                if atkTrack != LURE:
                    self.notify.debug('Adding dmg of ' + str(atkDmg) + ' to hpBonuses list')
                    self.__addDmgToBonuses(atkDmg, attackIdx)
            elif self.__knockBackAtk(attackerId, toon=1):
                self.notify.debug('Adding dmg of ' + str(atkDmg) + ' to kbBonuses list')
                self.__addDmgToBonuses(atkDmg, attackIdx, hp=0)

    def __clearAttack(self, attackIdx, toon=1):
        if toon:
            if self.notify.getDebug():
                self.notify.debug('clearing out toon attack for toon ' + str(attackIdx) + '...')
            attack = self.battle.toonAttacks[attackIdx]
            self.battle.toonAttacks[attackIdx] = getToonAttack(attackIdx)
            longest = max(len(self.battle.activeToons), len(self.battle.activeSuits))
            taList = self.battle.toonAttacks
            for j in range(longest):
                taList[attackIdx][TOON_HP_COL].append(-1)
                taList[attackIdx][TOON_KBBONUS_COL].append(-1)

            if self.notify.getDebug():
                self.notify.debug('toon attack is now ' + repr(self.battle.toonAttacks[attackIdx]))
        else:
            self.notify.warning('__clearAttack not implemented for suits!')

    def __recordPromotionLetterDemotion(self, lureInfo, lureAtk, tgtPos, suit):
        # Counterfeit Promotion (lure level index 3): a pure lure (no trap,
        # lureInfo damage still -1) also demotes the Cog.  Encode the demotion
        # in the movie's hp column as -(1 + levels) so every client can show it
        # without needing the luring toon's ownrecv experience, and remember it
        # so the battle can apply the real level change after the movie plays.
        # A lure that springs a trap keeps its plain -damage/hp meaning and
        # does not demote.
        if lureInfo[1] != PROMOTION_LETTER_LURE_LEVEL or lureInfo[3] != -1:
            return
        lurerId = lureInfo[0]
        lurerAttack = self.battle.toonAttacks.get(lurerId)
        if lurerAttack is not None and lurerAttack[TOON_TRACK_COL] == NPCSOS:
            return
        toon = self.battle.getToon(lurerId)
        if toon is None:
            return
        demotion = getPromotionLetterDemotion(toon.experience.getExp(LURE))
        demotion = min(demotion, suit.getLevel())
        if demotion <= 0:
            return
        lureAtk[TOON_HP_COL][tgtPos] = -(1 + demotion)
        self.suitDemotions[suit.getDoId()] = demotion
        self.notify.debug('Counterfeit Promotion: suit %d will demote %d level(s)' % (suit.getDoId(), demotion))

    def __rememberToonAttack(self, suitId, toonId, damage):
        if suitId not in self.SuitAttackers:
            self.SuitAttackers[suitId] = {toonId: damage}
        else:
            if toonId not in self.SuitAttackers[suitId]:
                self.SuitAttackers[suitId][toonId] = damage
            else:
                if self.SuitAttackers[suitId][toonId] <= damage:
                    self.SuitAttackers[suitId] = [
                     toonId, damage]

    def __postProcessToonAttacks(self):
        self.notify.debug('__postProcessToonAttacks()')
        lastTrack = -1
        lastAttacks = []
        self.__clearBonuses()
        for currToonAttack in self.toonAtkOrder:
            if currToonAttack != -1:
                attack = self.battle.toonAttacks[currToonAttack]
                atkTrack, atkLevel = self.__getActualTrackLevel(attack)
                if (isStarWandGag(atkTrack, atkLevel) or isWizardHatGag(atkTrack, atkLevel) or
                        isProtectionSpellGag(atkTrack, atkLevel) or isShrinkRayGag(atkTrack, atkLevel) or
                        isWitchesCauldronGag(atkTrack, atkLevel) or isMagicLampGag(atkTrack, atkLevel) or
                        isMagicMirrorGag(atkTrack, atkLevel) or isMagicalSealGag(atkTrack, atkLevel) or
                        isGrandFinaleGag(atkTrack, atkLevel)):
                    if self.itemIsCredit(atkTrack, atkLevel):
                        self.__addAttackExp(attack)
                    continue
                if atkTrack != HEAL and atkTrack != SOS and atkTrack != NO_ATTACK and atkTrack != NPCSOS and atkTrack != PETSOS:
                    targets = self.__createToonTargetList(currToonAttack)
                    allTargetsDead = 1
                    for currTgt in targets:
                        damageDone = self.__attackDamage(attack, suit=0)
                        if damageDone > 0:
                            self.__rememberToonAttack(currTgt.getDoId(), attack[TOON_ID_COL], damageDone)
                        if atkTrack == TRAP:
                            if currTgt.doId in self.traps:
                                trapInfo = self.traps[currTgt.doId]
                                currTgt.battleTrap = trapInfo[0]
                        targetDead = 0
                        if currTgt.getHP() > 0:
                            allTargetsDead = 0
                        else:
                            targetDead = 1
                            if atkTrack != LURE:
                                for currLastAtk in lastAttacks:
                                    self.__clearTgtDied(currTgt, currLastAtk, attack)

                        tgtId = currTgt.getDoId()
                        if tgtId in self.successfulLures and atkTrack == LURE:
                            lureInfo = self.successfulLures[tgtId]
                            self.notify.debug('applying lure data: ' + repr(lureInfo))
                            toonId = lureInfo[0]
                            lureAtk = self.battle.toonAttacks[toonId]
                            tgtPos = self.battle.activeSuits.index(currTgt)
                            if currTgt.doId in self.traps:
                                trapInfo = self.traps[currTgt.doId]
                                if trapInfo[0] == UBER_GAG_LEVEL_INDEX:
                                    self.notify.debug('train trap triggered for %d' % currTgt.doId)
                                    self.trainTrapTriggered = True
                            self.__removeSuitTrap(tgtId)
                            lureAtk[TOON_KBBONUS_COL][tgtPos] = self.KBBONUS_TGT_LURED
                            lureAtk[TOON_HP_COL][tgtPos] = lureInfo[3]
                            self.__recordPromotionLetterDemotion(lureInfo, lureAtk, tgtPos, currTgt)
                        elif self.__suitIsLured(tgtId) and atkTrack == DROP:
                            self.notify.debug('Drop on lured suit, ' + 'indicating with KBBONUS_COL ' + 'flag')
                            tgtPos = self.battle.activeSuits.index(currTgt)
                            attack[TOON_KBBONUS_COL][tgtPos] = self.KBBONUS_LURED_FLAG
                        if targetDead and atkTrack != lastTrack:
                            tgtPos = self.battle.activeSuits.index(currTgt)
                            attack[TOON_HP_COL][tgtPos] = 0
                            attack[TOON_KBBONUS_COL][tgtPos] = -1

                    if allTargetsDead and atkTrack != lastTrack:
                        if self.notify.getDebug():
                            self.notify.debug('all targets of toon attack ' + str(currToonAttack) + ' are dead')
                        self.__clearAttack(currToonAttack, toon=1)
                        attack = self.battle.toonAttacks[currToonAttack]
                        atkTrack, atkLevel = self.__getActualTrackLevel(attack)
                if atkTrack == HAMMER and attack[TOON_HPBONUS_COL] < 0:
                    self.__addGagRecoil(
                        currToonAttack, -int(attack[TOON_HPBONUS_COL]))
                elif atkTrack == HAMMER:
                    self.__applyHammerLuredHeal(attack, currToonAttack)
                if atkTrack == BOOM:
                    self.__finalizeBoomBackfire(currToonAttack, attack)
                damagesDone = self.__applyToonAttackDamages(currToonAttack)
                self.__applyToonAttackDamages(currToonAttack, hpbonus=1)
                if atkTrack != LURE and atkTrack != DROP and atkTrack != SOUND:
                    self.__applyToonAttackDamages(currToonAttack, kbbonus=1)
                if lastTrack != atkTrack:
                    lastAttacks = []
                    lastTrack = atkTrack
                lastAttacks.append(attack)
                if self.itemIsCredit(atkTrack, atkLevel):
                    if atkTrack == TRAP or atkTrack == LURE:
                        pass
                    elif atkTrack == HEAL:
                        if damagesDone != 0:
                            self.__addAttackExp(attack)
                    else:
                        self.__addAttackExp(attack, multiplier=self.__getV2GagExpMultiplier(attack=attack))

        if self.trainTrapTriggered:
            for suit in self.battle.activeSuits:
                suitId = suit.doId
                self.__removeSuitTrap(suitId)
                suit.battleTrap = NO_TRAP
                self.notify.debug('train trap triggered, removing trap from %d' % suitId)

        if self.notify.getDebug():
            for currToonAttack in self.toonAtkOrder:
                attack = self.battle.toonAttacks[currToonAttack]
                self.notify.debug('Final Toon attack: ' + str(attack))

    def __allTargetsDead(self, attackIdx, toon=1):
        allTargetsDead = 1
        if toon:
            targets = self.__createToonTargetList(attackIdx)
            for currTgt in targets:
                if currTgt.getHp() > 0:
                    allTargetsDead = 0
                    break

        else:
            self.notify.warning('__allTargetsDead: suit ver. not implemented!')
        return allTargetsDead

    def __clearLuredSuitsByAttack(self, toonId, kbBonusReq=0, targetId=-1):
        if self.notify.getDebug():
            self.notify.debug('__clearLuredSuitsByAttack')
        if targetId != -1 and self.__suitIsLured(t.getDoId()):
            self.__removeLured(t.getDoId())
        else:
            tgtList = self.__createToonTargetList(toonId)
            for t in tgtList:
                if self.__suitIsLured(t.getDoId()) and (not kbBonusReq or self.__bonusExists(t, hp=0)):
                    self.__removeLured(t.getDoId())
                    if self.notify.getDebug():
                        self.notify.debug('Suit %d stepping from lured spot' % t.getDoId())
                else:
                    self.notify.debug('Suit ' + str(t.getDoId()) + ' not found in currently lured suits')

    def __clearLuredSuitsDelayed(self):
        if self.notify.getDebug():
            self.notify.debug('__clearLuredSuitsDelayed')
        for t in self.delayedUnlures:
            if self.__suitIsLured(t):
                self.__removeLured(t)
                if self.notify.getDebug():
                    self.notify.debug('Suit %d stepping back from lured spot' % t)
            else:
                self.notify.debug('Suit ' + str(t) + ' not found in currently lured suits')

        self.delayedUnlures = []

    def __addLuredSuitsDelayed(self, toonId, targetId=-1, ignoreDamageCheck=False):
        if self.notify.getDebug():
            self.notify.debug('__addLuredSuitsDelayed')
        if targetId != -1:
            self.delayedUnlures.append(targetId)
        else:
            tgtList = self.__createToonTargetList(toonId)
            for t in tgtList:
                if self.__suitIsLured(t.getDoId()) and t.getDoId() not in self.delayedUnlures and (self.__attackDamageForTgt(self.battle.toonAttacks[toonId], self.battle.activeSuits.index(t), suit=0) > 0 or ignoreDamageCheck):
                    self.delayedUnlures.append(t.getDoId())

    def __calculateToonAttacks(self):
        self.notify.debug('__calculateToonAttacks()')
        self.__clearBonuses(hp=0)
        currTrack = None
        self.notify.debug('Traps: ' + str(self.traps))
        maxSuitLevel = 0
        for cog in self.battle.activeSuits:
            maxSuitLevel = max(maxSuitLevel, cog.getActualLevel())

        self.creditLevel = maxSuitLevel
        for toonId in self.toonAtkOrder:
            if self.__combatantDead(toonId, toon=1):
                if self.notify.getDebug():
                    self.notify.debug("Toon %d is dead and can't attack" % toonId)
                continue
            attack = self.battle.toonAttacks[toonId]
            atkTrack = self.__getActualTrack(attack)
            if atkTrack != NO_ATTACK and atkTrack != SOS and atkTrack != NPCSOS:
                if self.notify.getDebug():
                    self.notify.debug('Calculating attack for toon: %d' % toonId)
                if self.SUITS_UNLURED_IMMEDIATELY:
                    if currTrack and atkTrack != currTrack:
                        self.__clearLuredSuitsDelayed()
                currTrack = atkTrack
                self.__calcToonAtkHp(toonId)
                self.__applyGagDebuffs(attack)
                attackIdx = self.toonAtkOrder.index(toonId)
                self.__handleBonus(attackIdx, hp=0)
                self.__handleBonus(attackIdx, hp=1)
                lastAttack = self.toonAtkOrder.index(toonId) >= len(self.toonAtkOrder) - 1
                unlureAttack = self.__attackHasHit(attack, suit=0) and self.__unlureAtk(toonId, toon=1)
                if unlureAttack:
                    if lastAttack:
                        self.__clearLuredSuitsByAttack(toonId)
                    else:
                        self.__addLuredSuitsDelayed(toonId)
                if lastAttack:
                    self.__clearLuredSuitsDelayed()

        self.__processBonuses(hp=0)
        self.__processBonuses(hp=1)
        self.__postProcessToonAttacks()
        return

    def __knockBackAtk(self, attackIndex, toon=1):
        track = self.__getActualTrack(self.battle.toonAttacks[attackIndex])
        if toon and gagUsesLureKnockbackBonus(track):
            if self.notify.getDebug():
                self.notify.debug('attack is a knockback')
            return 1
        return 0

    def __unlureAtk(self, attackIndex, toon=1):
        attack = self.battle.toonAttacks[attackIndex]
        track, level = self.__getActualTrackLevel(attack)
        if (isWizardHatGag(track, level) or isProtectionSpellGag(track, level) or
                isWitchesCauldronGag(track, level) or isMagicLampGag(track, level) or
                isMagicMirrorGag(track, level) or isMagicalSealGag(track, level) or
                isGrandFinaleGag(track, level)):
            return 0
        if toon and gagClearsLure(track):
            if self.notify.getDebug():
                self.notify.debug('attack is an unlure')
            return 1
        return 0

    def __calcSuitAtkType(self, attackIndex):
        theSuit = self.battle.activeSuits[attackIndex]
        attacks = SuitBattleGlobals.SuitAttributes[theSuit.dna.name]['attacks']
        if SuitDNA.isSupportBot(theSuit.dna.name):
            return self.__pickSupportAttack(theSuit, attacks)
        atk = SuitBattleGlobals.pickSuitAttack(attacks, theSuit.getLevel())
        return atk

    def __supportAllies(self, caster):
        return [suit for suit in self.battle.activeSuits
                if suit is not caster and suit.getHP() > 0]

    def __pickSupportAttack(self, caster, attacks):
        allies = self.__supportAllies(caster)
        available = []
        for index, attackData in enumerate(attacks):
            name = attackData[0]
            eligible = False
            if name == SuitBattleGlobals.SUPPORT_ACTION_UPGRADE:
                eligible = any(SuitBattleGlobals.getSupportUpgradeAmount(
                    caster.getActualLevel(), ally.getActualLevel(),
                    SuitBattleGlobals.getCogMaxActualLevel(ally.dna.name)) > 0
                    for ally in allies)
            elif name == SuitBattleGlobals.SUPPORT_ACTION_HEAL:
                eligible = (self.supportHealCooldowns.get(caster.doId, 0) <= 0 and
                            any(ally.getHP() < ally.maxHP for ally in allies))
            elif name == SuitBattleGlobals.SUPPORT_ACTION_SHIELD:
                eligible = any(ally.doId not in self.supportShields for ally in allies)
            elif name == SuitBattleGlobals.SUPPORT_ACTION_LIFESTEAL:
                eligible = any(not self.__combatantDead(toonId, toon=1)
                               for toonId in self.battle.activeToons)
            if eligible:
                weight = max(0, int(attackData[3][caster.getLevel()]))
                if weight:
                    available.append((index, weight))
        if not available:
            return None
        roll = random.randrange(sum(weight for _index, weight in available))
        for index, weight in available:
            if roll < weight:
                return index
            roll -= weight
        return available[-1][0]

    def __calcSupportTarget(self, attackIndex, attackName):
        caster = self.battle.activeSuits[attackIndex]
        allies = self.__supportAllies(caster)
        candidates = []
        if attackName == SuitBattleGlobals.SUPPORT_ACTION_UPGRADE:
            for ally in allies:
                amount = SuitBattleGlobals.getSupportUpgradeAmount(
                    caster.getActualLevel(), ally.getActualLevel(),
                    SuitBattleGlobals.getCogMaxActualLevel(ally.dna.name))
                if amount > 0:
                    candidates.append((amount, -ally.getActualLevel(), ally))
        elif attackName == SuitBattleGlobals.SUPPORT_ACTION_HEAL:
            for ally in allies:
                missing = max(0, ally.maxHP - ally.getHP())
                if missing > 0:
                    candidates.append((float(missing) / max(1, ally.maxHP),
                                       missing, ally))
        elif attackName == SuitBattleGlobals.SUPPORT_ACTION_SHIELD:
            for ally in allies:
                if ally.doId not in self.supportShields:
                    candidates.append((ally.getActualLevel(),
                                       ally.maxHP - ally.getHP(), ally))
        if not candidates:
            return -1
        best = max(candidates, key=lambda entry: (entry[0], entry[1]))
        return self.battle.activeSuits.index(best[2])

    def __calcSuitTarget(self, attackIndex):
        attack = self.battle.suitAttacks[attackIndex]
        suitId = attack[SUIT_ID_COL]
        theSuit = self.battle.activeSuits[attackIndex]
        atkInfo = SuitBattleGlobals.getSuitAttack(
            theSuit.dna.name, theSuit.getLevel(), attack[SUIT_ATK_COL])
        if atkInfo['group'] == SuitBattleGlobals.ATK_TGT_COG:
            return self.__calcSupportTarget(attackIndex, atkInfo['name'])
        if suitId in self.SuitAttackers and random.randint(0, 99) < 75:
            totalDamage = 0
            for currToon in list(self.SuitAttackers[suitId].keys()):
                totalDamage += self.SuitAttackers[suitId][currToon]

            dmgs = []
            for currToon in list(self.SuitAttackers[suitId].keys()):
                dmgs.append(self.SuitAttackers[suitId][currToon] / totalDamage * 100)

            dmgIdx = SuitBattleGlobals.pickFromFreqList(dmgs)
            if dmgIdx == None:
                toonId = self.__pickRandomToon(suitId)
            else:
                toonId = list(self.SuitAttackers[suitId].keys())[dmgIdx]
            if toonId == -1 or toonId not in self.battle.activeToons:
                return -1
            self.notify.debug('Suit attacking back at toon ' + str(toonId))
            return self.battle.activeToons.index(toonId)
        else:
            return self.__pickRandomToon(suitId)
        return

    def __pickRandomToon(self, suitId):
        liveToons = []
        for currToon in self.battle.activeToons:
            if not self.__combatantDead(currToon, toon=1):
                liveToons.append(self.battle.activeToons.index(currToon))

        if len(liveToons) == 0:
            self.notify.debug('No tgts avail. for suit ' + str(suitId))
            return -1
        chosen = random.choice(liveToons)
        self.notify.debug('Suit randomly attacking toon ' + str(self.battle.activeToons[chosen]))
        return chosen

    def __storeSupportEffect(self, attack, amount):
        if not attack[SUIT_HP_COL]:
            attack[SUIT_HP_COL].append(0)
        attack[SUIT_HP_COL][0] = max(0, int(amount))

    def __calculateSupportCogAction(self, attackIndex):
        attack = self.battle.suitAttacks[attackIndex]
        caster = self.battle.activeSuits[attackIndex]
        targetIndex = attack[SUIT_TGT_COL]
        if not 0 <= targetIndex < len(self.battle.activeSuits):
            return False
        target = self.battle.activeSuits[targetIndex]
        if target is caster or target.getHP() <= 0:
            return False
        atkInfo = SuitBattleGlobals.getSuitAttack(
            caster.dna.name, caster.getLevel(), attack[SUIT_ATK_COL])
        attackName = atkInfo['name']
        attack[SUIT_BEFORE_TOONS_COL] = 0
        if attackName == SuitBattleGlobals.SUPPORT_ACTION_UPGRADE:
            amount = SuitBattleGlobals.getSupportUpgradeAmount(
                caster.getActualLevel(), target.getActualLevel(),
                SuitBattleGlobals.getCogMaxActualLevel(target.dna.name))
            if amount <= 0:
                return False
            target.level += amount
            target.recalculateBalancedHP(refill=False)
            self.supportPromotedSuits.add(target.doId)
            self.__storeSupportEffect(attack, amount)
        elif attackName == SuitBattleGlobals.SUPPORT_ACTION_HEAL:
            if self.supportHealCooldowns.get(caster.doId, 0) > 0:
                return False
            low, high = SuitBattleGlobals.getSupportHealRange(caster.getActualLevel())
            amount = min(random.randint(low, high), target.maxHP - target.getHP())
            if amount <= 0:
                return False
            target.setHP(target.getHP() + amount)
            self.supportHealCooldowns[caster.doId] = \
                SuitBattleGlobals.SUPPORT_HEAL_COOLDOWN_ROUNDS + 1
            self.__storeSupportEffect(attack, amount)
        elif attackName == SuitBattleGlobals.SUPPORT_ACTION_SHIELD:
            reduction, rounds = SuitBattleGlobals.getSupportShieldStats(
                caster.getActualLevel())
            # Round aging happens before Toon attacks.  The extra stored round
            # makes the newly cast shield protect exactly the advertised future
            # rounds, not the already-finished Toon phase of this one.
            self.supportShields[target.doId] = [rounds + 1, reduction]
            self.__storeSupportEffect(attack, reduction)
            attack[SUIT_BEFORE_TOONS_COL] = rounds
        else:
            return False
        if self.notify.getDebug():
            self.notify.debug('Support Bot %d used %s on Cog %d' %
                              (caster.doId, attackName, target.doId))
        return True

    def __applySupportLifesteal(self, attackIndex):
        attack = self.battle.suitAttacks[attackIndex]
        caster = self.battle.findSuit(attack[SUIT_ID_COL])
        if caster is None or caster.getHP() <= 0:
            return
        atkInfo = SuitBattleGlobals.getSuitAttack(
            caster.dna.name, caster.getLevel(), attack[SUIT_ATK_COL])
        if atkInfo['name'] != SuitBattleGlobals.SUPPORT_ACTION_LIFESTEAL:
            return
        targetIndex = attack[SUIT_TGT_COL]
        if not 0 <= targetIndex < len(attack[SUIT_HP_COL]):
            return
        # A Magic Mirror reflection deals no damage to the Toon and therefore
        # supplies nothing for the Support Bot to steal.
        if attack[SUIT_BEFORE_TOONS_COL] & 1 << targetIndex:
            return
        heal = SuitBattleGlobals.getSupportLifestealHeal(
            attack[SUIT_HP_COL][targetIndex])
        heal = min(heal, caster.maxHP - caster.getHP())
        # Extra trailing HP metadata is ignored by the legacy Toon-damage loops
        # but lets every client show the exact capped heal.
        attack[SUIT_HP_COL].append(heal)
        if heal > 0:
            caster.setHP(caster.getHP() + heal)

    def __applySupportShieldReduction(self, damage, suitId):
        shield = self.supportShields.get(suitId)
        if not shield or damage <= 0:
            return damage
        reduction = min(100, max(0, int(shield[1])))
        return max(1, int(math.ceil(float(damage) * (100 - reduction) / 100.0)))

    def __advanceSupportEffects(self):
        for suitId in list(self.supportHealCooldowns.keys()):
            remaining = self.supportHealCooldowns[suitId] - 1
            if remaining > 0:
                self.supportHealCooldowns[suitId] = remaining
            else:
                del self.supportHealCooldowns[suitId]
        for suitId in list(self.supportShields.keys()):
            remaining = self.supportShields[suitId][0] - 1
            if remaining > 0:
                self.supportShields[suitId][0] = remaining
            else:
                del self.supportShields[suitId]
        self.supportPromotedSuits.clear()

    def __suitAtkHit(self, attackIndex, accuracyPenalty=0):
        if self.suitsAlwaysHit:
            return 1
        else:
            if self.suitsAlwaysMiss:
                return 0
        theSuit = self.battle.activeSuits[attackIndex]
        # Star Wand jinx: a hexed Cog's next attack always misses.
        if theSuit.doId in self.hexedSuits:
            if self.notify.getDebug():
                self.notify.debug('Cog %d is hexed by the Star Wand -- forced miss' % theSuit.doId)
            return 0
        atkType = self.battle.suitAttacks[attackIndex][SUIT_ATK_COL]
        atkInfo = SuitBattleGlobals.getSuitAttack(theSuit.dna.name, theSuit.getLevel(), atkType)
        atkAcc = atkInfo['acc']
        suitAcc = SuitBattleGlobals.SuitAttributes[theSuit.dna.name]['acc'][theSuit.getLevel()]
        acc = max(0, int(atkAcc) - max(0, int(accuracyPenalty)))
        randChoice = random.randint(0, 99)
        if self.notify.getDebug():
            self.notify.debug('Suit attack rolled ' + str(randChoice) + ' to hit with an accuracy of ' + str(acc) + ' (attackAcc: ' + str(atkAcc) + ' suitAcc: ' + str(suitAcc) + ' ringingPenalty: ' + str(accuracyPenalty) + ')')
        if randChoice < acc:
            return 1
        return 0

    def __suitAtkAffectsGroup(self, attack):
        atkType = attack[SUIT_ATK_COL]
        theSuit = self.battle.findSuit(attack[SUIT_ID_COL])
        atkInfo = SuitBattleGlobals.getSuitAttack(theSuit.dna.name, theSuit.getLevel(), atkType)
        return atkInfo['group'] != SuitBattleGlobals.ATK_TGT_SINGLE

    def __createSuitTargetList(self, attackIndex):
        attack = self.battle.suitAttacks[attackIndex]
        targetList = []
        if attack[SUIT_ATK_COL] == NO_ATTACK:
            self.notify.debug('No attack, no targets')
            return targetList
        debug = self.notify.getDebug()
        if not self.__suitAtkAffectsGroup(attack):
            targetList.append(self.battle.activeToons[attack[SUIT_TGT_COL]])
            if debug:
                self.notify.debug('Suit attack is single target')
        else:
            if debug:
                self.notify.debug('Suit attack is group target')
            for currToon in self.battle.activeToons:
                if debug:
                    self.notify.debug('Suit attack will target toon' + str(currToon))
                targetList.append(currToon)

        return targetList

    def __calcSuitAtkHp(self, attackIndex):
        targetList = self.__createSuitTargetList(attackIndex)
        attack = self.battle.suitAttacks[attackIndex]
        attack[SUIT_BEFORE_TOONS_COL] = 0
        if not targetList:
            return
        reflectedDamage = 0
        atkType = attack[SUIT_ATK_COL]
        theSuit = self.battle.findSuit(attack[SUIT_ID_COL])
        suitId = attack[SUIT_ID_COL]
        splatterReduction = CogStatusEffects.getEffectValue(
            self.__getCogDebuff(suitId, CogStatusEffects.EFFECT_SPLATTERED))
        ringingPenalty = CogStatusEffects.getEffectValue(
            self.__getCogDebuff(suitId, CogStatusEffects.EFFECT_RINGING))
        atkInfo = SuitBattleGlobals.getSuitAttack(theSuit.dna.name, theSuit.getLevel(), atkType)
        # Normal Cog damage was raised in SuitBattleGlobals.  Apply the runtime
        # form bonus here so V2.0 is stronger than normal and Skelecogs are the
        # most dangerous form.  Shrink Ray then reduces that final value.
        balancedAtkHp = SuitBattleGlobals.calculateCogAttackDamage(
            atkInfo['hp'],
            bool(getattr(theSuit, 'getV2Cog', lambda: 0)()),
            bool(getattr(theSuit, 'getSkelecog', lambda: 0)()))
        shrunkAtkHp = self.__applyShrinkAttackReduction(
            balancedAtkHp, attack[SUIT_ID_COL])
        reducedAtkHp = shrunkAtkHp
        if splatterReduction > 0 and reducedAtkHp > 0:
            reducedAtkHp = max(1, int(math.floor(
                float(reducedAtkHp) * (100.0 - splatterReduction) / 100.0 + 0.5)))
            if self.notify.getDebug():
                self.notify.debug('Splattered reduces Cog %d attack damage from %d to %d (-%d%%)' %
                                  (suitId, shrunkAtkHp, reducedAtkHp,
                                   splatterReduction))
        attackSucceeded = False
        for currTarget in range(len(targetList)):
            toonId = targetList[currTarget]
            toon = self.battle.getToon(toonId)
            result = 0
            # Roll the mirror against the incoming attack before normal Cog
            # accuracy.  A successful reflection means the attack reaches the
            # mirror even if the Cog's ordinary accuracy roll would have missed;
            # its full damage is preserved for the return trip to the Cog.
            mirrorReflected = bool(toon) and self.__magicMirrorReflects(toonId)
            if mirrorReflected and not self.TOONS_TAKE_NO_DAMAGE:
                result = reducedAtkHp
            elif toon and toon.immortalMode:
                result = 1
            else:
                if self.TOONS_TAKE_NO_DAMAGE:
                    result = 0
                else:
                    if self.__suitAtkHit(attackIndex, ringingPenalty):
                        result = reducedAtkHp
                        result = self.__applyProtectionShield(result)
            targetIndex = self.battle.activeToons.index(toonId)
            attack[SUIT_HP_COL][targetIndex] = result
            if result > 0 and mirrorReflected:
                attack[SUIT_BEFORE_TOONS_COL] |= 1 << targetIndex
                reflectedDamage += result
            if result > 0:
                attackSucceeded = True
        if ringingPenalty > 0:
            self.__consumeCogDebuff(suitId, CogStatusEffects.EFFECT_RINGING)
        if attackSucceeded and splatterReduction > 0:
            self.__consumeCogDebuff(suitId, CogStatusEffects.EFFECT_SPLATTERED)
        self.__applyMagicMirrorDamage(attackIndex, reflectedDamage)

    def __getToonHp(self, toonDoId):
        handle = self.battle.getToon(toonDoId)
        if handle != None and toonDoId in self.toonHPAdjusts:
            return handle.hp + self.toonHPAdjusts[toonDoId]
        else:
            return 0
        return

    def __getToonMaxHp(self, toonDoId):
        handle = self.battle.getToon(toonDoId)
        if handle != None:
            return handle.maxHp
        else:
            return 0
        return

    def __applySuitAttackDamages(self, attackIndex):
        attack = self.battle.suitAttacks[attackIndex]
        if self.APPLY_HEALTH_ADJUSTMENTS:
            for t in self.battle.activeToons:
                position = self.battle.activeToons.index(t)
                if attack[SUIT_HP_COL][position] <= 0:
                    continue
                if attack[SUIT_BEFORE_TOONS_COL] & 1 << position:
                    # Keep the original damage in the movie record so clients
                    # can fly the attack into the mirror and show it on the Cog,
                    # but never charge it to the protected Toon.
                    continue
                toonHp = self.__getToonHp(t)
                if toonHp - attack[SUIT_HP_COL][position] <= 0:
                    if t in self.magicLampReviveBuffs:
                        # The Magic Lamp revive wish eats this death: consume
                        # the single charge and stand the Toon back up at 1/3
                        # max laff instead of removing them from the battle.
                        self.magicLampReviveBuffs.pop(t, None)
                        handle = self.battle.getToon(t)
                        reviveHp = getMagicLampReviveHp(getattr(handle, 'maxHp', 45))
                        self.magicLampRevivedToons[t] = reviveHp
                        self.toonHPAdjusts[t] = reviveHp - handle.hp
                        if self.notify.getDebug():
                            self.notify.debug('Magic Lamp revive: Toon %d survives at %d laff' % (t, reviveHp))
                        continue
                    if self.notify.getDebug():
                        self.notify.debug('Toon %d has died, removing' % t)
                    self.toonLeftBattle(t)
                    attack[TOON_DIED_COL] = attack[TOON_DIED_COL] | 1 << position
                if self.notify.getDebug():
                    self.notify.debug('Toon ' + str(t) + ' takes ' + str(attack[SUIT_HP_COL][position]) + ' damage')
                self.toonHPAdjusts[t] -= attack[SUIT_HP_COL][position]
                self.notify.debug('Toon ' + str(t) + ' now has ' + str(self.__getToonHp(t)) + ' health')

    def __suitCanAttack(self, suitId):
        if self.__combatantDead(suitId, toon=0) or self.__suitIsLured(suitId) or self.__combatantJustRevived(suitId):
            return 0
        if suitId in self.magicLampSkippedSuits:
            # Dazed by a Magic Lamp skip-turn wish -- this Cog loses its turn.
            if self.notify.getDebug():
                self.notify.debug('Cog %d is dazed by the Magic Lamp -- turn skipped' % suitId)
            return 0
        return 1

    def __updateSuitAtkStat(self, toonId):
        if toonId in self.suitAtkStats:
            self.suitAtkStats[toonId] += 1
        else:
            self.suitAtkStats[toonId] = 1

    def __printSuitAtkStats(self):
        self.notify.debug('Suit Atk Stats:')
        for currTgt in list(self.suitAtkStats.keys()):
            if currTgt not in self.battle.activeToons:
                continue
            tgtPos = self.battle.activeToons.index(currTgt)
            self.notify.debug(' toon ' + str(currTgt) + ' at position ' + str(tgtPos) + ' was attacked ' + str(self.suitAtkStats[currTgt]) + ' times')

        self.notify.debug('\n')

    def __calculateSuitAttacks(self):
        for i in range(len(self.battle.suitAttacks)):
            if i < len(self.battle.activeSuits):
                suitId = self.battle.activeSuits[i].doId
                self.battle.suitAttacks[i][SUIT_ID_COL] = suitId
                if not self.__suitCanAttack(suitId):
                    if self.notify.getDebug():
                        self.notify.debug("Suit %d can't attack" % suitId)
                    continue
                if self.battle.pendingSuits.count(self.battle.activeSuits[i]) > 0 or self.battle.joiningSuits.count(self.battle.activeSuits[i]) > 0:
                    continue
                attack = self.battle.suitAttacks[i]
                attack[SUIT_ID_COL] = self.battle.activeSuits[i].doId
                attack[SUIT_ATK_COL] = self.__calcSuitAtkType(i)
                if attack[SUIT_ATK_COL] is None:
                    self.battle.suitAttacks[i] = getDefaultSuitAttack()
                    continue
                dazeData = self.__consumeCogDebuff(
                    suitId, CogStatusEffects.EFFECT_DAZED)
                dazeChance = CogStatusEffects.getEffectValue(dazeData)
                if dazeChance > 0:
                    lostAttack = random.randint(0, 99) < dazeChance
                    if self.notify.getDebug():
                        self.notify.debug('Dazed Cog %d %s its next attack (%d%% chance)' %
                                          (suitId,
                                           'loses' if lostAttack else 'keeps',
                                           dazeChance))
                    if lostAttack:
                        self.battle.suitAttacks[i] = getDefaultSuitAttack()
                        continue
                attack[SUIT_TGT_COL] = self.__calcSuitTarget(i)
                if attack[SUIT_TGT_COL] == -1:
                    self.battle.suitAttacks[i] = getDefaultSuitAttack()
                    attack = self.battle.suitAttacks[i]
                    self.notify.debug('clearing suit attack, no avail targets')
                    continue
                supportInfo = SuitBattleGlobals.getSuitAttack(
                    self.battle.activeSuits[i].dna.name,
                    self.battle.activeSuits[i].getLevel(), attack[SUIT_ATK_COL])
                if supportInfo['group'] == SuitBattleGlobals.ATK_TGT_COG:
                    if not self.__calculateSupportCogAction(i):
                        self.battle.suitAttacks[i] = getDefaultSuitAttack()
                    continue
                self.__calcSuitAtkHp(i)
                if attack[SUIT_ATK_COL] != NO_ATTACK:
                    if self.__suitAtkAffectsGroup(attack):
                        for currTgt in self.battle.activeToons:
                            self.__updateSuitAtkStat(currTgt)

                    else:
                        tgtId = self.battle.activeToons[attack[SUIT_TGT_COL]]
                        self.__updateSuitAtkStat(tgtId)
                targets = self.__createSuitTargetList(i)
                allTargetsDead = 1
                for currTgt in targets:
                    if self.__getToonHp(currTgt) > 0:
                        allTargetsDead = 0
                        break

                if allTargetsDead:
                    self.battle.suitAttacks[i] = getDefaultSuitAttack()
                    if self.notify.getDebug():
                        self.notify.debug('clearing suit attack, targets dead')
                        self.notify.debug('suit attack is now ' + repr(self.battle.suitAttacks[i]))
                        self.notify.debug('all attacks: ' + repr(self.battle.suitAttacks))
                    attack = self.battle.suitAttacks[i]
                if self.__attackHasHit(attack, suit=1):
                    self.__applySuitAttackDamages(i)
                    self.__applySupportLifesteal(i)
                if self.notify.getDebug():
                    self.notify.debug('Suit attack: ' + str(self.battle.suitAttacks[i]))
                # The hexed Cog has now taken its jinxed swing (forced to miss in
                # __suitAtkHit) -- spend the hex so later rounds are unaffected.
                if self.battle.suitAttacks[i][SUIT_ATK_COL] != NO_ATTACK:
                    self.__spendStarWandHex(suitId)
                # SUIT_BEFORE_TOONS_COL carries this attack's Magic Mirror
                # reflection mask/death state through setMovie; __calcSuitAtkHp
                # reset it before calculation.

    def __updateLureTimeouts(self):
        if self.notify.getDebug():
            self.notify.debug('__updateLureTimeouts()')
            self.notify.debug('Lured suits: ' + str(self.currentlyLuredSuits))
        noLongerLured = []
        for currLuredSuit in list(self.currentlyLuredSuits.keys()):
            self.__incLuredCurrRound(currLuredSuit)
            if self.__luredMaxRoundsReached(currLuredSuit) or self.__luredWakeupTime(currLuredSuit):
                noLongerLured.append(currLuredSuit)

        for currLuredSuit in noLongerLured:
            self.__removeLured(currLuredSuit)

        if self.notify.getDebug():
            self.notify.debug('Lured suits: ' + str(self.currentlyLuredSuits))

    def __initRound(self):
        self.__triggerScorchedEffects()
        if self.CLEAR_SUIT_ATTACKERS:
            self.SuitAttackers = {}
        self.gagRecoilDamages = {}
        self.boomBackfireData = {}
        self.hammerLuredTargets = {}
        self.hammerLuredHeals = {}
        self.knockbackLureLevels = {}
        self.__advanceSupportEffects()
        self.__advanceWizardHatBuffs()
        self.__advanceProtectionShield()
        self.__advanceShrunkSuits()
        self.__advanceMagicMirrors()
        # Magic Lamp: the daze only eats the turn of the round it was wished
        # on, and last round's revive records were committed by __movieDone.
        self.magicLampSkippedSuits = set()
        self.magicLampRevivedToons = {}
        self.magicalSealActivatedThisRound = False
        self.grandFinaleV2SuitIds = set()
        self.__setMagicalSealMovieData(MAGICAL_SEAL_MOVIE_NONE, 0, [])
        self.toonAtkOrder = []
        attacks = findToonAttack(self.battle.activeToons, self.battle.toonAttacks, PETSOS)
        for atk in attacks:
            self.toonAtkOrder.append(atk[TOON_ID_COL])

        attacks = findToonAttack(self.battle.activeToons, self.battle.toonAttacks, FIRE)
        for atk in attacks:
            self.toonAtkOrder.append(atk[TOON_ID_COL])

        for track in range(HEAL, MAX_TRACK_INDEX + 1):
            attacks = findToonAttack(self.battle.activeToons, self.battle.toonAttacks, track)
            if track == TRAP:
                sortedTraps = []
                for atk in attacks:
                    if atk[TOON_TRACK_COL] == TRAP:
                        sortedTraps.append(atk)

                for atk in attacks:
                    if atk[TOON_TRACK_COL] == NPCSOS:
                        sortedTraps.append(atk)

                attacks = sortedTraps
            for atk in attacks:
                self.toonAtkOrder.append(atk[TOON_ID_COL])

        specials = findToonAttack(self.battle.activeToons, self.battle.toonAttacks, NPCSOS)
        toonsHit = 0
        cogsMiss = 0
        for special in specials:
            npc_track = NPCToons.getNPCTrack(special[TOON_TGT_COL])
            if npc_track == NPC_TOONS_HIT:
                BattleCalculatorAI.toonsAlwaysHit = 1
                toonsHit = 1
            elif npc_track == NPC_COGS_MISS:
                BattleCalculatorAI.suitsAlwaysMiss = 1
                cogsMiss = 1

        if self.notify.getDebug():
            self.notify.debug('Toon attack order: ' + str(self.toonAtkOrder))
            self.notify.debug('Active toons: ' + str(self.battle.activeToons))
            self.notify.debug('Toon attacks: ' + str(self.battle.toonAttacks))
            self.notify.debug('Active suits: ' + str(self.battle.activeSuits))
            self.notify.debug('Suit attacks: ' + str(self.battle.suitAttacks))
        self.toonHPAdjusts = {}
        for t in self.battle.activeToons:
            self.toonHPAdjusts[t] = 0

        self.__clearBonuses()
        self.__updateActiveToons()
        self.delayedUnlures = []
        self.__initTraps()
        self.successfulLures = {}
        return (
         toonsHit, cogsMiss)

    def __applyBuildingBusterStreetEffect(self):
        if not getattr(self.battle, 'streetBattle', 0):
            return
        zoneId = self.battle.zoneId
        if ZoneUtil.getWhereName(zoneId, False) != 'street':
            return
        streetId = ZoneUtil.getBranchZone(zoneId)
        planner = self.battle.air.suitPlanners.get(streetId)
        if planner is None:
            self.notify.warning('Building Buster could not find suit planner for street %d.' % streetId)
            return
        for attackIndex in self.toonAtkOrder:
            attack = self.battle.toonAttacks.get(attackIndex)
            if attack is None:
                continue
            track, level = self.__getActualTrackLevel(attack)
            if track != HAMMER_TRACK or AvProps[track][level] != 'buildingbuster':
                continue
            if not any(damage > 0 for damage in attack[TOON_HP_COL]):
                continue
            toonId = attack[TOON_ID_COL]
            toon = self.battle.air.doId2do.get(toonId)
            if toon is None:
                self.notify.warning('Building Buster user %d left before building recovery.' % toonId)
                continue
            recovered = planner.recoverBuildingsForBuildingBuster(
                toon, maxBuildings=3)
            self.battle.air.writeServerEvent(
                'building-buster-used', toonId,
                '%s|%s' % (streetId, recovered))

    def calculateRound(self):
        self.suitDemotions = {}
        longest = max(len(self.battle.activeToons), len(self.battle.activeSuits))
        for t in self.battle.activeToons:
            for j in range(longest):
                self.battle.toonAttacks[t][TOON_HP_COL].append(-1)
                self.battle.toonAttacks[t][TOON_KBBONUS_COL].append(-1)

        for i in range(4):
            for j in range(len(self.battle.activeToons)):
                self.battle.suitAttacks[i][SUIT_HP_COL].append(-1)

        toonsHit, cogsMiss = self.__initRound()
        scorchedSuitIds = self.getScorchedMovieSuitIds()
        for suit in self.battle.activeSuits:
            # The Scorched movie lowers the client health bar before the gag
            # sequence.  Do not reveal that authoritative HP early.
            if suit.isGenerated() and suit.getDoId() not in scorchedSuitIds:
                suit.b_setHP(suit.getHP())

        for suit in self.battle.activeSuits:
            if not hasattr(suit, 'dna'):
                self.notify.warning('a removed suit is in this battle!')
                return None

        self.__calculateToonAttacks()
        self.__applyBuildingBusterStreetEffect()
        self.__finishMagicalSealRound()
        self.__updateLureTimeouts()
        self.__calculateSuitAttacks()
        if toonsHit == 1:
            BattleCalculatorAI.toonsAlwaysHit = 0
        if cogsMiss == 1:
            BattleCalculatorAI.suitsAlwaysMiss = 0
        if self.notify.getDebug():
            self.notify.debug('Toon skills gained after this round: ' + repr(self.toonSkillPtsGained))
            self.__printSuitAtkStats()
        return

    def __calculateFiredCogs():
        import pdb
        pdb.set_trace()

    def toonLeftBattle(self, toonId):
        if self.notify.getDebug():
            self.notify.debug('toonLeftBattle()' + str(toonId))
        if toonId in self.toonSkillPtsGained:
            del self.toonSkillPtsGained[toonId]
        if toonId in self.suitAtkStats:
            del self.suitAtkStats[toonId]
        self.wizardHatBuffs.pop(toonId, None)
        self.magicLampReviveBuffs.pop(toonId, None)
        self.magicMirrors.pop(toonId, None)
        if not self.CLEAR_SUIT_ATTACKERS:
            oldSuitIds = []
            for s in list(self.SuitAttackers.keys()):
                if toonId in self.SuitAttackers[s]:
                    del self.SuitAttackers[s][toonId]
                    if len(self.SuitAttackers[s]) == 0:
                        oldSuitIds.append(s)

            for oldSuitId in oldSuitIds:
                del self.SuitAttackers[oldSuitId]

        self.__clearTrapCreator(toonId)
        self.__clearLurer(toonId)

    def suitLeftBattle(self, suitId):
        if self.notify.getDebug():
            self.notify.debug('suitLeftBattle(): ' + str(suitId))
        self.__removeLured(suitId)
        if suitId in self.SuitAttackers:
            del self.SuitAttackers[suitId]
        self.__removeSuitTrap(suitId)
        self.hexedSuits.pop(suitId, None)
        self.magicLampSkippedSuits.discard(suitId)
        self.supportHealCooldowns.pop(suitId, None)
        self.supportShields.pop(suitId, None)
        self.supportPromotedSuits.discard(suitId)
        self.cogDebuffs.pop(suitId, None)

    def __updateActiveToons(self):
        if self.notify.getDebug():
            self.notify.debug('updateActiveToons()')
        if not self.CLEAR_SUIT_ATTACKERS:
            oldSuitIds = []
            for s in list(self.SuitAttackers.keys()):
                for t in list(self.SuitAttackers[s].keys()):
                    if t not in self.battle.activeToons:
                        del self.SuitAttackers[s][t]
                        if len(self.SuitAttackers[s]) == 0:
                            oldSuitIds.append(s)

            for oldSuitId in oldSuitIds:
                del self.SuitAttackers[oldSuitId]

        for trap in list(self.traps.keys()):
            if self.traps[trap][1] not in self.battle.activeToons:
                self.notify.debug('Trap for toon ' + str(self.traps[trap][1]) + ' will no longer give exp')
                self.traps[trap][1] = 0

    def getSkillGained(self, toonId, track):
        return BattleExperienceAI.getSkillGained(self.toonSkillPtsGained, toonId, track)

    def getLuredSuits(self):
        luredSuits = list(self.currentlyLuredSuits.keys())
        self.notify.debug('Lured suits reported to battle: ' + repr(luredSuits))
        return luredSuits

    def getCogStatusEffects(self):
        """Return server-authoritative effects currently shown on Cog plates.

        Lure stores [currentRound, maxRounds, wakeChance, lurerInfo].  The
        calculator advances currentRound before the movie is sent, so
        maxRounds-currentRound is exactly the number of future rounds the Cog
        remains asleep.
        """
        effectsBySuitId = {}
        for suitId, lureInfo in self.currentlyLuredSuits.items():
            try:
                currentRound = max(0, int(lureInfo[0]))
                maxRounds = max(0, int(lureInfo[1]))
            except (TypeError, ValueError, IndexError):
                continue
            remainingRounds = max(0, maxRounds - currentRound)
            if remainingRounds > 0:
                effectsBySuitId[suitId] = {
                    CogStatusEffects.EFFECT_LURE: remainingRounds}
        for suitId, debuffs in self.cogDebuffs.items():
            if self.battle.findSuit(suitId) is None:
                continue
            effectsBySuitId.setdefault(suitId, {}).update(
                dict((name, dict(data)) for name, data in debuffs.items()))
        return effectsBySuitId

    def getSuitDemotions(self):
        # {suitId: levels} recorded this round by Counterfeit Promotion lures;
        # the battle applies these after the movie has played on all clients.
        return self.suitDemotions

    def getSupportPromotedSuits(self):
        return set(self.supportPromotedSuits)

    def __suitIsLured(self, suitId, prevRound=0):
        inList = suitId in self.currentlyLuredSuits
        if prevRound:
            return inList and self.currentlyLuredSuits[suitId][0] != -1
        return inList

    def __findAvailLureId(self, lurerId):
        luredSuits = list(self.currentlyLuredSuits.keys())
        lureIds = []
        for currLured in luredSuits:
            lurerInfo = self.currentlyLuredSuits[currLured][3]
            lurers = list(lurerInfo.keys())
            for currLurer in lurers:
                currId = lurerInfo[currLurer][1]
                if currLurer == lurerId and currId not in lureIds:
                    lureIds.append(currId)

        lureIds.sort()
        currId = 1
        for currLureId in lureIds:
            if currLureId != currId:
                return currId
            currId += 1

        return currId

    def __addLuredSuitInfo(self, suitId, currRounds, maxRounds, wakeChance, lurer, lureLvl, lureId=-1, npc=0):
        if lureId == -1:
            availLureId = self.__findAvailLureId(lurer)
        else:
            availLureId = lureId
        if npc == 1:
            credit = 0
        else:
            credit = self.itemIsCredit(LURE, lureLvl)
        if suitId in self.currentlyLuredSuits:
            lureInfo = self.currentlyLuredSuits[suitId]
            if lurer not in lureInfo[3]:
                lureInfo[1] += maxRounds
                if wakeChance < lureInfo[2]:
                    lureInfo[2] = wakeChance
                lureInfo[3][lurer] = [
                 lureLvl, availLureId, credit]
        else:
            lurerInfo = {lurer: [lureLvl, availLureId, credit]}
            self.currentlyLuredSuits[suitId] = [
             currRounds, maxRounds, wakeChance, lurerInfo]
        self.notify.debug('__addLuredSuitInfo: currLuredSuits -> %s' % repr(self.currentlyLuredSuits))
        return availLureId

    def __getLurers(self, suitId):
        if self.__suitIsLured(suitId):
            return list(self.currentlyLuredSuits[suitId][3].keys())
        return []

    def __getLuredExpInfo(self, suitId):
        returnInfo = []
        lurers = self.__getLurers(suitId)
        if len(lurers) == 0:
            return returnInfo
        lurerInfo = self.currentlyLuredSuits[suitId][3]
        for currLurer in lurers:
            returnInfo.append([currLurer, lurerInfo[currLurer][0], lurerInfo[currLurer][1], lurerInfo[currLurer][2]])

        return returnInfo

    def __clearLurer(self, lurerId, lureId=-1):
        luredSuits = list(self.currentlyLuredSuits.keys())
        for currLured in luredSuits:
            lurerInfo = self.currentlyLuredSuits[currLured][3]
            lurers = list(lurerInfo.keys())
            for currLurer in lurers:
                if currLurer == lurerId and (lureId == -1 or lureId == lurerInfo[currLurer][1]):
                    del lurerInfo[currLurer]

    def __setLuredMaxRounds(self, suitId, rounds):
        if self.__suitIsLured(suitId):
            self.currentlyLuredSuits[suitId][1] = rounds

    def __setLuredWakeChance(self, suitId, chance):
        if self.__suitIsLured(suitId):
            self.currentlyLuredSuits[suitId][2] = chance

    def __incLuredCurrRound(self, suitId):
        if self.__suitIsLured(suitId):
            self.currentlyLuredSuits[suitId][0] += 1

    def __removeLured(self, suitId):
        if self.__suitIsLured(suitId):
            del self.currentlyLuredSuits[suitId]

    def __luredMaxRoundsReached(self, suitId):
        return self.__suitIsLured(suitId) and self.currentlyLuredSuits[suitId][0] >= self.currentlyLuredSuits[suitId][1]

    def __luredWakeupTime(self, suitId):
        return self.__suitIsLured(suitId) and self.currentlyLuredSuits[suitId][0] > 0 and random.randint(0, 99) < self.currentlyLuredSuits[suitId][2]

    def itemIsCredit(self, track, level):
        if track == PETSOS:
            return 0
        return level < self.creditLevel + GAG_EXP_LEVEL_MARGIN

    def __getActualTrack(self, toonAttack):
        if toonAttack[TOON_TRACK_COL] == NPCSOS:
            track = NPCToons.getNPCTrack(toonAttack[TOON_TGT_COL])
            if track != None:
                return track
            else:
                self.notify.warning('No NPC with id: %d' % toonAttack[TOON_TGT_COL])
        if isPlaceholderGag(toonAttack[TOON_TRACK_COL], toonAttack[TOON_LVL_COL]):
            return PLACEHOLDER_GAG_TRACK
        return toonAttack[TOON_TRACK_COL]

    def __getActualTrackLevel(self, toonAttack):
        if toonAttack[TOON_TRACK_COL] == NPCSOS:
            track, level, hp = NPCToons.getNPCTrackLevelHp(toonAttack[TOON_TGT_COL])
            if track != None:
                return (track, level)
            else:
                self.notify.warning('No NPC with id: %d' % toonAttack[TOON_TGT_COL])
        return getResolvedGagTrackLevel(toonAttack[TOON_TRACK_COL], toonAttack[TOON_LVL_COL])

    def __getActualTrackLevelHp(self, toonAttack):
        if toonAttack[TOON_TRACK_COL] == NPCSOS:
            track, level, hp = NPCToons.getNPCTrackLevelHp(toonAttack[TOON_TGT_COL])
            if track != None:
                return (track, level, hp)
            else:
                self.notify.warning('No NPC with id: %d' % toonAttack[TOON_TGT_COL])
        else:
            if toonAttack[TOON_TRACK_COL] == PETSOS:
                trick = toonAttack[TOON_LVL_COL]
                petProxyId = toonAttack[TOON_TGT_COL]
                trickId = toonAttack[TOON_LVL_COL]
                healRange = PetTricks.TrickHeals[trickId]
                hp = 0
                if petProxyId in simbase.air.doId2do:
                    petProxy = simbase.air.doId2do[petProxyId]
                    if trickId < len(petProxy.trickAptitudes):
                        aptitude = petProxy.trickAptitudes[trickId]
                        hp = int(lerp(healRange[0], healRange[1], aptitude))
                else:
                    self.notify.warning('pet proxy: %d not in doId2do!' % petProxyId)
                return (toonAttack[TOON_TRACK_COL], toonAttack[TOON_LVL_COL], hp)
        track, level = getResolvedGagTrackLevel(toonAttack[TOON_TRACK_COL], toonAttack[TOON_LVL_COL])
        return (track, level, 0)

    def __calculatePetTrickSuccess(self, toonAttack):
        petProxyId = toonAttack[TOON_TGT_COL]
        if petProxyId not in simbase.air.doId2do:
            self.notify.warning('pet proxy %d not in doId2do!' % petProxyId)
            toonAttack[TOON_ACCBONUS_COL] = 1
            return (0, 0)
        petProxy = simbase.air.doId2do[petProxyId]
        trickId = toonAttack[TOON_LVL_COL]
        toonAttack[TOON_ACCBONUS_COL] = petProxy.attemptBattleTrick(trickId)
        if toonAttack[TOON_ACCBONUS_COL] == 1:
            return (0, 0)
        else:
            return (1, 100)
