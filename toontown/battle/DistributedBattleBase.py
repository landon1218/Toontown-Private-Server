"""Compatibility loader for a battle module whose source file was lost.

The previous startup patch tried to load the preserved bytecode from
``__pycache__``.  That is unsafe because importing this source file can cause
Python to overwrite that same cache entry with the loader itself.  Keep the
real preserved bytecode in ``_preserved_pyc`` instead and load it from there.
"""

import importlib.machinery
import importlib.util
import os
import sys


_MODULE_NAME = os.path.splitext(os.path.basename(__file__))[0]
_PRESERVED_DIR = os.path.join(os.path.dirname(__file__), '_preserved_pyc')
_PRESERVED_FILE = os.path.join(_PRESERVED_DIR, _MODULE_NAME + '.cpython-39.pyc')


def _load_preserved_module():
    if not os.path.exists(_PRESERVED_FILE):
        raise ModuleNotFoundError(
            'Missing preserved bytecode for %s at %s' % (_MODULE_NAME, _PRESERVED_FILE)
        )

    cache_tag = getattr(sys.implementation, 'cache_tag', '')
    if cache_tag and cache_tag != 'cpython-39':
        raise RuntimeError(
            '%s requires the preserved Python 3.9 bytecode, but this runtime is %s. '
            'Run the game with the Panda3D Python 3.9 runtime used by Open Toontown.'
            % (_MODULE_NAME, cache_tag)
        )

    preserved_name = (__package__ or 'toontown.battle') + '._preserved_' + _MODULE_NAME
    loader = importlib.machinery.SourcelessFileLoader(preserved_name, _PRESERVED_FILE)
    spec = importlib.util.spec_from_file_location(preserved_name, _PRESERVED_FILE, loader=loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[preserved_name] = module
    loader.exec_module(module)
    return module


_preserved_module = _load_preserved_module()

for _key, _value in _preserved_module.__dict__.items():
    if _key in ('__name__', '__package__', '__loader__', '__spec__', '__file__', '__cached__'):
        continue
    globals()[_key] = _value

__all__ = [name for name in globals() if not name.startswith('_')]

# The preserved client battle class contains the stock Toontown validation that
# rejects every Toon-Up selection when only one Toon is active.  Laughing Gas
# is intentionally different: it is a group Toon-Up that includes its caster,
# so the inventory and TownBattle UI are allowed to select it in a solo battle.
# Intercept only that one case before the preserved handler discards the
# selection and leaves the client sitting on the "Please wait..." panel.
try:
    from toontown.toonbase import ToontownBattleGlobals as _battle_globals

    _original_handle_local_toon_battle_event = getattr(
        DistributedBattleBase,
        '_DistributedBattleBase__handleLocalToonBattleEvent',
    )

    def _handle_local_toon_battle_event_with_self_heal(self, response):
        try:
            if (
                isinstance(response, dict)
                and response.get('mode') == 'Attack'
                and _battle_globals.gagTargetsToon(
                    response.get('track', -1), response.get('level', -1)
                )
            ):
                track = int(response.get('track'))
                level = int(response.get('level'))
                target_index = int(response.get('target', -1))
                active_toons = getattr(self, 'activeToons', ())
                if target_index < 0 or target_index >= len(active_toons):
                    self.notify.warning('Wizard Hat selected invalid Toon index %d' % target_index)
                    return
                target = active_toons[target_index]
                target_id = int(getattr(target, 'doId', target))
                caster_id = int(getattr(base.localAvatar, 'doId', base.localAvatar))
                self.d_requestAttack(caster_id, track, level, target_id)
                self.choseAttackAlready = 1
                return
            if (
                isinstance(response, dict)
                and response.get('mode') == 'Attack'
                and int(response.get('track', -1)) == _battle_globals.HEAL_TRACK
                and _battle_globals.gagHealsCaster(
                    response.get('track', -1), response.get('level', -1)
                )
                and len(getattr(self, 'activeToons', ())) == 1
            ):
                track = int(response.get('track'))
                level = int(response.get('level'))
                # Client activeToons contains DistributedToon objects, while the
                # requestAttack DC field requires a numeric Toon doId.  Passing
                # the object itself makes the update fail to pack and leaves the
                # UI parked forever on the "Please wait..." panel.
                caster = self.activeToons[0]
                caster_id = int(getattr(caster, 'doId', caster))
                self.notify.debug(
                    'got a solo self-healing Toon-Up attack: track=%d level=%d caster=%d'
                    % (track, level, caster_id)
                )
                # Laughing Gas heals every active Toon, including its caster.
                # Supplying the caster's doId gives the AI a valid heal target
                # while its group-heal calculator still builds the full target
                # list from activeToons.
                self.d_requestAttack(caster_id, track, level, caster_id)
                self.choseAttackAlready = 1
                return
        except Exception as error:
            self.notify.warning(
                'solo self-healing Toon-Up compatibility path failed: %s' % error
            )

        return _original_handle_local_toon_battle_event(self, response)

    setattr(
        DistributedBattleBase,
        '_DistributedBattleBase__handleLocalToonBattleEvent',
        _handle_local_toon_battle_event_with_self_heal,
    )
except Exception as error:
    # Keep the compatibility loader usable even if a future preserved class no
    # longer exposes the stock private handler under the expected name.
    print('DistributedBattleBase: could not install self-heal input fix: %s' % error)

# The preserved class predates Magical Seal's five movie fields.  Keep its
# original behavior, but forward the expanded packet to the source-owned Movie
# class so delayed release damage, deaths and revives stay authoritative.
try:
    from toontown.toonbase import ToontownBattleGlobals as _battle_globals

    def _set_movie_with_magical_seal(self, active, *movie_args):
        if getattr(self, '_DistributedBattleBase__battleCleanedUp', False):
            return
        self.notify.debug('setMovie()')
        if int(active) != 1:
            return
        if len(movie_args) == 70:
            movie_args = movie_args + (
                _battle_globals.MAGICAL_SEAL_MOVIE_NONE, 0, [], [], []
            )
        self.movie.genAttackDicts(*movie_args)

    DistributedBattleBase.setMovie = _set_movie_with_magical_seal
except Exception as error:
    print('DistributedBattleBase: could not install Magical Seal movie fields: %s' % error)


# The stock setMembers field only carries a string of lured Cog indices.  The AI
# now transports a compact, versioned Cog-status payload in that same field.
# Decode it before the preserved class sees it, then refresh the custom Cog
# panels after the stock member adjustment has completed.
try:
    from toontown.battle import CogStatusEffects as _cog_status_effects

    _original_set_members = DistributedBattleBase.setMembers

    def _set_members_with_cog_status_effects(
            self, suits, suitsJoining, suitsPending, suitsActive, suitsLured,
            suitTraps, toons, toonsJoining, toonsPending, toonsActive,
            toonsRunning, timestamp):
        legacyLured, effectsBySuitId = _cog_status_effects.decodeCogStatusEffects(
            suits, suitsLured)
        self.cogStatusEffects = effectsBySuitId
        oldToons = _original_set_members(
            self, suits, suitsJoining, suitsPending, suitsActive, legacyLured,
            suitTraps, toons, toonsJoining, toonsPending, toonsActive,
            toonsRunning, timestamp)
        townBattle = getattr(self, 'townBattle', None)
        # _original_set_members can cause the local Toon to leave the battle
        # and unload the current place.  In that case TownBattle.cleanup() has
        # already deleted cogPanels by the time control returns here.
        if (townBattle is not None and
                not getattr(townBattle, '_cogStatusUiCleanedUp', False) and
                hasattr(townBattle, 'setCogStatusEffects')):
            townBattle.setCogStatusEffects(effectsBySuitId)
        return oldToons

    DistributedBattleBase.setMembers = _set_members_with_cog_status_effects
except Exception as error:
    print('DistributedBattleBase: could not install Cog status effects: %s' % error)
