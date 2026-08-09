"""Conservative, EXP-aware team battle planning for Toon Bots.

The bot planner only returns attacks that use ordinary gag tracks and normal
battle targets.  The battle server performs a second validation pass before it
accepts any returned plan, so a stale target, empty gag slot, placeholder gag,
or over-level gag can never poison the movie packet.

Progression goals:

* prefer gag levels that can earn skill credit in the current battle,
* prefer a weaker track when it can still finish the Cog,
* regularly use a lagging track when it still contributes useful damage,
* still act with any valid owned gag instead of passing for EXP reasons,
* preserve the proven heal, Sound, Lure, and focus-fire behavior,
* never use Drop on an already-lured Cog.
"""

import random

from toontown.bots import BotPersonality
from toontown.toonbase import ToontownBattleGlobals as TTBG

HEAL = TTBG.HEAL_TRACK
LURE = TTBG.LURE_TRACK
SOUND = TTBG.SOUND_TRACK
THROW = TTBG.THROW_TRACK
SQUIRT = TTBG.SQUIRT_TRACK
DROP = TTBG.DROP_TRACK
TRAP = TTBG.TRAP_TRACK
MAGIC = getattr(TTBG, 'MAGIC_TRACK', -1)

def _configuredTracks():
    count = getattr(TTBG, 'NUM_GAG_TRACKS', 0)
    if not count:
        try:
            count = len(TTBG.Levels)
        except Exception:
            count = DROP + 1
    return tuple(range(max(int(count), DROP + 1)))

TRAINABLE_TRACKS = _configuredTracks()
SINGLE_DAMAGE_TRACKS = tuple(
    track for track in TRAINABLE_TRACKS
    if track not in (HEAL, TRAP, LURE, SOUND, MAGIC))
DAMAGE_TRACKS = SINGLE_DAMAGE_TRACKS + (SOUND, TRAP)

HEAL_THRESHOLD = 0.45
SOUND_CROWD = 3
TRAINING_PRIORITY = 0.80
TRAINING_DAMAGE_RATIO = 0.40

# When focus-fire is on, a bot will use its best gag in the team's shared combo
# track rather than its single biggest gag only while that combo gag is at least
# this fraction of its biggest.  Below it, the raw damage lost to join the combo
# outweighs the 20% same-track bonus, so the bot keeps its heavier gag.
COMBO_TRACK_DAMAGE_RATIO = 0.75


def _readBool(name, default):
    try:
        from panda3d.core import ConfigVariableBool
        return bool(ConfigVariableBool(name, default).getValue())
    except Exception:
        return default


def _maxDamageMode():
    """Use each Toon's heaviest owned gag instead of the weakest that trains.

    Default on: the aggressive, damage-first behaviour the server owner asked
    for.  Set ``bot-battle-max-damage 0`` in a .prc to restore the old
    EXP-aware selection that preferred credit-earning and lagging tracks.
    """
    return _readBool('bot-battle-max-damage', True)


def _focusFireMode():
    """Concentrate the team on one Cog, stacking a shared track for the combo.

    Default on.  Set ``bot-battle-focus-fire 0`` to restore the old behaviour
    where each bot independently picked the lowest-HP Cog, which spread single
    kills across the wave and rarely triggered the same-track damage bonus.
    """
    return _readBool('bot-battle-focus-fire', True)


def _isGroup(track, level):
    fn = getattr(TTBG, 'attackAffectsGroup', None)
    if fn is not None:
        try:
            return bool(fn(track, level))
        except Exception:
            pass
    try:
        return bool(TTBG.isGroup(track, level))
    except Exception:
        return False


def _healIncludesCaster(level):
    fn = getattr(TTBG, 'gagHealsCaster', None)
    if fn is None:
        return False
    try:
        return bool(fn(HEAL, level))
    except Exception:
        return False


def _suitHp(suit):
    try:
        return max(0, int(suit.getHP()))
    except Exception:
        return max(0, int(getattr(suit, 'currHP', 0) or 0))


def _suitLevel(suit):
    """BattleCalculatorAI uses getActualLevel() as the exclusive credit cap."""
    try:
        return max(1, int(suit.getActualLevel()))
    except Exception:
        try:
            return max(1, int(suit.getLevel()) + 1)
        except Exception:
            return max(1, int(getattr(suit, 'level', 0) or 0) + 1)


def _creditLevel(suits):
    return max([_suitLevel(suit) for suit in suits] or [1])


def _hpRatio(toon):
    maxHp = getattr(toon, 'maxHp', 0) or 1
    return float(getattr(toon, 'hp', maxHp)) / float(maxHp)


def _trackExp(toon, track):
    try:
        return int(toon.experience.getExp(track))
    except Exception:
        return 0


def _trackLevel(toon, track):
    try:
        return int(toon.experience.getExpLevel(track))
    except Exception:
        return 0


def _trainingPriority(toon, track):
    accessible = []
    for candidate in TRAINABLE_TRACKS:
        try:
            if toon.hasTrackAccess(candidate):
                accessible.append(_trackLevel(toon, candidate))
        except Exception:
            pass
    if not accessible:
        return 0.0

    current = _trackLevel(toon, track)
    priority = float(max(accessible) - current)
    try:
        thresholds = TTBG.Levels[track]
        lower = thresholds[min(current, len(thresholds) - 1)]
        upper = thresholds[min(current + 1, len(thresholds) - 1)]
        if upper > lower:
            progress = float(_trackExp(toon, track) - lower) / float(upper - lower)
            priority += max(0.0, min(1.0, 1.0 - progress)) * 0.25
    except Exception:
        pass
    return priority


def _ownedLevels(toon, track, creditLevel, maxDamage=False):
    """Owned configured levels, preferring credit-safe choices.

    Bots should train intelligently, but they must never PASS while carrying a
    legal gag simply because the current Cog is too low to award EXP for it.

    In ``maxDamage`` mode the credit-safe preference is dropped entirely: every
    owned level is returned so callers can reach for the heaviest gag, even one
    above the Cog's level that earns no EXP.
    """
    try:
        if not toon.hasTrackAccess(track):
            return []
    except Exception:
        return []

    allLevels = []
    creditLevels = []
    placeholderCheck = getattr(TTBG, 'isPlaceholderGag', None)
    for level in range(TTBG.LAST_REGULAR_GAG_LEVEL + 1):
        try:
            if placeholderCheck is not None and placeholderCheck(track, level):
                continue
            if toon.inventory.numItem(track, level) <= 0:
                continue
        except Exception:
            continue
        allLevels.append(level)
        if level < creditLevel + TTBG.GAG_EXP_LEVEL_MARGIN:
            creditLevels.append(level)
    if maxDamage:
        return allLevels
    return creditLevels or allLevels


def _gagDamage(toon, track, level):
    try:
        return max(0, int(TTBG.getAvPropDamage(
            track, level, _trackExp(toon, track))))
    except Exception:
        return 0


def _bestHealLevel(toon, creditLevel, maxDamage=False):
    levels = _ownedLevels(toon, HEAL, creditLevel, maxDamage=maxDamage)
    return levels[-1] if levels else None


def _bestLureLevel(toon, creditLevel, maxDamage=False):
    levels = _ownedLevels(toon, LURE, creditLevel, maxDamage=maxDamage)
    group = [level for level in levels if _isGroup(LURE, level)]
    if group:
        return group[-1]
    return levels[-1] if levels else None


def _bestSoundLevel(toon, creditLevel, maxDamage=False):
    levels = _ownedLevels(toon, SOUND, creditLevel, maxDamage=maxDamage)
    return levels[-1] if levels else None


def _bestTrapGag(toon, creditLevel, maxDamage=False):
    """Return a useful owned Trap for a coordinated Trap+Lure round."""
    choices = []
    for level in _ownedLevels(toon, TRAP, creditLevel, maxDamage=maxDamage):
        damage = _gagDamage(toon, TRAP, level)
        if damage <= 0:
            continue
        choices.append({
            'level': level,
            'damage': damage,
            'training': _trainingPriority(toon, TRAP),
        })
    if not choices:
        return None
    toonId = int(getattr(toon, 'doId', 0) or 0)
    if maxDamage:
        chosen = max(choices, key=lambda gag: (gag['damage'], gag['level']))
        return TRAP, chosen['level'], chosen['damage']
    trainingFocus = BotPersonality.profileFor(toonId)['trainingFocus']
    chosen = max(choices, key=lambda gag: (
        gag['training'] * trainingFocus,
        gag['damage'], gag['level']))
    return TRAP, chosen['level'], chosen['damage']


def _singleDamageGags(toon, creditLevel, luredTarget=False, maxDamage=False):
    """Return safe single-target damage gags as dictionaries."""
    gags = []
    for track in SINGLE_DAMAGE_TRACKS:
        if luredTarget and track == DROP:
            continue
        for level in _ownedLevels(toon, track, creditLevel, maxDamage=maxDamage):
            if _isGroup(track, level):
                continue
            damage = _gagDamage(toon, track, level)
            if damage <= 0:
                continue
            gags.append({
                'damage': damage,
                'track': track,
                'level': level,
                'training': _trainingPriority(toon, track),
            })
    gags.sort(key=lambda gag: (gag['damage'], gag['track'], gag['level']))
    return gags


def _groupDamageGags(toon, creditLevel, luredTargets=False, maxDamage=False):
    """Return configured group-damage gags, including MMO Overhaul tracks."""
    gags = []
    for track in SINGLE_DAMAGE_TRACKS:
        if luredTargets and track == DROP:
            continue
        for level in _ownedLevels(toon, track, creditLevel, maxDamage=maxDamage):
            if not _isGroup(track, level):
                continue
            damage = _gagDamage(toon, track, level)
            if damage <= 0:
                continue
            gags.append({
                'damage': damage,
                'track': track,
                'level': level,
                'training': _trainingPriority(toon, track),
            })
    gags.sort(key=lambda gag: (gag['damage'], gag['track'], gag['level']))
    return gags


def _pickGroupDamageGag(toon, creditLevel, luredTargets=False, maxDamage=False):
    gags = _groupDamageGags(toon, creditLevel, luredTargets=luredTargets,
                            maxDamage=maxDamage)
    if not gags:
        return None
    if maxDamage:
        chosen = max(gags, key=lambda gag: (gag['damage'], gag['level']))
        return chosen['track'], chosen['level'], chosen['damage']
    chosen = max(gags, key=lambda gag: (
        gag['training'] >= TRAINING_PRIORITY,
        gag['damage'], gag['training'], gag['level']))
    return chosen['track'], chosen['level'], chosen['damage']


def _pickDamageGag(toon, targetHp, creditLevel, luredTarget=False):
    """Pick a safe gag without allowing the strongest track to monopolize play."""
    gags = _singleDamageGags(toon, creditLevel, luredTarget=luredTarget)
    if not gags:
        return None

    toonId = int(getattr(toon, 'doId', 0) or 0)
    profile = BotPersonality.profileFor(toonId)

    def personalityScore(gag):
        affinity = BotPersonality.trackAffinity(toonId, gag['track'])
        # Tiny per-round jitter prevents one Toon from selecting the exact same
        # equivalent gag forever, while damage/credit safety remains dominant.
        return (gag['training'] * profile['trainingFocus']
                + affinity * 0.35 + random.random() * 0.08)

    killers = [gag for gag in gags if gag['damage'] >= targetHp]
    if killers:
        smallestKill = min(gag['damage'] for gag in killers)
        near = [gag for gag in killers
                if gag['damage'] <= max(smallestKill + 4, smallestKill * 1.35)]
        chosen = max(near, key=lambda gag: (
            personalityScore(gag), -gag['damage'], gag['level']))
        return chosen['track'], chosen['level'], chosen['damage']

    strongestDamage = max(gag['damage'] for gag in gags)
    training = [gag for gag in gags
                if gag['training'] >= TRAINING_PRIORITY
                and gag['damage'] >= max(1, strongestDamage * TRAINING_DAMAGE_RATIO)]
    if training:
        chosen = max(training, key=lambda gag: (
            personalityScore(gag), gag['damage'], gag['level']))
    else:
        viable = [gag for gag in gags
                  if gag['damage'] >= max(1, strongestDamage * 0.82)]
        chosen = max(viable, key=lambda gag: (
            personalityScore(gag), gag['damage'], gag['level']))
    return chosen['track'], chosen['level'], chosen['damage']


def _pickHighestGag(toon, creditLevel, luredTarget=False, preferTrack=None):
    """The Toon's heaviest single-target gag, biased toward ``preferTrack``.

    ``preferTrack`` lets the team pile the *same* track onto one Cog for the
    server's same-track combo bonus (BattleCalculatorAI.DamageBonuses).  It is
    honoured only when the Toon's best gag in that track is within
    COMBO_TRACK_DAMAGE_RATIO of its overall best, so a Toon never throws away a
    much bigger gag just to join a combo -- that would defeat the "use your
    highest gag" rule for a smaller net hit.
    """
    gags = _singleDamageGags(toon, creditLevel, luredTarget=luredTarget,
                             maxDamage=True)
    if not gags:
        return None
    overall = max(gags, key=lambda gag: (gag['damage'], gag['level']))
    if preferTrack is not None and preferTrack != overall['track']:
        inTrack = [gag for gag in gags if gag['track'] == preferTrack]
        if inTrack:
            combo = max(inTrack, key=lambda gag: (gag['damage'], gag['level']))
            if combo['damage'] >= overall['damage'] * COMBO_TRACK_DAMAGE_RATIO:
                return preferTrack, combo['level'], combo['damage']
    return overall['track'], overall['level'], overall['damage']


def planTeamAttacks(battle, botIds):
    result = {}
    maxDamage = _maxDamageMode()
    focusMode = _focusFireMode()
    suits = [suit for suit in battle.activeSuits if _suitHp(suit) > 0]
    activeToons = list(battle.activeToons)
    luredIds = set()
    for luredSuit in getattr(battle, 'luredSuits', []):
        try:
            luredIds.add(int(getattr(luredSuit, 'doId', luredSuit)))
        except (TypeError, ValueError):
            continue
    creditLevel = _creditLevel(suits)

    bots = []
    for botId in botIds:
        toon = battle.getToon(botId)
        if toon is None:
            result[botId] = None
        else:
            bots.append((botId, toon))

    if not suits or not bots:
        for botId, _toon in bots:
            result[botId] = None
        return result

    assigned = set()

    # One healer per round. Group Toon-Up may target its caster only when the
    # source explicitly marks that gag as including the caster.
    hurt = []
    for toonId in activeToons:
        toon = battle.getToon(toonId)
        if toon is not None:
            hurt.append((_hpRatio(toon), toonId, toon))
    hurt.sort()
    if hurt:
        lowestRatio, hurtId, _hurtToon = hurt[0]
        # Cautious Toons heal somewhat earlier; brave Toons hold their attack
        # unless someone is genuinely in danger.  The band stays close to the
        # original threshold, so this is personality rather than difficulty.
        healerThreshold = max([
            HEAL_THRESHOLD + max(0.0, 0.92 -
                BotPersonality.profileFor(getattr(toon, 'doId', 0))['bravery'])
                * 0.22
            for _botId, toon in bots] or [HEAL_THRESHOLD])
    else:
        lowestRatio, hurtId, healerThreshold = 1.0, 0, HEAL_THRESHOLD
    if hurt and lowestRatio < healerThreshold:
        healers = sorted(bots,
                         key=lambda pair: (-_trainingPriority(pair[1], HEAL),
                                           pair[0]))
        for botId, toon in healers:
            healLevel = _bestHealLevel(toon, creditLevel, maxDamage=maxDamage)
            if healLevel is None:
                continue
            if botId == hurtId and not _healIncludesCaster(healLevel):
                continue
            result[botId] = (HEAL, healLevel, hurtId)
            assigned.add(botId)
            break

    damagers = [(botId, toon) for botId, toon in bots if botId not in assigned]
    damagers.sort(
        key=lambda pair: max(
            [gag['damage'] for gag in _singleDamageGags(
                pair[1], creditLevel, maxDamage=maxDamage)] or [0]),
        reverse=True)

    remaining = {suit.doId: _suitHp(suit) for suit in suits}

    def liveTargets():
        live = [suitId for suitId, hp in remaining.items() if hp > 0]
        if not live:
            # Projected damage is only planning information.  Real players may
            # miss, and Toon AI should not pass merely because earlier gags are
            # expected to finish the wave.  Deliberate overkill is valid.
            live = list(remaining)
        live.sort(key=lambda suitId: (suitId not in luredIds,
                                      max(1, remaining[suitId])))
        return live

    plan = {}
    comboIds = set()

    # Real groups commonly pair Trap with Lure.  The old planner excluded Trap
    # from all damage choices, so AI Toons could own an entire track and never
    # use it.  Build at most one validated combo before ordinary focus-fire.
    if not luredIds and len(damagers) >= 2 and random.random() < 0.62:
        pairChoices = []
        for trapperId, trapper in damagers:
            trapPick = _bestTrapGag(trapper, creditLevel, maxDamage=maxDamage)
            if trapPick is None:
                continue
            for lurerId, lurer in damagers:
                if lurerId == trapperId:
                    continue
                lureLevel = _bestLureLevel(lurer, creditLevel,
                                           maxDamage=maxDamage)
                if lureLevel is None:
                    continue
                trapTraining = _trainingPriority(trapper, TRAP)
                lureTraining = _trainingPriority(lurer, LURE)
                pairChoices.append((
                    trapTraining + lureTraining,
                    trapPick[2], trapperId, trapper,
                    lurerId, lurer, lureLevel, trapPick))
        if pairChoices:
            pairChoices.sort(key=lambda item: (item[0], item[1]), reverse=True)
            (_score, _damage, trapperId, _trapper,
             lurerId, _lurer, lureLevel, trapPick) = pairChoices[0]
            trapTarget = max(remaining, key=lambda suitId: remaining[suitId])
            trapTrack, trapLevel, trapDamage = trapPick
            plan[trapperId] = (trapTrack, trapLevel, trapTarget)
            plan[lurerId] = (LURE, lureLevel, trapTarget)
            comboIds.update((trapperId, lurerId))
            if _isGroup(trapTrack, trapLevel):
                for suitId in list(remaining):
                    remaining[suitId] -= trapDamage
            else:
                remaining[trapTarget] -= trapDamage

    # Focus-fire bookkeeping.  ``focusCog`` is the Cog the team is currently
    # piling onto and ``comboTrack`` is the track the first attacker on it
    # chose; later attackers reuse that track (their heaviest gag in it) so the
    # server's same-track combo bonus applies.  The focus only moves once its
    # Cog is projected dead, which keeps single kills from being sprayed one
    # per Cog across the whole wave.
    focusCog = None
    comboTrack = None

    for botId, toon in damagers:
        if botId in comboIds:
            continue
        live = liveTargets()
        if not live:
            plan[botId] = None
            continue
        actualLive = [suitId for suitId, hp in remaining.items() if hp > 0]
        liveCount = len(actualLive) if actualLive else len(live)

        # Sound answers a whole crowd at once; it is a team play, not a split.
        soundLevel = (_bestSoundLevel(toon, creditLevel, maxDamage=maxDamage)
                      if liveCount >= SOUND_CROWD and not luredIds else None)
        if soundLevel is not None:
            damage = _gagDamage(toon, SOUND, soundLevel)
            for suitId in list(remaining):
                if remaining[suitId] > 0:
                    remaining[suitId] -= damage
            plan[botId] = (SOUND, soundLevel, live[0])
            continue

        # A group damage gag hits every Cog at once -- which spreads damage
        # across the wave, the opposite of focus-fire.  So in focus mode it is
        # only a fallback (handled below, when the Toon owns no single-target
        # gag); in legacy mode it keeps its old precedence when 2+ Cogs live.
        if not focusMode:
            groupPick = None
            if liveCount >= 2:
                groupPick = _pickGroupDamageGag(
                    toon, creditLevel, luredTargets=bool(luredIds),
                    maxDamage=maxDamage)
            if groupPick is not None:
                track, level, damage = groupPick
                for suitId in list(remaining):
                    remaining[suitId] -= damage
                plan[botId] = (track, level, live[0])
                continue

        if focusMode:
            # Keep hammering the current focus until it drops, then move to the
            # next-priority Cog (lured first, else lowest remaining HP).
            if focusCog is None or remaining.get(focusCog, 0) <= 0:
                focusCog = live[0]
                comboTrack = None
            targetId = focusCog
            pick = _pickHighestGag(
                toon, creditLevel,
                luredTarget=targetId in luredIds,
                preferTrack=comboTrack)
            if pick is None:
                # No single-target gag; a custom all-target gag may be all the
                # Toon owns.
                pick = _pickGroupDamageGag(
                    toon, creditLevel, luredTargets=bool(luredIds),
                    maxDamage=maxDamage)
                if pick is None:
                    plan[botId] = None
                    continue
                track, level, damage = pick
                for suitId in list(remaining):
                    remaining[suitId] -= damage
                plan[botId] = (track, level, targetId)
                continue
            track, level, damage = pick
            if comboTrack is None:
                comboTrack = track
            remaining[targetId] -= damage
            plan[botId] = (track, level, targetId)
            continue

        # Legacy (focus-fire off): each bot independently picks the lowest-HP
        # Cog with an EXP-aware gag.
        targetId = live[0]
        pick = _pickDamageGag(
            toon,
            max(1, remaining[targetId]),
            creditLevel,
            luredTarget=targetId in luredIds,
        )
        if pick is None:
            pick = _pickGroupDamageGag(
                toon, creditLevel, luredTargets=bool(luredIds),
                maxDamage=maxDamage)
        if pick is None:
            plan[botId] = None
            continue
        track, level, damage = pick
        if _isGroup(track, level):
            for suitId in list(remaining):
                remaining[suitId] -= damage
        else:
            remaining[targetId] -= damage
        plan[botId] = (track, level, targetId)

    survivors = [suitId for suitId, hp in remaining.items() if hp > 0]
    unluredSurvivor = next((suitId for suitId in survivors
                            if suitId not in luredIds), None)

    # Keep the proven anti-stalemate rule: only replace a damage action with
    # Lure when at least one *other* bot remains able to attack. Also refuse to
    # create a Lure+Drop conflict in the same planned round.
    if unluredSurvivor is not None:
        for botId, toon in reversed(damagers):
            if botId in comboIds:
                continue
            lureLevel = _bestLureLevel(toon, creditLevel, maxDamage=maxDamage)
            if lureLevel is None:
                continue
            # A lure-only Toon may act as long as some other Toon still deals
            # damage.  When this candidate already has a damage plan, the same
            # rule prevents replacing the party's only attack with Lure.
            otherDamage = any(
                otherId != botId and plan.get(otherId) is not None
                and plan[otherId][0] in DAMAGE_TRACKS
                for otherId, _otherToon in damagers)
            if not otherDamage:
                continue
            newlyLuredIds = (set(remaining) if _isGroup(LURE, lureLevel)
                                else {unluredSurvivor})
            conflictingAttack = any(
                otherId != botId
                and plan.get(otherId) is not None
                and (plan[otherId][0] == SOUND
                     or (plan[otherId][0] == DROP
                         and plan[otherId][2] in newlyLuredIds))
                for otherId, _otherToon in damagers)
            if conflictingAttack:
                continue
            plan[botId] = (LURE, lureLevel, unluredSurvivor)
            break

    for botId, _toon in damagers:
        result[botId] = plan.get(botId)
    return result


def maybeSayBattlePhrase(_battle, _plans):
    """Intentionally disabled inside the attack-selection critical section.

    Bots still use stock SpeedChat for normal social responses. Open battle
    chatter is kept out of the response/movie handshake because an avatar chat
    update at that exact point can race the client battle state on this source.
    """
    return
