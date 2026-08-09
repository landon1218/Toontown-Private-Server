"""Client movies for persistent Cog status effects."""

from direct.interval.IntervalGlobal import ActorInterval, Func, Parallel, Sequence, Wait

from toontown.toonbase.ToontownBattleGlobals import BOOM_TRACK
from . import CogStatusEffects, MovieCamera, MovieUtil


def _sourceToon(battle):
    for entry in getattr(battle, 'activeToons', ()):
        toonId = getattr(entry, 'doId', entry)
        toon = battle.findToon(toonId)
        if toon is not None:
            return toon
    return getattr(base, 'localAvatar', None)


def _scorchedTargets(battle):
    targets = []
    effectsBySuitId = getattr(battle, 'cogStatusEffects', {}) or {}
    for suitId, effects in effectsBySuitId.items():
        effectData = effects.get(CogStatusEffects.EFFECT_SCORCHED)
        damage = CogStatusEffects.getEffectValue(effectData)
        if damage <= 0:
            continue
        suit = battle.findSuit(int(suitId))
        if suit is None:
            continue
        targets.append((suit, damage))
    return targets


def _targetTrack(battle, suit, damage, sourceToon):
    currentHp = max(0, int(getattr(suit, 'currHP', 0)))
    lethal = currentHp > 0 and damage >= currentHp
    revives = 0
    try:
        revives = int(suit.getSkeleRevives())
    except Exception:
        pass

    response = Sequence(
        Func(suit.showHpText, -int(damage), openEnded=0, attackTrack=BOOM_TRACK),
        Func(suit.updateHealthBar, int(damage)),
        Wait(0.12))
    if lethal and revives > 0:
        response.append(MovieUtil.createSuitReviveTrack(suit, sourceToon, battle))
    elif lethal:
        response.append(MovieUtil.createSuitDeathTrack(suit, sourceToon, battle))
    else:
        response.append(ActorInterval(suit, 'flail'))
        response.append(Func(suit.loop, 'neutral'))
    return response


def doScorchedTicks(battle):
    """Play pending Boom delayed damage before the new gag sequence."""
    targets = _scorchedTargets(battle)
    if not targets:
        return (None, None)

    sourceToon = _sourceToon(battle)
    tickTrack = Parallel()
    suits = []
    for suit, damage in targets:
        suits.append(suit)
        tickTrack.append(_targetTrack(battle, suit, damage, sourceToon))

    track = Sequence(Wait(0.15), tickTrack, Wait(0.25), name='scorched-ticks')
    return (track, MovieCamera.suitGroupShot(suits, track.getDuration()))
