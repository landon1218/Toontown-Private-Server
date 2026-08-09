"""Per-bot behavior and player-style directional input driver.

Waypoints are only high-level destinations.  A BotWalker performs every
low-level step from the same forward/reverse/left/right inputs and collision
shape used by a real toon, while smooth-node broadcasts continue to drive the
normal client-side walk/run/reverse animations.

Besides idle wandering, a bot periodically takes a "trip" to a POI (point of
interest) from its zone config: it breadth-first-searches the waypoint graph
to the node nearest the POI, walks the node path, then takes one final
approach leg to the POI itself and lingers there.  A bot with a toontask
prefers the POI its task NPC lives at (Toon HQ, a shop door, or the tunnel
to the NPC's street), so bots visibly head off toward their task giver.
"""

import math
import random
import traceback

from direct.distributed import ClockDelta
from direct.showbase.PythonUtil import fitDestAngle2Src
from direct.task import Task
from otp.otpbase import OTPGlobals
from toontown.bots import BotChat
from toontown.bots import BotBosses
from toontown.bots import BotDecisions
from toontown.bots import BotFactories
from toontown.bots import BotFacilities
from toontown.bots import BotPersonality
from toontown.bots import BotQuests
from toontown.bots import BotTeleport
from toontown.bots import BotTunnels
from toontown.bots.BotCollisionWorld import collisionZoneFor
from toontown.bots.BotSuitObstacles import SUIT_COLLIDER_RADIUS, suitWorldPos
from toontown.bots.BotWalker import BotWalker
from toontown.hood import ZoneUtil
from toontown.quest import Quests
from toontown.toonbase import TTLocalizer
from toontown.toonbase import ToontownBattleGlobals
from toontown.toonbase import ToontownGlobals

ARRIVE_DISTANCE = 1.25
BROADCAST_PERIOD = 0.2
STUCK_CHECK_PERIOD = 1.0
STUCK_DISTANCE = 0.35
NAV_PROGRESS_EPSILON = 0.75
NAV_NO_PROGRESS_SECONDS = 3.75
NAV_MAX_RECOVERIES = 3
LOCAL_NAV_NO_PROGRESS_SECONDS = 3.0
LOCAL_NAV_MAX_RECOVERIES = 2
# Slowest a Toon drives forward while it is correcting its heading.  Speed
# gives way to the turn (see __steeringInputs) but never all the way to a
# standstill, or a Toon lining up a doorway would creep the last few feet.
TURN_SPEED_FLOOR = 0.12
# Stand-off for the walk up to a shop or HQ counter.  The walker's own wall
# sphere is 1.4 units, so the 0.7 default this used to inherit asked a Toon to
# put its centre nearer the spot than its own body radius allows -- an arrival
# test that could never pass.  Every bot in the live log stalled at 1.4-2.2
# units and then ground the recovery shuffle in front of the shopkeeper.
NPC_ARRIVE_DISTANCE = 2.2
WALK_MOVING = 0
WALK_ARRIVED = 1
WALK_FAILED = 2
POI_FAILURE_COOLDOWN = 35.0
POI_FAILURE_COOLDOWN_MAX = 180.0
# Playground POI routes run up to ~40 graph nodes and any single leg can be
# obstructed, so end-to-end arrival is roughly (1 - perLegFailure)^routeLength.
# With only one re-route allowed, barely a tenth of trips ever completed --
# bots spent their lives re-picking errands they never reached, which is what
# made them look like they were milling about instead of playing.  Each retry
# re-anchors to the node the Toon actually stands on, so the budget buys real
# progress rather than repeated attempts at the same failing step.
TRIP_REROUTE_BUDGET = 6
# A retry must actually get closer to the POI than any earlier attempt did;
# this much improvement counts as progress.
TRIP_REROUTE_PROGRESS = 3.0
# Consecutive retries allowed to make no headway before giving the POI up.
TRIP_REROUTE_MAX_STALLS = 2
# Wall-clock ceiling on one POI trip, re-routes included.  The retry budget
# bounds *attempts*, not time, and the two interact badly: a re-route that gets
# closer refunds the stall counter, so a Toon could alternate closing and
# stalling and keep its budget alive while every leg underneath it burned a
# full deadline.  That is minutes of one Toon working at one door in plain
# sight of the playground, which is the single worst thing a spectator sees.
TRIP_TIME_BUDGET = 75.0
WORLD_RETRY_PERIOD = 30.0

# Small, deliberately infrequent bits of hesitation keep a crowd from looking
# like copies of one pathing script.  These are ordinary Toon emote indices
# (Wave, Shrug, Think, Bored, Confused); clients return to locomotion after the
# emote track finishes.
IDLE_EMOTE_CHANCE = 0.05
IDLE_EMOTES = (0, 5, 7, 8, 11)
# Bundled torso animation lengths plus a small settle beat.  Bored is notably
# longer than the others (160 frames / 24 fps), so one blanket short delay
# would let that emote slide into the next walking leg.
IDLE_EMOTE_HOLD_SECONDS = {
    0: 3.6,   # Wave
    5: 2.45,  # Shrug
    7: 4.3,   # Think
    8: 7.0,   # Bored
    11: 3.35,  # Confused
}
IDLE_TURN_CHANCE = 0.35

# Standing away from the keyboard.  Every other behaviour in this file is a
# Toon deciding to do something; nothing modelled a player who simply stopped.
# A cast that is purposeful every single second, for hours, is the last big
# tell left once movement and battle look right -- so a bot occasionally just
# stops where it stands for a few minutes.
#
# An AFK Toon is deliberately *inert*: no emote, no turn, no chat, no sit, and
# it declines every recruitment offer (see isAfk).  Half-measures read worse
# than nothing, because a Toon that keeps glancing around while "away" is
# obviously still being driven.
AFK_CHANCE = 0.018
AFK_SECONDS = (55.0, 420.0)
# Occasionally somebody does not come back at all.  The manager sees this
# through wantsSessionEnd and picks the bot for its next logout.
AFK_LONG_CHANCE = 0.16
AFK_LONG_SECONDS = (420.0, 900.0)
AFK_ABANDON_CHANCE = 0.22
# Share of a district's online bots allowed to be AFK at once.  Without a cap,
# a quiet hour could park a third of the cast and starve the help/summon
# systems of anyone able to answer.
AFK_POPULATION_SHARE = 0.10

# Jumping while running.  Toontown players jump more or less constantly, and
# its total absence is recognisable at a glance.  Chance is evaluated per
# opportunity (see __maybeJump), not per frame.
JUMP_CHANCE = 0.30
JUMP_INTERVAL_SECONDS = (2.6, 11.0)
# Do not jump on a final approach, in a doorway, or while threading past a Cog:
# a hop that lands you short of a door looks like a bug, not like play.
JUMP_MIN_DISTANCE = 14.0

# Pausing mid-route to look around, the way a player checks where they are.
# The navigation watchdog has to be told, or a deliberate stop reads as being
# stuck and triggers a recovery.
ROUTE_PAUSE_CHANCE = 0.055
ROUTE_PAUSE_SECONDS = (0.6, 2.6)
ROUTE_PAUSE_INTERVAL_SECONDS = (9.0, 26.0)

# Two bots that have just talked stay quiet for a while, so a pair loitering
# in the same corner of the playground does not chatter every idle beat.
SMALL_TALK_COOLDOWN = 90.0

# Building visits (Toon HQ / gag shop).
VISIT_DURATION_LIMIT = 75.0     # hard wall-clock cap on one visit
DOOR_TRANSIT_SECONDS = 2.3      # queue-up + door swing + slide-through anims
DOOR_EMERGE_SECONDS = 1.8       # inside-door swing + walk-out anim
NPC_PAGE_SECONDS = 3.25         # readable pause between visible NPC pages
NPC_FINISH_SECONDS = 2.0        # final beat before releasing the officer
NPC_BUSY_RETRY_SECONDS = 2.5
NPC_BUSY_RETRIES = 3
# Avoid bouncing straight back through the HQ door when a tier temporarily has
# no second task to offer.  A successful choice uses a much shorter pause so a
# Toon with two task slots can return for its complementary For Fun task.
QUEST_OFFER_RETRY_SECONDS = 90.0
QUEST_OFFER_ACCEPT_PAUSE = 8.0
QUEST_OFFER_REROLLS = 8
VISIT_WALK_STAGES = ('walkToNpc', 'walkToDoor')
# Door legs need no precision: the client door-queue animation walks the
# avatar the last stretch, so "near the walkway" already reads as arriving.
VISIT_ARRIVE_DISTANCE = 4.0
VISIT_SALVAGE_DISTANCE = 16.0

# How far a bot will run along a street to reach its next Cog.  Straight after
# a win it wants one close by (a player picks the Cog in sight, not one three
# blocks away); with nothing else to do it will cover most of a street.
MAX_CHASE_DISTANCE = 320.0
MAX_ROAM_CHASE_DISTANCE = 900.0
# How often a running bot checks whether its Cog has walked into a new zone.
HUNT_RETARGET_PERIOD = 2.0

# A player starts a street battle by physically bumping the Cog.  The bot's
# pusher is 1.4 and the Cog's collision proxy is 1.8 (BotSuitObstacles), so the
# walker cannot close past 3.2 units however hard it tries -- engage just
# outside that and the fight begins where the two are actually touching.
# This used to be 30.0, which fired most of a block away: the bot stopped dead
# in the middle of its run and the battle assembled around it, which is what
# looked like the Toon teleporting in to meet the Cog.
HUNT_ENGAGE_DISTANCE = 4.5
# Inside this range the sidewalk route is abandoned and the bot walks at the
# Cog itself.  The graph route ends on the zone's fixed battle cell, which is
# not where the Cog is -- it patrols -- so the last stretch has to be a direct
# chase or the bot arrives at an empty patch of road.
HUNT_FINAL_APPROACH_DISTANCE = 45.0
# If the ordinary route budget expires with only a few steps left, allow one
# short extension for the direct close instead of opening a battle remotely.
# The extension is deliberately one-shot (see ``huntCloseExtended``): a Cog or
# wall that the Toon genuinely cannot reach must not hold the brain forever.
HUNT_CLOSE_EXTENSION_DISTANCE = 14.0
HUNT_CLOSE_EXTENSION_SECONDS = 4.0

# Fishing uses the live fishing-spot movies/rewards, with human-scale pauses
# between casting, catching, admiring the catch, and selling a full bucket.
FISHING_DURATION_LIMIT = 150.0
FISHING_ENTER_SECONDS = 2.0
FISHING_BITE_SECONDS = (2.5, 5.5)
FISHING_REEL_SECONDS = 6.0
FISHING_BETWEEN_CASTS = (1.25, 3.0)
FISHING_EXIT_SECONDS = 2.0
FISHING_CASTS_PER_VISIT = (2, 5)
# A Toon fishing for a toontask stays at the dock rather than wandering off
# after a couple of casts: "recover 4 items from the fish" pays out on as
# little as a 20% chance per cast, so a leisure-length visit barely moves it.
# The trip still ends early on a full bucket, an empty wallet, or the moment
# the task's own counter fills.
FISHING_TASK_CASTS_PER_VISIT = (7, 13)
FISHING_TASK_DURATION_LIMIT = 300.0
# How hard an unfinished fishing task pulls, before and after its counter
# fills up.  Deliberately just above the "go collect another toontask" pull, so
# a Toon works on the task it has rather than fetching more.
FISH_TASK_NEED = 1.15
FISH_TASK_NEED_RAMP = 0.30
FISHERMAN_INTRO_SECONDS = 3.5
FISHERMAN_FINISH_SECONDS = 4.5
FISHERMAN_BUSY_RETRIES = 4

# Trolley.  A car that nobody else boards still leaves on its own countdown,
# so the wait is bounded by the game already; this is only the wall clock for
# a Toon sitting in a car whose trolley object went away underneath it.
TROLLEY_WAIT_LIMIT = 150.0
# Ride, minigame, results screen.  Everything inside is driven by
# BotMinigames; this is the watchdog for the case where a game is torn down
# without its results screen and nothing sends the Toon home.
TROLLEY_RIDE_LIMIT = 900.0
# How strongly an ordinary Toon wants to ride.  Slightly above idle roaming:
# the trolley should be a normal way to spend an afternoon, and a real
# alternative to standing in the fishing queue, without emptying the
# playground into it.
TROLLEY_NEED = 0.30
# ...and how much a "ride the trolley" toontask wants it instead.
TROLLEY_TASK_NEED = 1.30

# A help request is scoped to one nearby player and one Cog.  Open typed chat
# and SpeedChat responses are routed back by BotManagerAI; an unanswered prompt
# expires locally so a silent player can never strand the bot.
HELP_REPLY_SECONDS = 10.0

# Leading a Toon who agreed to help.  A bot that asks for backup and then
# fights without them is no better than one that teleports: the point of the
# request is that the two Toons arrive at the Cog together.  So the bot asks
# while it still has ground to cover, then runs its ordinary hunt route at a
# pace the player can actually follow.
HELP_LEAD_MIN_DISTANCE = 35.0      # below this the Cog is already right there
HELP_LEAD_WAIT_DISTANCE = 32.0     # stop and wait once the player is this far back
HELP_LEAD_RESUME_DISTANCE = 16.0   # set off again once they have closed it up
HELP_LEAD_LIMIT = 120.0            # stop leading and take the fight regardless
HELP_LEAD_NUDGE_SECONDS = (6.0, 11.0)
# How often a bot running toward a Cog looks around for someone to invite.
# This scans the district's object table, so it is deliberately not per-frame.
HELP_SCAN_PERIOD = 1.5
# Budget for a bot running up the street to another bot's battle.  Expiring
# just returns it to ordinary hunting -- the battle carries on without it, as
# it would if a player had said they were coming and then wandered off.
HELP_RUN_LIMIT = 90.0
BOT_HELP_REPLY_SECONDS = (1.0, 2.5)
# Answering a player's whispered call for help.  The bot uses the ordinary
# friends-list teleport handshake (see BotTeleport), so the only local budget
# needed is a hard cap per trip plus the walk to the player after arriving.
HELP_TRAVEL_LIMIT = 180.0
HELP_APPROACH_SECONDS = 45.0
# Once inside this radius the bot stops walking and looks for the battle to
# join; battle cells are wide, so it need not stand on top of the player.
HELP_ARRIVE_DISTANCE = 14.0

# Persistent player companion sessions.  A summoned bot stays with the same
# player across ordinary zone changes and battles until dismissed or timed
# out.  Unsupported private interiors are handled by waiting outside instead
# of silently ending the session.
COMPANION_FOLLOW_DISTANCE = 8.0
COMPANION_CATCHUP_DISTANCE = 70.0
COMPANION_ZONE_GRACE = 3.0
COMPANION_RECALL_COOLDOWN = 5.0
COMPANION_MISSING_LIMIT = 45.0
COMPANION_REPATH_SECONDS = 1.25
# Budget for one on-foot tunnel crossing (running the length of a block and
# stepping through).  Generous, because the point is to actually make the trip
# on foot; expiring only drops the bot back into ordinary following.
COMPANION_CROSS_SECONDS = 75.0
# A companion left this far behind gives up chasing and asks the player to
# wait, rather than silently teleporting into their lap.
COMPANION_LOST_SECONDS = 30.0

# Playground healing.  A bot below HEAL_LAFF_RATIO of its max laff excuses
# itself, teleports to the nearest playground the way the sticker book's
# playground button does, and collects treasures until it is back above
# HEAL_READY_RATIO (or the playground runs dry).
HEAL_LAFF_RATIO = 0.5
HEAL_READY_RATIO = 0.85
HEAL_DURATION_LIMIT = 120.0
HEAL_GRAB_DISTANCE = 3.5
HEAL_SEEK_SECONDS = 25.0
HEAL_SETTLE_SECONDS = 1.2
HEAL_RETRY_COOLDOWN = 90.0
HEAL_EMPTY_PLAYGROUND_SECONDS = 8.0

# Cog buildings.  A bot only takes one on with most of its laff and a decent
# gag supply, because a building is a long committed run it cannot walk away
# from between floors.
BUILDING_LAFF_RATIO = 0.7
BUILDING_APPROACH_SECONDS = 60.0    # walking to the front door
BUILDING_ENTRANCE_DISTANCE = 1.8    # final collision-walk onto the apron
# Sidewalk graphs deliberately stop short of many facade aprons.  The final
# collision walk can safely close that last gap; live routes commonly ended
# 8-18 units out, so the old 8-unit cutoff abandoned valid buildings before
# the walker was ever allowed to try the door.
BUILDING_APPROACH_REPLAN_DISTANCE = 24.0
BUILDING_APPROACH_REPLAN_LIMIT = 2
BUILDING_BOARD_SECONDS = 120.0      # seated, waiting for the elevator to go
BUILDING_FLOOR_SECONDS = 600.0      # per-floor safety net while inside
BUILDING_RECRUIT_MIN_SECONDS = 6.0
BUILDING_RECRUIT_SECONDS = (14.0, 28.0)
BUILDING_RECRUIT_CHAT_SECONDS = (6.5, 9.0)
# A Cog building is never taken on solo.  A leisure recruiter waits out front
# until at least this many Toons (itself plus any mix of other bots and real
# players) have gathered on the elevator, then the leader calls it and boards.
# Falling short of it, the bot keeps advertising and finally wanders off rather
# than walking in alone to die.  Overridable via ``bot-building-min-group``.
BUILDING_MIN_GROUP_TOTAL = 3
# Total time a leisure recruiter keeps trying to raise a team before giving up
# and leaving (it re-arms its shorter advertising window until then).
BUILDING_RECRUIT_GIVEUP_SECONDS = 120.0
# A task building is advertised publicly.  The Group Finder itself owns the
# exact ten-minute human-only fourth-seat window; this larger watchdog only
# prevents a listing with too few eligible bots from holding a brain forever.
BUILDING_TASK_GROUP_LIMIT = 900.0
BUILDING_TASK_AI_GATHER_SECONDS = 4.0
# When a real player is on the team the leader waits a little longer than the
# all-AI case so the player has a beat to teleport in and see the crew gather --
# but it MUST board within the exterior elevator's own countdown, not outlast
# it.  That car starts a fixed ~15s timer the instant the FIRST Toon boards
# (ElevatorConstants ElevatorData[ELEVATOR_NORMAL]['countdown']) and never
# extends it.  If the bots loiter out front past that while an eager player
# boards the empty elevator, the countdown fires and the car leaves before the
# leader ever gets on -- the leader then can't board and the AI helpers, which
# only board once the leader does, are stranded lined up on the sidewalk (the
# "bots do nothing when a player joins" bug).  Boarding first, well inside the
# countdown, makes the bots hold the car and reserve the player's seat, so the
# elevator's 15s timer becomes the player's boarding window instead of a race.
# Keep this comfortably BELOW the elevator countdown.
BUILDING_TASK_PLAYER_GATHER_SECONDS = 10.0
# After a Cog building is defeated, its Toon interior is recreated only after
# the victory facade movie.  The task owner waits outside for those real
# doors/NPCs rather than pretending the conversation happened in the elevator.
STREET_TASK_RESTORE_SECONDS = 75.0
STREET_TASK_RETRY_SECONDS = 0.5
# Leaving a defeated Cog building.  Victors run out onto the door apron and
# watch the facade shrink back into a Toon building
# (SuitBuildingGlobals.VICTORY_SEQUENCE_TIME, ~11s) before anyone can move, so
# the party breaks up with a goodbye rather than blinking away mid-movie.
BUILDING_EXIT_WATCH_LIMIT = 20.0
BUILDING_EXIT_CHEER_DELAY = (1.0, 2.6)
BUILDING_EXIT_BYE_DELAY = (1.6, 3.2)
BUILDING_EXIT_PART_DELAY = (0.8, 2.0)
# "Good teamwork!" / "That was fun!" / "Thanks!", then a real farewell phrase.
BUILDING_EXIT_CHEER_IDS = (500, 505, 506, 509)
BUILDING_EXIT_BYE_IDS = (200, 201, 202, 203, 204)
DEFEAT_MOVIE_SECONDS = 7.0
# When the battle id drops to zero, hold this long before concluding the fight
# is really over -- long enough to ride out a transient clear during a join /
# adjust so the bot is never teleported out of a fight it is still in.
BATTLE_END_GRACE_SECONDS = 2.5
# After winning, stand with the party for the victory dance and XP tally rather
# than walking off to the next Cog the instant the server frees the toon.
BATTLE_CELEBRATE_SECONDS = 4.5
SOCIAL_GATHER_SECONDS = 24.0
SOCIAL_SIT_SECONDS = 1.25
OPEN_CHAT_REPLY_DELAY = (0.55, 1.35)
PLAYER_GREETING_RADIUS = 30.0
PLAYER_GREETING_COOLDOWN = (75.0, 150.0)
PLAYER_REPEAT_GREETING_SECONDS = 420.0
IDLE_SIT_START_SECONDS = 1.25
IDLE_SIT_SECONDS = (4.0, 10.0)
BATTLE_REACTION_COOLDOWN = 12.0
PATROL_REST_SECONDS = (8.0, 18.0)

# Real players run for nearly every meaningful trip and use sprint in
# short bursts. AI Toons share the same duration/refill values as the
# local stamina bar instead of moving at one endless artificial speed.
SPRINT_MIN_DISTANCE = 24.0
SPRINT_MIN_START_STAMINA = 1.25
SPRINT_BURST_SECONDS = (2.75, 6.25)
SPRINT_RESTART_RATIO = 0.35
# The street route is derived from the Cog suit graph. A small stable
# lateral lane keeps Toons beside that graph rather than directly on top
# of every Cog, while dynamic avoidance handles moving Cogs nearby.
STREET_LANE_OFFSET = 3.0
STREET_COG_AVOID_RADIUS = 14.0
STREET_COG_HARD_RADIUS = 5.5
# An active battle is a much bigger thing to walk into than a single Cog: the
# whole ring of Toons and Cogs is off limits, and a Toon that strolls through
# the middle of somebody else's fight destroys the illusion instantly.
STREET_BATTLE_AVOID_RADIUS = 22.0
STREET_BATTLE_HARD_RADIUS = 13.0
# Steering used to be able to overpower arrival.  Avoidance pushes as much as
# 9 units sideways while a street leg completes at 1.5, so a Cog parked near a
# bot's destination held it in a permanent orbit -- it never closed the last
# few units, burned both recoveries, and abandoned the leg.  Two rules stop
# that: avoidance is capped by how much room is left before the target, and it
# gives up entirely if it has been shoving for this long without arriving.
STREET_AVOID_PATIENCE = 4.0
STREET_AVOID_RELEASE = 3.0
# Steering is only a preference; being unable to walk through a Cog is not.
# Cogs are now solid in the branch collision scene (BotSuitObstacles), so the
# walker's own wall pusher keeps a Toon out of them exactly as it keeps one out
# of a fence -- which is what the client's Cog collision tube does for a player.
# How close to a tunnel mouth a bot has to be for stepping into it to look
# like walking in rather than sliding sideways into it.  The tunnel POI stands
# 9 feet out, and a leg finishes within its arrival band, so this only has to
# be loose enough to cover that plus a little crowding at a busy tunnel.
TUNNEL_MOUTH_DISTANCE = 22.0
# Street route legs are waypoints to run through, not places to stop.  A wider
# arrival band than a local walk lets the walker corner into the next leg
# instead of braking onto each one, which is what produced a continuous run.
STREET_LEG_ARRIVE_DISTANCE = 1.5
# How close a Toon can physically get to the centre of a walking Cog: the
# walker's own sphere plus the Cog's solid collision tube (BotSuitObstacles).
# Nothing can close the last 3.2 units, which matters because street routes are
# derived from the Cog suit graph -- every route leg is a point Cogs stand on.
# A leg whose waypoint has a Cog parked on it is unreachable at the ordinary
# 1.5 arrival band, so the bot pushed into the Cog, burned both recovery
# attempts, abandoned the leg, and started over on the same leg forever.  That
# stall, repeating every ~15 seconds, is what players saw as a Toon circling a
# Cog it never fought.
SUIT_STANDOFF_DISTANCE = BotWalker.AvatarRadius + SUIT_COLLIDER_RADIUS
STREET_LEG_BLOCKED_ARRIVE_DISTANCE = SUIT_STANDOFF_DISTANCE + 1.0
# Giving up on one blocked leg and cornering into the next is what a player
# does when somebody is standing in the way.  Giving up on most of the route is
# not, so past this many the route is dropped and the bot closes on the Cog
# directly instead.
HUNT_MAX_LEG_SKIPS = 3
# A street route leg is a waypoint to run *through*, not a spot to stand on.
# The route is derived from the Cog suit graph, so its points are exactly where
# Cogs walk and gather, and a Cog is solid: one parked near a leg stops the
# walker ~3.2 units short of it (SUIT_STANDOFF_DISTANCE).  Demanding the tight
# STREET_LEG_ARRIVE_DISTANCE there made the bot grind the full reverse/detour
# recovery a real destination gets (~15-18s) before finally giving up on the
# leg -- and down a street lined with Cogs that grind repeated on nearly every
# leg, which is exactly what players saw as a Toon milling in circles that never
# reached the Cog it came to fight.  So a route leg now counts as reached the
# moment the bot is within this generous band (comfortably past the 3.2u a Cog
# stops it at)...
HUNT_LEG_PASS_DISTANCE = 5.0
# ...and a leg the bot genuinely cannot close on is skipped to the next one
# after this short stall instead of the long destination-grade recovery.
# Cornering past somebody standing in the way is what a player does; stopping
# dead and shuffling in place for fifteen seconds is not.
HUNT_LEG_STUCK_SECONDS = 2.5
# How often a bot running a street looks around for an existing battle -- a real
# player's or another bot's -- that it could pitch in on.  Deliberately not
# per-frame: it walks the branch's battle list.
BATTLE_JOIN_SCAN_PERIOD = 2.0
GROUP_FINDER_ACTIVITY_WAIT_SECONDS = 1200.0
# Sellbot Factory exterior assembly and elevator handoff.  The assembly limit
# is a floor: the listing's own player-reserved window (Group Finder's
# BOT_FACTORY_PLAYER_WAIT) always gets to run out first, or the leader would
# abandon a group nobody was given time to join.
FACTORY_GROUP_LIMIT = 300.0
FACTORY_GROUP_LIMIT_SLACK = 120.0
FACTORY_AI_GATHER_SECONDS = 4.0
FACTORY_PLAYER_GATHER_SECONDS = 10.0
FACTORY_BOARD_LIMIT = 180.0
FACTORY_ACTIVITY_WAIT_SECONDS = 7200.0

class BotBrain:
    def __init__(self, manager, toon, zoneConfig, taskPoiName=None):
        self.manager = manager
        self.log = manager.log
        self.toon = toon
        self.zoneConfig = zoneConfig
        self.nodes = [tuple(p) for p in zoneConfig.get('nodes', [])]
        self.neighbors = zoneConfig.get('neighbors', {})
        self.wanderRadius = zoneConfig.get('wanderRadius', 8.0)
        self.microChance = zoneConfig.get('microWanderChance', 0.4)
        zoneIdle = zoneConfig.get('idleSeconds', [2.0, 10.0])
        managerIdle = getattr(manager, 'idleSeconds', zoneIdle)
        self.idleRange = [max(0.25, managerIdle[0]),
                          max(0.25, managerIdle[1])]
        # Synthetic named-NPC destinations are added to this per-brain copy.
        # Never mutate the shared JSON-backed zone configuration.
        self.pois = dict(zoneConfig.get('pois', {}))
        zoneTrips = zoneConfig.get('tripSeconds', [180.0, 480.0])
        managerTrips = getattr(manager, 'activitySeconds', zoneTrips)
        self.tripSeconds = [max(5.0, managerTrips[0]),
                            max(5.0, managerTrips[1])]
        self.taskPoiName = taskPoiName if taskPoiName in self.pois else None
        self.dynamicTaskPoiName = None
        # Wandering follows the neighbor lists as authored (possibly one-way),
        # but a collision-tested route works in both directions, so trips
        # route over the undirected union of the edges.
        self.undirected = {}
        for key, links in self.neighbors.items():
            try:
                i = int(key)
            except (TypeError, ValueError):
                continue
            if not 0 <= i < len(self.nodes):
                continue
            for j in links:
                if isinstance(j, int) and 0 <= j < len(self.nodes) and j != i:
                    self.undirected.setdefault(i, set()).add(j)
                    self.undirected.setdefault(j, set()).add(i)
        self.taskName = 'botBrain-%s' % toon.doId
        self.state = 'off'
        self.currentNode = 0
        self.targetPos = None
        self.targetNode = None
        self.legLength = 0.0
        self.legDeadline = 0.0
        self.legArriveDistance = ARRIVE_DISTANCE
        self.legBrakeForArrival = True
        self.idleUntil = 0.0
        self.idleTurnAt = 0.0
        self.idleTurnUntil = 0.0
        self.idleTurnLeft = False
        self.idleEmoteAt = 0.0
        self.idleEmoteSent = False
        self.idleEmoteIndex = None
        self.idleEmoteUntil = 0.0
        self.idleSitAt = 0.0
        self.idleSitStage = None
        self.idleSitStageUntil = 0.0
        # Away from the keyboard: a plain timestamp, plus a flag for the rarer
        # case of a player who never came back to the machine at all.
        self.afkUntil = 0.0
        self.afkAbandoned = False
        # Running-jump and mid-route-pause pacing.  Both are throttled by a
        # next-opportunity stamp so they read as habits rather than as noise.
        self.nextJumpAt = 0.0
        self.routePauseUntil = 0.0
        self.nextRoutePauseAt = 0.0
        # When this Toon started continuously steering around something, so a
        # Cog or battle sitting on its destination cannot orbit it forever.
        self.avoidSince = 0.0
        self.walker = None
        # Collision scene the live walker was built for, so a bot crossing
        # between visgroup zones of one street can keep the walker it has,
        # plus the zone it was last validated against for a per-frame fast path.
        self.walkerCollisionZone = None
        self.walkerZoneId = None
        self.progressPos = None
        self.progressCheckAt = 0.0
        self.legBestDistance = float('inf')
        self.legLastProgressAt = 0.0
        self.legRecoveryCount = 0
        self.recoveryStage = None
        self.recoveryUntil = 0.0
        self.recoveryTurnLeft = False
        self.recoveryOwner = None
        self.localNavKey = None
        self.localNavTarget = None
        self.localNavBestDistance = float('inf')
        self.localNavLastProgressAt = 0.0
        self.localNavRecoveryCount = 0
        self.worldRetryAt = 0.0
        self.crowdEscapeCooldown = 0.0
        # A stable avatar-id profile keeps one Toon recognizable across
        # district restarts.  It only biases existing decisions and movement;
        # all authoritative gameplay still uses the normal systems below.
        self.personality = BotPersonality.profileFor(toon.doId)
        self.taskPace = self.personality.get('taskPace', 1.0)
        self.idleRange = [value / self.taskPace
                          for value in self.idleRange]
        self.tripSeconds = [value / self.taskPace
                            for value in self.tripSeconds]
        # What this Toon likes doing, how its recent battles have gone, and
        # what it has been doing lately.  Together these turn the old fixed
        # priority ladder into a choice with a motive behind it.
        self.activityPrefs = BotDecisions.preferencesFor(toon.doId)
        self.archetype = BotDecisions.archetypeFor(toon.doId)
        self.mood = BotDecisions.newMood()
        self.recentActivities = []      # [(kind, frame time)], oldest first
        self.currentIntent = None       # errand this Toon has committed to
        self.intentUntil = 0.0
        self.runSpeedScale = self.personality['runSpeedScale']
        self.strollSpeedScale = self.personality['strollSpeedScale']
        self.turnSpeedScale = self.personality['turnSpeedScale']
        self.streetLaneSign = (-1.0 if toon.doId % 2 else 1.0)
        self.sprintStaminaMax = float(OTPGlobals.ToonSprintDuration)
        self.sprintStamina = self.sprintStaminaMax
        self.sprintActive = False
        self.sprintExhausted = False
        self.sprintBurstUntil = 0.0
        self.sprintDecisionAt = 0.0
        self.sprintLastUpdate = globalClock.getFrameTime()
        self.turnDeadZone = random.uniform(4.0, 8.0)
        # Above this heading error the Toon turns on the spot instead of
        # driving through the correction.  It used to run as high as 108
        # degrees, so a bot facing almost sideways still held forward at full
        # speed and swept a wide arc past its target -- the "running in
        # circles" shape.  A player pivots first and then runs; at the real
        # 100 deg/s turn rate a 40 degree pivot costs under half a second.
        self.turnInPlaceAngle = random.uniform(32.0, 46.0)
        self.legSpeedScale = self.runSpeedScale
        self.legStartedAt = 0.0
        self.legAccelSeconds = 0.35
        self.tripLegs = []
        self.tripPoiName = None
        # Re-route bookkeeping for the current trip (see __canRerouteTrip).
        self.tripRerouteCount = 0
        self.tripRerouteStalls = 0
        self.tripBestPoiDistance = float('inf')
        # Wall clock for the whole trip; 0.0 means no trip is in progress.
        self.tripDeadline = 0.0
        self.poiFailureUntil = {}
        self.poiFailureCount = {}
        self.onFinalTripLeg = False
        self.nextTripAt = 0.0
        self.questOfferRetryAt = 0.0
        self.questOfferKey = None
        self.questOfferExcludeIds = []
        self.started = False

        # Live playground fishing state ('fishing' brain state).
        self.tripFishingSpot = None
        self.fishingSpot = None
        self.fishingStage = None
        self.fishingUntil = 0.0
        self.fishingDeadline = 0.0
        self.fishingCastsLeft = 0
        self.fishingFisherman = None
        self.fishingFishermanSpot = None
        self.fishingFishermanFaceH = 0.0
        self.fishingBusyRetries = 0
        # Set by __collectNeeds: this Toon is fishing to finish a toontask
        # rather than for fun, which changes both how it is chosen and how
        # long the trip lasts.
        self.fishingIsChore = False
        self.fishingForTask = False

        # Trolley / minigame state ('trolley' brain state).  The ride itself
        # is driven by toontown.bots.BotMinigames once the car leaves; this
        # brain only queues for a seat and puts the Toon back in its
        # playground afterwards.
        self.trolleyStage = None
        self.trolleyId = 0
        self.trolleyUntil = 0.0
        self.trolleyReturnZone = 0
        self.trolleyReturnPos = None
        # Set by __collectNeeds: this Toon is riding for its toontask rather
        # than for fun, which stops taste and boredom vetoing the ride.
        self.trolleyIsChore = False

        # Building-visit state ('visit' brain state).
        self.visitKind = None
        self.visitInteriorZone = None
        self.visitStage = None
        self.visitUntil = 0.0
        self.visitDeadline = 0.0
        self.visitExtDoor = None
        self.visitIntDoor = None
        self.visitExtDoorCfg = None
        self.visitIntDoorCfg = None
        self.visitInteriorCfg = None
        self.visitNpc = None
        self.visitNpcSpot = None
        self.visitNpcFaceH = 0.0
        # Remaining counters to try if the chosen one turns out to be walled off.
        self.visitNpcQueue = []
        self.visitDoorReturnSpot = None
        self.visitReturnZone = None
        self.visitBusyRetries = 0
        self.visitQuestExcludeIds = []
        self.visitQuestRerolls = 0

        # Street cog hunt / battle state ('hunt' and 'battle' brain states).
        self.homeZone = None          # playground zone to return to
        # Set when QuestManager advances this bot into the next playground.
        # Migration waits until the current interaction is safely finished,
        # then uses the normal visible playground teleport animation.
        self.pendingProgressHomeZone = 0
        self.progressTeleportStage = None
        self.progressTeleportUntil = 0.0
        self.huntPending = None       # (branch, spec) queued while walking out
        self.huntRerouted = False     # a hunt leg was re-planned once already
        self.huntBranch = None
        self.huntSpec = None
        # A Cog-building task is a street objective, but not a Cog hunt.  Keep
        # it separate so BuildingQuest (which inherits CogQuest) cannot be
        # mistaken for an ordinary defeat-Cog task.
        self.huntBuildingSpec = None
        self.huntSuit = None
        self.huntTarget = None        # street battle-cell position to approach
        self.huntRoute = None         # [(zoneId, pos)] walk to huntTarget
        self.huntLeg = 0              # index of the leg being walked
        self.huntLegSkips = 0         # legs given up on during this route
        self.huntZone = None          # street zone the target Cog was last in
        self.huntRetargetAt = 0.0
        self.huntUntil = 0.0
        self.huntCloseExtended = False
        # Named street-NPC task continuation.  This survives a Cog-building
        # battle so the task owner can enter the restored shop and use the
        # stock QuestManager interaction afterward.
        self.pendingNpcVisitPoi = None
        self.streetTaskWaitUntil = 0.0
        self.streetTaskRetryAt = 0.0
        self.streetTaskWaitingForRestore = False
        self.battleGraceUntil = 0.0
        self.sawBattle = False
        self.lastBattleId = 0
        # A brief hold when the battle id first reads zero, so a transient clear
        # during an adjust never teleports the bot out mid-fight, and a short
        # linger afterwards so a winning bot finishes the victory dance / XP
        # tally standing with the party instead of blinking away instantly.
        self.battleEndPendingSince = 0.0
        self.battleCelebrateUntil = 0.0
        self.battleReactionUntil = 0.0
        self.assistingBattle = False
        # Street duty: the manager posts bots out of an over-full playground
        # for a tour of several minutes.  While the tour is live the bot chains
        # Cog fights on the streets instead of going home after each one.
        self.streetTourUntil = 0.0
        self.streetBattlesThisTour = 0
        self.streetBattleBreakAt = self.personality['battleBreakEvery']
        self.patrolUntil = 0.0        # waiting on this street for a Cog to walk up
        self.patrolArrived = False
        self.patrolEmoteAt = 0.0
        self.patrolEmoteSent = False
        # Walking back through the street tunnel ('streetReturn' state).
        self.returnBranch = None
        self.returnRoute = None
        self.returnLeg = 0
        self.returnStage = None
        self.returnUntil = 0.0
        self.returnRestoreLaff = False
        self.sadReturnUntil = 0.0
        # Crossing a tunnel the way a player does ('tunnelOut' state).  The
        # walk-in movie plays on every watching client for a couple of seconds
        # before the Toon may change zone, and the emergence movie owns the
        # Toon's transform for a couple more once it arrives; movieHoldUntil is
        # how long the brain keeps its hands off.
        self.tunnelPlan = None
        self.tunnelUntil = 0.0
        self.tunnelEntryX = 0.0
        self.movieHoldUntil = 0.0

        # Player / bot help conversation state ('askHelp' and 'helpReserved').
        self.helpAttempted = False
        # Whether this bot wants backup for its current Cog is rolled once;
        # who it asks is then looked for repeatedly as it runs up the street.
        self.helpRolled = False
        self.helpWanted = False
        self.helpScanAt = 0.0
        self.helpStage = None
        self.helpUntil = 0.0
        self.helpPlayerId = None
        self.helpSuit = None
        self.helpRequester = None
        self.helpReturnH = None
        # Walking a player who said yes over to the Cog ('lead' help stage).
        self.helpLeadUntil = 0.0
        self.helpLeadNudgeAt = 0.0
        self.helpLeadWaiting = False
        # Running to another bot's battle after agreeing to help ('helpRun').
        self.helpRunRoute = None
        self.helpRunLeg = 0
        self.helpRunBattleId = 0
        self.helpRunDeadline = 0.0
        # Throttle for spontaneously spotting a nearby street battle -- a real
        # player's or another bot's -- to run over and pitch in on.
        self.battleJoinScanAt = 0.0

        # Conversation.  The persona is derived from the avatar id, so a bot
        # keeps one voice for its whole life with nothing stored in the roster.
        self.persona = BotChat.personaFor(toon.doId)
        self.smallTalkUntil = 0.0
        self.openChatReplyUntil = 0.0
        self.nextPlayerGreetingAt = 0.0
        self.playerGreetingUntil = {}
        self.socialGroupId = 0
        self.socialGroupLeaderId = 0
        self.socialGroupTarget = None
        self.socialGroupStage = None
        self.socialGroupStageUntil = 0.0
        self.socialGroupUntil = 0.0
        self.socialGroupSit = True

        # Answering a player's call for help ('helpTravel' state).
        self.travelStage = None
        self.travelUntil = 0.0
        self.travelDeadline = 0.0
        self.travelPlayerId = 0
        self.travelZone = 0
        self.travelHood = 0
        self.travelTarget = None

        # Persistent player companion session ('companion' state).  The
        # manager reserves one bot per player and one player per bot.
        self.companionPlayerId = 0
        self.companionStage = None
        self.companionUntil = 0.0
        self.companionStageUntil = 0.0
        self.companionMissingSince = 0.0
        self.companionRecallAt = 0.0
        self.companionPaused = False
        self.companionBattle = False
        self.companionBuilding = False
        self.companionWaitingZone = 0
        self.companionRoute = None
        self.companionRouteLeg = 0
        self.companionRouteTarget = None
        self.companionRepathAt = 0.0
        # Crossing to the player on foot when they are not on this block:
        # run to the tunnel, step through it, keep running.  This is the
        # ordinary route a player takes, and it replaces the catch-up teleport.
        self.companionCrossStage = None    # 'toExit' | 'toTunnel'
        self.companionCrossBranch = None   # street branch being entered
        self.companionCrossRoute = None
        self.companionCrossLeg = 0
        self.companionCrossDeadline = 0.0
        self.companionFarSince = 0.0
        self.companionStuckSince = 0.0

        # In-game Group Finder membership. Instanced activities gather at a
        # fixed listing anchor (normally the elevator/building entrance), so
        # helpers do not orbit the leader's every step.
        self.groupFinderLeaderId = 0
        self.groupFinderStage = None
        self.groupFinderUntil = 0.0
        self.groupFinderMissingSince = 0.0
        self.groupFinderOriginZone = 0
        self.groupFinderBattle = False
        self.groupFinderActivity = ''
        self.groupFinderObjective = ''
        self.groupFinderGatherZone = 0
        self.groupFinderGatherPos = None
        self.groupFinderGatherHeading = 0.0
        self.groupFinderDetached = False
        self.groupFinderActivityUntil = 0.0
        self.activityBattle = False

        # Cog HQ facility/boss task run.  The generated activity owns its
        # battles and puzzles; this state owns public grouping, exterior
        # teleport, elevator boarding, and the final trip home.
        self.factoryStage = None
        self.factoryUntil = 0.0
        self.factoryDeadline = 0.0
        self.factoryElevator = None
        self.factoryGroupId = 0
        self.factoryRoute = ''
        self.factoryRunId = 0
        self.factoryNewbieLaff = 0
        self.factoryActivity = ''
        self.factoryFacilityId = 0
        # The spec this run was planned from, kept so a finished run can be
        # credited back to the Sellbot HQ arc that asked for it.
        self.factorySpec = None

        # Cog buildings ('building' state).
        self.buildingStage = None
        self.buildingUntil = 0.0
        self.buildingDeadline = 0.0
        self.buildingElevator = None
        self.buildingDoId = 0
        self.buildingInteriorId = 0
        self.buildingTarget = None
        self.buildingDoorZone = 0
        self.buildingGatherHeading = 0.0
        self.buildingApproachReplans = 0
        self.buildingSkipRecruit = False
        self.buildingRecruitStarted = 0.0
        self.buildingRecruitChatAt = 0.0
        self.buildingTaskRun = False
        # ``(home playground, Cog type)`` while the building-listing coverage
        # director owns this trip. It spans the walk to the street, public
        # gathering window, and building itself so a later director pass does
        # not send a second resident after the same coverage slot.
        self.buildingCoverage = None
        self.buildingGroupId = 0
        self.buildingGroupHasHuman = False
        # Exterior elevators clear their seats just before the newly-created
        # interior calls enteredBuilding. Keep the AI reserved through that
        # normal handoff rather than treating the missing seat as a failed run.
        self.buildingTransitUntil = 0.0
        # Walking back out of a building we just won ('exit' building stage).
        self.buildingTeammates = ()
        self.buildingExitStage = None
        self.buildingExitUntil = 0.0
        self.buildingExitDeadline = 0.0
        self.buildingExitBuildingId = 0
        self.buildingExitFacePos = None
        self.buildingExitPartners = ()
        self.buildingExitCompanionId = 0
        self.buildingExitWasCompanion = False

        # Playground healing ('heal' state).
        self.healStage = None
        self.healUntil = 0.0
        self.healDeadline = 0.0
        self.healZone = 0
        self.healTreasureId = 0
        self.healTarget = None
        self.healSeekUntil = 0.0
        self.healTried = set()
        self.healCooldownUntil = 0.0
        self.healAtEstate = False
        self.healReturnZone = 0
        self.healEntryPos = None
        self.healEntryH = 0.0
        self.healNoTreasureSince = 0.0
        self.healFinishedHealthy = False
        self.healFinishedContinuation = None
        # Continuation invoked by __endHeal / __endVisit, so a detour taken on
        # the way to a player resumes the trip instead of idling in the
        # playground.
        self.afterHeal = None
        self.afterVisit = None

    # ------------------------------------------------------------------ #

    def start(self):
        if self.started or not self.nodes:
            if not self.nodes:
                self.log.warning('BRAIN', '%s(%s): no waypoints for zone; bot will stand still'
                                 % (self.toon.getName(), self.toon.doId))
            return
        self.started = True
        # The playground the bot lives in and returns to after a street fight.
        self.homeZone = self.toon.zoneId
        self.__refreshTaskPoi()
        spawn = self.manager.chooseSpreadPosition(self.toon, self.nodes)
        self.currentNode = (self.nodes.index(spawn) if spawn in self.nodes
                            else random.randrange(len(self.nodes)))
        spawn = self.nodes[self.currentNode]
        self.toon.setPosHpr(spawn[0], spawn[1], spawn[2], random.uniform(-180, 180), 0, 0)
        self.toon.b_setAnimState('Happy', 1.0)
        self.toon.b_setParent(OTPGlobals.SPRender)

        # Ground the spawn before the first smoothing packet, so clients never
        # briefly render the waypoint's approximate Z through the floor.
        walkerReady = self.__tryCreateWalker(recoverSpawn=True)
        self.toon.startPosHprBroadcast(period=BROADCAST_PERIOD)
        taskMgr.add(self.__think, self.taskName,
                    priority=OTPGlobals.AICollMovePriority)

        if not walkerReady:
            self.state = 'waitingForWorld'
            self.worldRetryAt = (globalClock.getFrameTime() +
                                 WORLD_RETRY_PERIOD)
            self.log.warning('BRAIN', '%s(%s): player-style movement is '
                             'unavailable; bot will retry without moving' %
                             (self.toon.getName(), self.toon.doId))
            return

        # First useful goal happens almost immediately.  The prior 30-90
        # second delay made a newly logged-in cast look parked in the playground.
        self.nextTripAt = globalClock.getFrameTime() + random.uniform(3.0, 10.0)
        self.__enterIdle(firstTime=True)
        self.log.info('BRAIN', '%s(%s) started wandering at node %s %s '
                      '(task poi: %s)' %
                      (self.toon.getName(), self.toon.doId, self.currentNode,
                       tuple(self.toon.getPos()), self.taskPoiName))

    def stop(self):
        if not self.started:
            return
        self.started = False
        taskMgr.remove(self.taskName)
        try:
            self.manager.cancelPlayerHelpRequest(self, cooldown=False)
            self.manager.releaseBotHelper(self)
            self.manager.releaseHealTreasure(self.toon.doId)
            self.manager.releaseBuildingElevator(self)
            self.manager.releaseCompanion(self)
            self.manager.endSocialGroupForBrain(self)
            self.manager.cancelBotFactoryGroup(self)
        except Exception:
            pass
        try:
            self.toon.stopToonUp()
        except Exception:
            pass
        self.__releaseVisitNpc()
        self.__releaseFishingActivity()
        try:
            self.toon.stopPosHprBroadcast()
        except Exception:
            pass
        if self.walker is not None:
            self.walker.destroy()
            self.walker = None
        # Release the district-wide AFK slot; a bot logged out mid-absence
        # would otherwise hold it until the AI restarted.
        self.__endAfk()
        self.state = 'off'

    def isAfk(self):
        """Whether this Toon is standing away from the keyboard.

        Everything that recruits a bot -- street duty, group finder, player
        summons, building invites, chat replies -- consults this.  An AFK Toon
        that still answered a summon would not be AFK; it would be a bot doing
        an impression of one.
        """
        return globalClock.getFrameTime() < self.afkUntil

    def wantsSessionEnd(self):
        """Whether this bot's player has effectively stopped playing.

        BotManagerAI folds this into its logout ordering, so a Toon that went
        away and never came back is the one that quietly drops off the shard --
        which is how an idle player actually leaves, rather than by playing
        until a timer says their session is up.
        """
        return self.afkAbandoned and self.isAfk()

    def isInterruptible(self):
        """Whether this bot can safely be logged out or redirected right now."""
        if self.state == 'idle':
            now = globalClock.getFrameTime()
            if self.idleEmoteAt <= now < self.idleEmoteUntil:
                return False
            if self.idleSitStage == 'sitStart' and now < self.idleSitStageUntil:
                return False
        return self.state not in ('visit', 'fishing', 'trolley', 'hunt',
                                  'streetTaskWait', 'streetReturn',
                                  'sadReturn', 'socialGroup', 'battle',
                                  'askHelp', 'helpReserved', 'helpRun',
                                  'groupFinder', 'helpTravel', 'companion',
                                  'activityWait', 'heal', 'building', 'factory',
                                  'progressTeleport')

    def refreshTaskPoi(self):
        """Re-read the Shticker Book and re-aim at whatever it now points at.

        Public because BotManagerAI rewinds a playground resident's task book
        from outside the brain; without this the Toon would keep walking to
        the officer it just handed its finished task to.
        """
        self.__refreshTaskPoi()

    def isResident(self):
        """Whether this Toon is a permanent resident of its playground.

        Cached: the flag is fixed for the life of a login, and this is asked
        on the ordinary decision path.
        """
        cached = getattr(self, '_isResidentBot', None)
        if cached is None:
            try:
                cached = bool(self.manager.isResidentBot(self.toon.doId))
            except Exception:
                cached = False
            self._isResidentBot = cached
        return cached

    def isCogHqCrew(self):
        """Whether this Toon lives at a Cog HQ (see toontown.bots.BotCogHQ).

        Cached for the same reason isResident is: fixed for the life of a
        login, asked on the ordinary decision path.
        """
        cached = getattr(self, '_cogHqDept', None)
        if cached is None:
            try:
                cached = str(self.manager.cogHqDeptFor(self.toon.doId) or '')
            except Exception:
                cached = ''
            self._cogHqDept = cached
        return bool(cached)

    def requestProgressHomeZone(self, zoneId):
        """Queue a safe visible move to the bot's next story playground."""
        try:
            zoneId = int(zoneId)
        except (TypeError, ValueError):
            return False
        zoneConfig = self.manager.zoneConfigFor(zoneId)
        if not zoneConfig or not zoneConfig.get('nodes'):
            self.log.warning(
                'TASK', '%s(%s) cannot migrate to playground %s: no '
                'waypoint graph' % (self.toon.getName(), self.toon.doId,
                                    zoneId))
            return False
        if self.homeZone == zoneId and self.toon.zoneId == zoneId:
            self.pendingProgressHomeZone = 0
            return True
        self.pendingProgressHomeZone = zoneId
        return True

    def __beginProgressTeleport(self, now):
        zoneId = self.pendingProgressHomeZone
        if not zoneId:
            return False
        zoneConfig = self.manager.zoneConfigFor(zoneId)
        if not zoneConfig or not zoneConfig.get('nodes'):
            self.pendingProgressHomeZone = 0
            return False
        if self.walker is not None:
            self.walker.destroy()
            self.walker = None
        self.walkerCollisionZone = None
        self.walkerZoneId = None
        self.tripLegs = []
        self.tripPoiName = None
        self.targetPos = None
        self.targetNode = None
        self.__resetLocalNavigation()
        BotTeleport.beginTeleportOut(self.toon)
        self.progressTeleportStage = 'out'
        self.progressTeleportUntil = now + BotTeleport.TELEPORT_OUT_SECONDS
        self.state = 'progressTeleport'
        self.log.info('TASK', '%s(%s) is teleporting from playground %s to '
                      'story playground %s' %
                      (self.toon.getName(), self.toon.doId,
                       self.homeZone or self.toon.zoneId, zoneId))
        return True

    def __thinkProgressTeleport(self, now):
        if now < self.progressTeleportUntil:
            return
        if self.progressTeleportStage == 'out':
            zoneId = self.pendingProgressHomeZone
            zoneConfig = self.manager.zoneConfigFor(zoneId)
            nodes = ([tuple(point) for point in zoneConfig.get('nodes', [])]
                     if zoneConfig else [])
            if not nodes:
                self.pendingProgressHomeZone = 0
                self.progressTeleportStage = None
                self.state = 'waitingForWorld'
                self.worldRetryAt = now + WORLD_RETRY_PERIOD
                return

            self.homeZone = zoneId
            self.__adoptZoneConfig(zoneId)
            spawn = nodes[self.toon.doId % len(nodes)]
            BotTeleport.arriveAt(self.toon, zoneId, spawn)
            hoods = list(self.toon.getHoodsVisited())
            if zoneId not in hoods:
                hoods.append(zoneId)
                self.toon.b_setHoodsVisited(hoods)
            self.toon.setLastHood(zoneId)
            self.toon.sendUpdate('setLastHood', [zoneId])
            self.toon.setDefaultZone(zoneId)
            self.toon.sendUpdate('setDefaultZone', [zoneId])
            self.pendingProgressHomeZone = 0
            self.progressTeleportStage = 'in'
            self.progressTeleportUntil = (
                now + BotTeleport.TELEPORT_IN_SECONDS)
            if not self.__tryCreateWalker(recoverSpawn=True):
                self.progressTeleportStage = None
                self.state = 'waitingForWorld'
                self.worldRetryAt = now + WORLD_RETRY_PERIOD
            return

        self.progressTeleportStage = None
        self.progressTeleportUntil = 0.0
        self.__resumeLocomotion()
        self.__reanchorToNearestNode()
        self.__refreshTaskPoi()
        self.nextTripAt = now + random.uniform(1.0, 4.0) / self.taskPace
        self.__enterIdle(firstTime=True)

    # ------------------------------------------------------------------ #

    def __tryCreateWalker(self, zoneConfig=None, recoverSpawn=False):
        config = zoneConfig if zoneConfig is not None else self.zoneConfig
        world = self.manager.getCollisionWorld(self.toon, config)
        if world is None:
            return False

        def tryCurrentPosition():
            walker = None
            try:
                walker = world.makeWalker(self.toon)
                if not walker.placeOnFloor():
                    raise RuntimeError('spawn point has no supporting floor')
            except Exception as error:
                if walker is not None:
                    walker.destroy()
                return None, error
            return walker, None

        walker, error = tryCurrentPosition()
        if walker is None and recoverSpawn and self.nodes:
            # Generated waypoint sets occasionally contain a point just beyond
            # the loaded collision floor.  Before giving up forever at that one
            # coordinate, try the other legal playground waypoints.  During
            # initial startup this happens before the first smoothing packet,
            # so observers never see a corrective pop.
            original = tuple(self.toon.getPos())
            candidates = list(self.nodes)
            random.shuffle(candidates)
            for node in candidates:
                if math.hypot(node[0] - original[0],
                              node[1] - original[1]) < 0.01:
                    continue
                self.toon.setPos(node[0], node[1], node[2])
                walker, error = tryCurrentPosition()
                if walker is not None:
                    self.currentNode = (self.nodes.index(node)
                                        if node in self.nodes else 0)
                    self.log.info('BRAIN', '%s(%s): recovered an invalid '
                                  'spawn at a supported waypoint' %
                                  (self.toon.getName(), self.toon.doId))
                    break
            if walker is None:
                self.toon.setPos(original[0], original[1], original[2])

        if walker is None:
            self.log.warning('BRAIN', '%s(%s): could not start collision '
                             'walker: %s' %
                             (self.toon.getName(), self.toon.doId, error))
            return False

        self.walker = walker
        self.walkerZoneId = self.toon.zoneId
        self.walkerCollisionZone = collisionZoneFor(self.toon.zoneId, config)
        return True

    def __resumeLocomotion(self):
        """Restore a valid movement state without making a green Toon happy."""
        try:
            desired = 'Sad' if self.toon.getHp() <= 0 else 'Happy'
        except Exception:
            desired = 'Happy'
        if getattr(self.toon, 'animName', None) != desired:
            self.toon.b_setAnimState(desired, 1.0)

    def __sendEmote(self, emoteIndex):
        try:
            timestamp = ClockDelta.globalClockDelta.getFrameNetworkTime()
            self.toon.sendUpdate('setEmoteState',
                                 [emoteIndex, 1.0, timestamp])
        except Exception:
            pass

    def __tryGoAfk(self, now):
        """Maybe stop playing for a few minutes, standing where we are.

        Called from the idle decision point, which is the only moment a Toon
        is between commitments.  Returns True when the bot went AFK, in which
        case ``__enterIdle`` stops setting up its usual glance/emote/chat beats
        -- an AFK Toon does none of them.
        """
        if self.state != 'idle' or self.walker is None:
            return False
        if not getattr(self.manager, 'wantBotAfk', True):
            return False
        # Never wander off mid-obligation.  A Toon someone is relying on --
        # a companion, a help partner, a group member -- staying put without
        # explanation is worse than one that keeps playing.
        if self.companionPlayerId:
            return False
        if self.helpStage is not None or self.helpRequester is not None:
            return False
        if self.groupFinderLeaderId or self.socialGroupId:
            return False
        # A player at low laff goes and heals; they do not stand and bleed.
        if self.needsHealing():
            return False
        if random.random() >= AFK_CHANCE:
            return False
        if not self.manager.claimAfkSlot(self.toon.doId):
            return False

        if random.random() < AFK_LONG_CHANCE:
            duration = random.uniform(*AFK_LONG_SECONDS)
            # Long absences are the ones that sometimes never end.
            self.afkAbandoned = random.random() < AFK_ABANDON_CHANCE
        else:
            duration = random.uniform(*AFK_SECONDS)
            self.afkAbandoned = False
        # Patient players leave the game running for longer.
        duration *= max(0.7, min(1.4, self.personality['patience']))

        self.afkUntil = now + duration
        self.idleUntil = self.afkUntil
        # Silence every idle flourish for the whole pause.  These are the same
        # "already handled" sentinels __enterIdle uses, set so nothing fires.
        self.idleTurnAt = self.idleUntil
        self.idleTurnUntil = self.idleUntil
        self.idleEmoteSent = True
        self.idleEmoteIndex = None
        self.idleEmoteUntil = 0.0
        self.idleEmoteAt = self.idleUntil
        self.idleSitAt = self.idleUntil
        self.idleSitStage = None
        self.idleSitStageUntil = 0.0
        if self.walker is not None:
            self.walker.setInputs()
        self.log.debug('AFK', '%s(%s) is away for %.0fs%s' %
                       (self.toon.getName(), self.toon.doId, duration,
                        ' and will not be back' if self.afkAbandoned else ''))
        return True

    def __endAfk(self):
        """Come back to the keyboard."""
        if not self.afkUntil:
            return
        self.afkUntil = 0.0
        self.afkAbandoned = False
        self.manager.releaseAfkSlot(self.toon.doId)

    def __enterIdle(self, firstTime=False, visiting=False):
        # Settling down is the decision point for ordinary upkeep: a bot that
        # has been worn down by Cogs excuses itself to the playground before
        # picking its next errand, the same way a player would.  The cooldown
        # keeps a bot that could not finish healing (empty playground, treasure
        # respawn timer) from immediately trying again in a tight loop.
        now = globalClock.getFrameTime()
        if (not firstTime and self.needsHealing()
                and now >= self.healCooldownUntil
                and getattr(self.manager, 'wantBotHealing', True)):
            self.beginHeal()
            return
        self.state = 'idle'
        # Releasing sprint while standing mirrors a player letting go of the
        # sprint key and lets stamina recharge throughout the pause.
        self.sprintActive = False
        self.sprintBurstUntil = 0.0
        self.sprintLastUpdate = now
        self.__resumeLocomotion()
        self.recoveryStage = None
        self.recoveryOwner = None
        self.__resetLocalNavigation()
        if self.walker is not None:
            self.walker.setInputs()
        low, high = self.idleRange
        delay = random.uniform(low, high)
        if firstTime:
            delay = random.uniform(0.5, 3.0) / self.taskPace
        elif visiting:
            # Linger at the POI like a player chatting with the NPC.
            delay = random.uniform(6.0, 18.0) / self.taskPace
        # Patient Toons naturally pause a little longer; energetic Toons tend
        # to make up their minds quickly.  Keep the global config authoritative.
        delay *= max(0.65, min(1.35, self.personality['patience']))
        now = globalClock.getFrameTime()
        self.idleUntil = now + delay
        crowded = self.manager.isBotCrowded(self.toon)
        if crowded:
            # A long POI linger is appropriate for one Toon, but not for ten
            # Toons occupying the exact same transform.  Let a crowded bot make
            # its short separation step almost immediately.
            self.idleUntil = min(
                self.idleUntil, now + random.uniform(0.15, 0.55))

        if not firstTime and not visiting and not crowded and self.__tryGoAfk(now):
            return

        # A short glance before moving and a rare idle emote make the cast read
        # as individuals without filling a busy playground with constant noise.
        self.idleTurnAt = self.idleUntil
        self.idleTurnUntil = self.idleUntil
        if delay >= 0.8 and random.random() < IDLE_TURN_CHANCE:
            self.idleTurnAt = now + random.uniform(0.05, max(0.06, delay * 0.35))
            self.idleTurnUntil = min(
                self.idleUntil,
                self.idleTurnAt + random.uniform(0.2, 0.65))
            self.idleTurnLeft = random.random() < 0.5
        # Treat the unscheduled case as already handled; otherwise the default
        # idleUntil timestamp would fire an emote at the end of every pause.
        self.idleEmoteSent = True
        self.idleEmoteIndex = None
        self.idleEmoteUntil = 0.0
        self.idleEmoteAt = self.idleUntil
        self.idleSitAt = self.idleUntil
        self.idleSitStage = None
        self.idleSitStageUntil = 0.0
        if delay >= 2.0 and random.random() < IDLE_EMOTE_CHANCE:
            self.idleEmoteSent = False
            self.idleEmoteIndex = random.choice(IDLE_EMOTES)
            self.idleEmoteAt = now + random.uniform(0.4, max(0.5, delay * 0.65))
            # Body emotes have Toon-dependent lengths.  Reserve a conservative
            # beat so the next route cannot start while observers still see
            # Wave/Think/Bored/Confused playing, which would look like sliding.
            emoteHold = IDLE_EMOTE_HOLD_SECONDS.get(
                self.idleEmoteIndex, 7.0)
            self.idleUntil = max(
                self.idleUntil,
                self.idleEmoteAt + emoteHold)
            self.idleEmoteUntil = (
                self.idleEmoteAt + emoteHold)
            self.idleTurnAt = self.idleUntil
            self.idleTurnUntil = self.idleUntil
        elif (getattr(self.manager, 'wantBotGroundSit', False)
              and not crowded and not firstTime and delay >= 3.5
              and random.random() < self.personality['idleSitChance']):
            # Players often sit for a moment while checking tasks or chatting.
            # Use the normal distributed SitStart/Sit states rather than a
            # custom animation, then stand before locomotion resumes.
            #
            # Off by default: the Toon 'Sit' pose is authored for the trolley
            # bench, so on open ground a Toon appears to sit on an invisible
            # chair (its shadow is suppressed while sitting, which makes the
            # float read even stronger).  ``want-bot-ground-sit`` re-enables it.
            self.idleSitAt = now + random.uniform(0.25, min(1.5, delay * 0.35))
            self.idleSitStage = 'waiting'
            sitDuration = random.uniform(*IDLE_SIT_SECONDS)
            self.idleUntil = max(
                self.idleUntil,
                self.idleSitAt + IDLE_SIT_START_SECONDS + sitDuration)
            self.idleTurnAt = self.idleUntil
            self.idleTurnUntil = self.idleUntil

        # One nearby player may be acknowledged with stock SpeedChat and a
        # wave.  Per-player and global cooldowns prevent a busy playground from
        # becoming a wall of greetings.
        greetedPlayer = False
        if (not firstTime and not crowded and self.idleSitStage is None
                and self.idleEmoteSent and delay >= 3.0):
            greetedPlayer = self.__maybeGreetNearbyPlayer(now)

        # Only a settled bot chats.  A long enough pause is also required so
        # the exchange finishes before either party walks away mid-sentence.
        # A beat that does not become small talk may instead become a friend
        # request to a nearby Toon (its own cooldown keeps that rare).
        if (not firstTime and not greetedPlayer and delay >= 6.0
                and self.idleSitStage is None):
            if not self.maybeSmallTalk():
                self.manager.maybeInitiateFriendship(self)

    def __pickNextLeg(self, continuous=False):
        if self.tripLegs:
            target, node, isFinal = self.tripLegs.pop(0)
            self.onFinalTripLeg = isFinal
            self.__startLegTo(target, node, purposeful=True,
                              continuous=continuous)
            if (isFinal and (self.__poiIsVisitable(self.tripPoiName)
                             or self.pois.get(self.tripPoiName, {}).get('kind')
                             == 'trolley')):
                # Doors queue you the rest of the way, and boarding a trolley
                # is a request rather than a touch -- neither needs the Toon
                # to land on the POI's own origin, which for the station prop
                # is inside the platform.
                self.legArriveDistance = VISIT_ARRIVE_DISTANCE
            return
        now = globalClock.getFrameTime()
        if self.pois and self.nodes and now >= self.nextTripAt:
            low, high = self.tripSeconds
            self.nextTripAt = now + random.uniform(low, high)
            stateBefore = self.state
            if self.__planTrip():
                # Most errands only queue walking legs and leave the brain in
                # the state it was already in, so the recursion below starts
                # the first of those legs.  A Cog HQ run is different: it takes
                # the brain over outright (state 'factory', teleporting out to
                # the facility rather than walking).  Recursing there found no
                # queued leg, fell through to the wander fallback, and
                # __startLegTo put the Toon straight back into 'move' -- which
                # is why every planned Factory/VP run died in the same frame it
                # was made, one line after the "is forming a public ..." log.
                if self.state == stateBefore:
                    self.__pickNextLeg()
                return
        anchor = self.nodes[self.currentNode]
        nextNode = None
        choices = self.neighbors.get(str(self.currentNode), [])
        choices = [i for i in choices
                   if isinstance(i, int) and 0 <= i < len(self.nodes)
                   and i != self.currentNode]
        if not choices or random.random() < self.microChance:
            # Small stroll near the current waypoint, then we stay anchored.
            candidates = []
            for _ in range(8):
                angle = random.uniform(0, 2 * math.pi)
                dist = random.uniform(2.0, max(2.0, self.wanderRadius))
                candidates.append((anchor[0] + math.cos(angle) * dist,
                                   anchor[1] + math.sin(angle) * dist,
                                   anchor[2]))
            target = (self.manager.chooseSpreadPosition(self.toon, candidates)
                      or candidates[0])
        else:
            target = self.manager.chooseSpreadPosition(
                self.toon, [self.nodes[index] for index in choices])
            nextNode = next((index for index in choices
                             if self.nodes[index] == target),
                            random.choice(choices))
            target = self.nodes[nextNode]
        self.__startLegTo(target, nextNode, purposeful=False)

    # ------------------------------------------------------------------ #
    # POI trips

    def __poiAvailable(self, poiName):
        return globalClock.getFrameTime() >= self.poiFailureUntil.get(
            poiName, 0.0)

    def __distanceToPoi(self, poiName):
        """Planar distance from the Toon to a POI, or inf if it has no pos."""
        poi = self.pois.get(poiName, {})
        target = poi.get('pos')
        if not target or len(target) < 2:
            return float('inf')
        pos = self.toon.getPos()
        return math.hypot(target[0] - pos[0], target[1] - pos[1])

    def __canRerouteTrip(self, poiName):
        """Whether an obstructed trip is worth re-planning again.

        Playground routes run up to ~40 graph nodes, and any single leg can be
        obstructed (a prop, a door apron, a bad edge).  A trip used to get
        exactly *one* re-route, so end-to-end arrival was roughly
        (1 - perLegFailure) ^ routeLength -- which is why only about a tenth of
        trips ever finished, and why bots looked like they were milling about
        in circles instead of running errands.

        Retrying is safe because each attempt re-anchors to the node the Toon
        actually stands on, so it resumes from wherever it got to rather than
        starting over.  The budget stops a genuinely unreachable POI from
        holding a Toon forever, and progress is required: two consecutive
        re-routes that get no closer mean the obstruction is not going to
        clear, whatever the budget says.
        """
        if not poiName:
            return False
        if self.tripRerouteCount >= TRIP_REROUTE_BUDGET:
            return False
        # The budget counts attempts; this bounds how long they may take.  A
        # re-route that closes some ground refunds the stall counter, so an
        # errand could alternate closing and stalling and keep its budget alive
        # while every leg underneath burned a full deadline.  A zero deadline
        # means no trip clock is running (a fixture, or a trip whose queue was
        # stubbed) and is deliberately not treated as "already expired".
        if self.tripDeadline and globalClock.getFrameTime() >= self.tripDeadline:
            self.log.info('TRIP', '%s(%s) has spent long enough trying to '
                          'reach "%s"; giving it up' %
                          (self.toon.getName(), self.toon.doId, poiName))
            return False
        distance = self.__distanceToPoi(poiName)
        if distance == float('inf'):
            return False
        if distance + TRIP_REROUTE_PROGRESS < self.tripBestPoiDistance:
            # Genuinely closer than at any earlier attempt: reset the patience.
            self.tripBestPoiDistance = distance
            self.tripRerouteStalls = 0
            return True
        self.tripRerouteStalls += 1
        return self.tripRerouteStalls <= TRIP_REROUTE_MAX_STALLS

    def __recordPoiFailure(self, poiName):
        self.tripDeadline = 0.0
        if not poiName:
            return
        # Errands that keep not working out wear a Toon down a little, which
        # nudges it toward trying something else rather than re-picking the
        # blocked destination on taste alone.
        BotDecisions.applyOutcome(self.mood, 'frustrated',
                                  globalClock.getFrameTime())
        count = min(self.poiFailureCount.get(poiName, 0) + 1, 4)
        self.poiFailureCount[poiName] = count
        delay = min(POI_FAILURE_COOLDOWN * count,
                    POI_FAILURE_COOLDOWN_MAX)
        self.poiFailureUntil[poiName] = globalClock.getFrameTime() + delay
        # Do not immediately select the same unreachable errand again on the
        # next idle tick.  The bot can wander, fight, or work another task while
        # the obstruction clears.
        self.nextTripAt = max(self.nextTripAt,
                              globalClock.getFrameTime() + min(delay, 45.0))

    def __recordPoiSuccess(self, poiName):
        self.tripDeadline = 0.0
        if not poiName:
            return
        self.poiFailureUntil.pop(poiName, None)
        self.poiFailureCount.pop(poiName, None)

    def __gagFillRatio(self):
        """How full this Toon's gag pouch is, 0..1."""
        inventory = getattr(self.toon, 'inventory', None)
        if inventory is None:
            return 1.0
        try:
            capacity = max(1, int(self.toon.getMaxCarry()))
            return max(0.0, min(1.0, inventory.totalProps / float(capacity)))
        except Exception:
            return 1.0

    def __collectNeeds(self, fishingPois):
        """How badly the game state calls for each errand this Toon could run.

        0 means "possible, but nothing is pushing for it".  Anything at or
        above BotDecisions.HARD_NEED is a wall rather than a preference and
        skips the scoring model entirely -- a Toon with an empty gag pouch is
        not choosing to visit the gag shop, it simply cannot fight.
        """
        needs = {}
        wantFishing = getattr(self.manager, 'wantFishing', False)
        canFish = bool(wantFishing and fishingPois)
        playgroundOnly = bool(getattr(self.manager, 'playgroundOnly', False))

        # Gags.  Graded, because "down to my last cupcake" and "used a couple
        # of gags" produced the same instant shop trip before.
        if (not playgroundOnly and 'gag_shop' in self.pois
                and self.__poiAvailable('gag_shop')):
            fill = self.__gagFillRatio()
            if fill <= 0.06:
                needs[BotDecisions.RESTOCK] = 1.8
            elif BotQuests.needsGagRestock(self.toon):
                # Ramps from mild at the 30% threshold to urgent near empty.
                needs[BotDecisions.RESTOCK] = 0.35 + (0.30 - fill) * 3.2
            else:
                needs[BotDecisions.RESTOCK] = 0.0

        # A full bucket blocks further casting and is worth real money.
        if canFish and self.__fishTankFull():
            needs[BotDecisions.SELL_FISH] = 1.15

        # Use the same carry-capacity check as the real QuestManager.  This is
        # deliberately not just ``not quests``: the default book has two slots,
        # allowing the bot to keep one storyline task and one For Fun task.
        needsTask = False
        if (not playgroundOnly
                and globalClock.getFrameTime()
                >= getattr(self, 'questOfferRetryAt', 0.0)):
            try:
                needsTask = bool(
                    self.manager.air.questManager.needsQuest(self.toon))
            except Exception:
                try:
                    needsTask = (len(getattr(self.toon, 'quests', ()) or ())
                                 < self.toon.getQuestCarryLimit())
                except Exception:
                    needsTask = not getattr(self.toon, 'quests', None)
        if (needsTask and 'hq' in self.pois
                and self.__poiAvailable('hq')):
            # An empty book stalls progression entirely.  Filling a second slot
            # is still important, but can wait behind healing or an empty pouch.
            needs[BotDecisions.QUEST] = (
                1.30 if not getattr(self.toon, 'quests', None) else 1.05)

        self.fishingIsChore = False
        if canFish and self.toon.getMoney() > 0 and not self.__fishTankFull():
            # A recover-from-fish task is work, not leisure: it counts as a
            # real need while the QuestManager counter is still short.
            taskNeed = 0.0
            try:
                fishingTask = BotQuests.fishingTaskSpec(self.toon)
            except Exception:
                fishingTask = None
            if fishingTask and not fishingTask.get('complete'):
                location = fishingTask.get('location', 1)
                hood = ZoneUtil.getCanonicalHoodId(
                    self.homeZone or self.toon.zoneId)
                locationMatches = location == 1
                if not locationMatches:
                    try:
                        locationMatches = (
                            ZoneUtil.getCanonicalHoodId(location) == hood)
                    except Exception:
                        locationMatches = False
                if locationMatches:
                    # These tasks want up to four finds at as little as a 20%
                    # chance per cast, so they take many short trips.  Lean in
                    # as the counter fills, the way a player pushes to finish
                    # something they are nearly done with.
                    count = max(1, int(fishingTask.get('count', 1) or 1))
                    progress = max(0, min(int(fishingTask.get('progress', 0)
                                              or 0), count))
                    taskNeed = (FISH_TASK_NEED +
                                FISH_TASK_NEED_RAMP * (progress / float(count)))
                    self.fishingIsChore = True
            needs[BotDecisions.FISH] = taskNeed

        # Fighting is task-driven.  Free bots otherwise keep hanging out in
        # playgrounds, while recruited companions may still help their player
        # through the separate companion/battle paths.
        self.factoryIsChore = False
        if getattr(self.manager, 'wantBattles', False):
            hasCogWork = False
            try:
                spec = BotQuests.cogHuntSpec(self.toon)
                hasCogWork = bool(spec and not spec.get('complete'))
            except Exception:
                pass
            try:
                buildingSpec = BotQuests.buildingTaskSpec(self.toon)
                hasCogWork = (hasCogWork or bool(
                    buildingSpec and not buildingSpec.get('complete')))
            except Exception:
                pass
            if hasCogWork:
                needs[BotDecisions.HUNT] = 0.85
            # A playground resident never disappears into a Cog HQ.  Its task
            # is a playground/street job by construction, and a facility or
            # boss run would take it out of the hood it exists to populate for
            # half an hour at a time.
            instanceSpec = None
            residentBot = self.isResident()
            if not residentBot:
                # The Cog HQ arc outranks task-driven runs: a Daisy Gardens bot
                # late in its task line is deliberately at the Factory building
                # a disguise, and a Cog HQ crew Toon has no tasks at all -- its
                # HQ's facilities are the only thing it does.  See
                # toontown.bots.BotCogHQ and BotSellbotHQ.
                try:
                    instanceSpec = self.manager.cogHqArcSpec(self.toon)
                except Exception:
                    instanceSpec = None
            if (instanceSpec is None and not residentBot
                    and getattr(self.manager, 'wantBosses', False)):
                try:
                    bossSpec = BotQuests.bossTaskSpec(self.toon)
                except Exception:
                    bossSpec = None
                if (bossSpec and not bossSpec.get('complete') and
                        bossSpec.get('eligible')):
                    instanceSpec = bossSpec
                elif not bossSpec:
                    try:
                        instanceSpec = BotBosses.promotionBossSpec(
                            self.toon)
                    except Exception:
                        instanceSpec = None
            if (instanceSpec is None and not residentBot and
                    getattr(self.manager, 'wantFactories', False)):
                try:
                    instanceSpec = BotQuests.facilityTaskSpec(self.toon)
                except Exception:
                    instanceSpec = None
                if not instanceSpec:
                    try:
                        instanceSpec = BotFacilities.disguiseFacilitySpec(
                            self.toon)
                    except Exception:
                        instanceSpec = None
                if not instanceSpec:
                    try:
                        instanceSpec = BotFacilities.promotionFacilitySpec(
                            self.toon)
                    except Exception:
                        instanceSpec = None
            if instanceSpec and not instanceSpec.get('complete'):
                # An accepted facility/boss objective is committed work. Empty
                # gags can still outrank it and send the Toon to restock.
                needs[BotDecisions.FACTORY] = 1.65
                self.factoryIsChore = True

        # The trolley.  Deliberately a taste-driven errand rather than a need:
        # its job is to give the playground crowd somewhere to be that is not
        # the fishing dock, so it competes with fishing and roaming on
        # preference and boredom rather than out-ranking them.  A car that
        # already has its share of bots is not offered at all, so a player
        # walking up to the platform still finds a seat.
        self.trolleyIsChore = False
        if (getattr(self.manager, 'wantBotTrolley', False)
                and 'trolley' in self.pois
                and self.__poiAvailable('trolley')):
            trolley = self.manager.findTrolley(self.toon)
            if trolley is not None and self.manager.trolleyHasRoomForBot(
                    trolley):
                needs[BotDecisions.TROLLEY] = TROLLEY_NEED
                if self.__trolleyTaskUnfinished():
                    # "Ride the trolley" is one of the first tasks in the game
                    # and used to be unfinishable for a bot.
                    needs[BotDecisions.TROLLEY] = TROLLEY_TASK_NEED
                    self.trolleyIsChore = True

        # Delivering a finished task is satisfying and ends the errand loop.
        if (not playgroundOnly and self.taskPoiName
                and self.__poiAvailable(self.taskPoiName)):
            ready = False
            try:
                ready = bool(BotQuests.taskReadyToTurnIn(self.toon))
            except Exception:
                pass
            ready = (ready or bool(self.pois.get(
                self.taskPoiName, {}).get('taskObjectiveComplete')))
            needs[BotDecisions.TURN_IN] = 1.25 if ready else 0.25

        # A fishing task with nothing else to work on is a wall, not a taste:
        # no Cogs to fight for the book, nothing finished to hand in, and the
        # only thing that can advance this Toon is standing on the dock.  Left
        # as a preference it competed with fetching yet another task, and an
        # unlucky combination of taste and boredom could stall a Toon on one
        # fish task more or less indefinitely.
        if (self.fishingIsChore
                and not needs.get(BotDecisions.HUNT)
                and needs.get(BotDecisions.TURN_IN, 0.0) < 1.0
                and needs.get(BotDecisions.RESTOCK, 0.0) < BotDecisions.HARD_NEED):
            needs[BotDecisions.FISH] = max(
                needs.get(BotDecisions.FISH, 0.0), BotDecisions.HARD_NEED)

        # There is always the option of just wandering about.
        needs[BotDecisions.ROAM] = 0.0
        return needs

    def __dispatchActivity(self, kind, fishingPois):
        """Turn a chosen errand into queued legs.  False if it did not work."""
        if kind in (BotDecisions.FISH, BotDecisions.SELL_FISH):
            if not fishingPois:
                return False
            # __queueTripToPoi picks the fisherman or a free spot itself,
            # based on whether the bucket is full.
            return self.__queueTripToPoi(random.choice(fishingPois))
        if kind == BotDecisions.TROLLEY:
            return self.__queueTripToPoi('trolley')
        if kind == BotDecisions.RESTOCK:
            return self.__queueTripToPoi('gag_shop')
        if kind == BotDecisions.QUEST:
            return self.__queueTripToPoi('hq')
        if kind == BotDecisions.HUNT:
            return self.__tryPlanHunt()
        if kind == BotDecisions.FACTORY:
            return self.__tryPlanFactory()
        if kind == BotDecisions.TURN_IN:
            return self.__tryPlanTaskVisit()
        if kind == BotDecisions.BUILDING:
            # Buildings are not planned from the playground: they are chosen on
            # a street, straight after a win, by __tryEnterBuilding (which is
            # where this Toon's building preference is applied).  Report failure
            # so the caller picks a different errand rather than silently
            # treating it as a stroll.
            return False
        # ROAM, or anything unrecognised: pick any reachable POI to drift to.
        available = [name for name in sorted(self.pois)
                     if self.__poiAvailable(name)]
        if not available:
            return False
        return self.__queueTripToPoi(random.choice(available))

    def __noteActivity(self, kind, now):
        """Remember this errand so repeating it starts to feel stale."""
        self.recentActivities.append((kind, now))
        # Only the recent window ever matters; keep the list short.
        cutoff = now - BotDecisions.BOREDOM_WINDOW_SECONDS
        self.recentActivities = [entry for entry in self.recentActivities
                                 if entry[1] >= cutoff][-12:]
        self.currentIntent = kind
        self.intentUntil = now + BotDecisions.commitmentFor(
            kind, self.toon.doId)

    def __planTrip(self):
        """Choose and queue the next errand.

        The old version was a fixed priority ladder, so every Toon in the same
        situation did the same thing in the same order.  Now each eligible
        errand is scored by need, this Toon's taste, how recently it did that
        already, and how its last few battles went -- then sampled, so two
        Toons standing side by side can reasonably want different things.
        Genuine walls (an empty gag pouch) still bypass all of that.
        """
        fishingPois = [name for name, poi in self.pois.items()
                       if poi.get('kind') == 'fishing'
                       and self.__poiAvailable(name)]
        now = globalClock.getFrameTime()
        BotDecisions.decayMood(self.mood, now)
        needs = self.__collectNeeds(fishingPois)
        if not needs:
            return False

        # A Toon that decided to go fishing does not reconsider three seconds
        # later because its gag count changed by one.  Stay with the current
        # errand while it is still live and still available.
        if (self.currentIntent is not None and now < self.intentUntil
                and self.currentIntent in needs
                and not any(value >= BotDecisions.HARD_NEED
                            for value in needs.values())):
            if self.__dispatchActivity(self.currentIntent, fishingPois):
                return True

        # Errands the Toon's own toontask requires, which taste and boredom do
        # not get to veto.  See BotDecisions.scoreActivity.
        chores = []
        if self.fishingIsChore:
            chores.append(BotDecisions.FISH)
        if self.trolleyIsChore:
            chores.append(BotDecisions.TROLLEY)
        if self.factoryIsChore:
            chores.append(BotDecisions.FACTORY)
        chores = tuple(chores)

        remaining = dict(needs)
        # Up to a few attempts: an errand can turn out to be unreachable (no
        # huntable Cog on any street, a blocked door), in which case the Toon
        # picks something else rather than standing still.
        for _attempt in range(3):
            kind = BotDecisions.chooseActivity(
                remaining, self.activityPrefs, self.recentActivities,
                self.mood, now, chores=chores)
            if kind is None:
                break
            if self.__dispatchActivity(kind, fishingPois):
                self.__noteActivity(kind, now)
                return True
            # That errand did not pan out; do not consider it again this pass.
            remaining.pop(kind, None)
            if not remaining:
                break

        # Nothing worked out.  Fall back to the old catch-all so a bot is never
        # left with no leg to walk.
        available = [name for name in sorted(self.pois)
                     if self.__poiAvailable(name)]
        if not available:
            return False
        return self.__queueTripToPoi(random.choice(available))

    def __queueTripToPoi(self, poiName, finalApproach=True):
        """Queue graph legs toward a POI; True on success.

        With ``finalApproach`` (the default), a last leg walks from the nearest
        waypoint to the POI itself -- needed for building doors.  Hunts pass
        ``finalApproach=False``: the tunnel POI is often past a wall or off the
        walkable mesh, and the bot only has to get *near* the tunnel before it
        steps onto the street, so the destination is simply the nearest
        reachable waypoint node (no wall-pushing on an unreachable point).
        """
        poi = self.pois.get(poiName, {})
        # A fresh trip starts with a full retry budget.  __finishLeg restores
        # its own counters straight after calling this when it is re-routing an
        # existing trip rather than starting a new one.
        self.tripRerouted = False
        self.tripRerouteCount = 0
        self.tripRerouteStalls = 0
        self.tripBestPoiDistance = float('inf')
        self.tripDeadline = globalClock.getFrameTime() + TRIP_TIME_BUDGET
        target = tuple(poi.get('pos', ()))
        if len(target) != 3:
            return False
        self.tripFishingSpot = None
        self.fishingFisherman = None
        if (poi.get('kind') == 'fishing'
                and getattr(self.manager, 'wantFishing', False)):
            if self.__fishTankFull():
                fisherman = self.manager.findPlaygroundFisherman(self.toon)
                if fisherman is not None:
                    npcPos = fisherman.getPos()
                    target = self.__localToWorld(
                        (npcPos[0], npcPos[1], npcPos[2]), fisherman.getH(),
                        0.0, 3.0)
                    self.fishingFisherman = fisherman
            else:
                spot = self.manager.findAvailableFishingSpot(self.toon, target)
                if spot is not None:
                    posHpr = spot.getPosHpr()
                    target = (posHpr[0], posHpr[1], posHpr[2])
                    self.tripFishingSpot = spot

        parents = self.__bfsParents(self.currentNode)
        best = None
        for idx in parents:
            node = self.nodes[idx]
            dist = math.hypot(node[0] - target[0], node[1] - target[1])
            if best is None or dist < best[0]:
                best = (dist, idx)
        if best is None:
            return False
        anchor = best[1]

        path = []
        cursor = anchor
        while cursor != self.currentNode:
            path.append(cursor)
            cursor = parents[cursor]
        path.reverse()

        self.tripLegs = [(self.nodes[i], i, False) for i in path]
        if finalApproach:
            # Enterable buildings are approached via the open walkway in front
            # of the best-placed door rather than the grid-snapped trigger spot,
            # which often grazes the porch collision and strands the bot.
            approach = self.manager.visitDoorApproach(self.toon, poi,
                                                      self.nodes[anchor])
            finalTarget = approach if approach is not None else target
            if approach is None:
                finalTarget = self.manager.choosePoiPosition(
                    self.toon, finalTarget, poi.get('kind'))
            self.tripLegs.append((finalTarget, None, True))
        elif self.tripLegs:
            # Reuse the last graph node as the (reachable) final destination.
            last = self.tripLegs[-1]
            self.tripLegs[-1] = (last[0], last[1], True)
        else:
            # Already standing on the nearest node; make a trivial final leg.
            self.tripLegs = [(self.nodes[anchor], anchor, True)]
        self.tripPoiName = poiName
        self.log.info('TRIP', '%s(%s) heading to poi "%s"%s via %s node(s)' %
                      (self.toon.getName(), self.toon.doId, poiName,
                       ' (toontask)' if poiName == self.taskPoiName else '',
                       len(path)))
        return True

    # ------------------------------------------------------------------ #
    # Street cog hunts (fighting the Cogs the toontask needs)

    def __tunnelPoiForBranch(self, branch):
        for name, poi in self.pois.items():
            if poi.get('kind') == 'tunnel' and poi.get('branch') == branch:
                return name
        return None

    def __tunnelDataForBranch(self, branch):
        name = self.__tunnelPoiForBranch(branch)
        return (name, self.pois.get(name, {})) if name else (None, {})

    def __tryPlanTaskVisit(self):
        """Queue a real trip to the NPC required by the current ToonTask.

        Playground HQ/gag-shop destinations keep using the local waypoint
        graph.  A named NPC on a street first uses that street's configured
        tunnel, then the suit/DNA sidewalk graph to the exact landmark door.
        """
        poiName = self.taskPoiName
        poi = self.pois.get(poiName, {})
        if not poiName or not poi:
            return False
        if poi.get('kind') != 'toon_shop':
            return self.__queueTripToPoi(poiName)
        # An unfinished Cog/fish/building counter still names its eventual
        # recipient.  Do the objective first instead of repeatedly visiting
        # that NPC for the stock "not finished yet" dialogue.
        if not poi.get('taskObjectiveComplete', False):
            return False
        branch = poi.get('branch')
        if branch is None:
            return False
        try:
            onStreet = not ZoneUtil.isPlayground(branch)
        except Exception:
            onStreet = True
        if not onStreet:
            return self.__queueTripToPoi(poiName)
        tunnelPoi = self.__tunnelPoiForBranch(branch)
        if tunnelPoi is None or not self.__queueTripToPoi(
                tunnelPoi, finalApproach=False):
            return False
        self.huntPending = (branch, {'_taskVisitPoi': poiName})
        self.huntBuildingSpec = None
        self.buildingCoverage = None
        self.huntRerouted = False
        self.log.info('TASK', '%s(%s) is walking to street %s to talk to NPC %s' %
                      (self.toon.getName(), self.toon.doId, branch,
                       poi.get('npcId', '?')))
        return True

    def __tryPlanHunt(self, forced=False, preferredBranch=None):
        """Queue a player-style trip to a street objective.

        Task-driven trips support ordinary Cog defeats, recover-items held by
        specific Cogs, and Cog buildings.  ``forced`` is the population
        director posting an otherwise-free bot to a quiet branch for visible
        street life even when its current task has no street work.
        """
        manager = self.manager
        if not getattr(manager, 'wantBattles', False):
            return False
        if not forced and random.random() > getattr(manager, 'huntChance', 0.6):
            return False

        try:
            buildingSpec = BotQuests.buildingTaskSpec(self.toon)
        except Exception:
            buildingSpec = None
        if buildingSpec and buildingSpec.get('complete'):
            buildingSpec = None

        try:
            spec = BotQuests.cogHuntSpec(self.toon)
        except Exception:
            spec = None
        if spec and spec.get('complete'):
            spec = None

        if not buildingSpec and not spec and not forced:
            return False

        objectiveLocation = (buildingSpec.get('location') if buildingSpec
                             else spec.get('location') if spec else 1)
        hood = ZoneUtil.getCanonicalHoodId(self.homeZone or self.toon.zoneId)
        branches = manager.huntBranches(hood, objectiveLocation)
        if buildingSpec:
            branches = [branch for branch in branches
                        if manager.hasCogBuilding(branch, buildingSpec)]
            # A matching building may not exist right now. Do not let that
            # temporarily unavailable slot starve ordinary Cog work in the
            # bot's other task slot.
            if not branches and spec:
                buildingSpec = None
                branches = manager.huntBranches(
                    hood, spec.get('location', Quests.Anywhere))
        if not branches and forced:
            branches = manager.huntBranches(hood, 1)
            buildingSpec = None
            spec = None

        # Population assignments take precedence over task preference.  The bot
        # walks the assigned branch for this tour, then resumes its task later.
        if forced and preferredBranch is not None:
            hoodBranches = manager.huntBranches(hood, 1)
            if preferredBranch in hoodBranches:
                if (buildingSpec and preferredBranch not in branches):
                    buildingSpec = None
                if spec and preferredBranch not in branches:
                    spec = None
                branches = [preferredBranch]

        random.shuffle(branches)
        if preferredBranch in branches:
            branches.remove(preferredBranch)
            branches.insert(0, preferredBranch)

        branch = None
        if buildingSpec:
            branch = branches[0] if branches else None
        else:
            for candidate in branches:
                if manager.findHuntableSuit(candidate, spec) is not None:
                    branch = candidate
                    break
            if branch is None and forced and branches:
                # No Cog is battle-ready this instant.  A posted bot still walks
                # onto the assigned street and patrols until one arrives.
                branch = (preferredBranch if preferredBranch in branches
                          else random.choice(branches))
                spec = None

        if branch is None:
            return False
        tunnelPoi = self.__tunnelPoiForBranch(branch)
        # Tunnel trigger coordinates are often behind collision.  Reaching the
        # nearest validated graph node is the legal walk-up; the normal tunnel
        # transition handles the final step onto the street.
        if tunnelPoi is None or not self.__queueTripToPoi(
                tunnelPoi, finalApproach=False):
            return False
        self.huntPending = (branch, spec)
        self.huntBuildingSpec = buildingSpec
        self.huntRerouted = False
        if buildingSpec:
            purpose = 'its Cog-building toontask'
        elif forced:
            purpose = 'street duty'
        else:
            purpose = 'its toontask'
        self.log.info('HUNT', '%s(%s) heading out to street %s (%s)' %
                      (self.toon.getName(), self.toon.doId, branch, purpose))
        return True

    # ------------------------------------------------------------------ #
    # Street duty (manager-driven playground/street population balance)

    def isAtHome(self):
        """Whether this bot currently counts toward its playground's crowd."""
        if self.homeZone is None:
            return True
        if self.toon.zoneId == self.homeZone:
            return True
        # A bot inside a playground shop is a moment away from stepping back
        # out of the door; it belongs to the playground, not the streets.
        return self.visitReturnZone == self.homeZone

    def isOnStreetDuty(self):
        return globalClock.getFrameTime() < self.streetTourUntil

    def readyForStreetDuty(self):
        """Whether the manager may post this bot out to a street right now.

        The old idle-only test sampled a 0.5--3 second state once every twenty
        seconds, so a large cast could have zero eligible bots even though most
        were merely strolling.  A real player can turn toward a tunnel mid-walk;
        ordinary movement may therefore be redirected without teleporting.
        """
        if not self.started or self.walker is None:
            return False
        if self.isAfk():
            return False
        if not getattr(self.manager, 'wantBattles', False):
            return False
        if self.isOnStreetDuty() or self.huntPending is not None:
            return False
        if self.state not in ('idle', 'move'):
            return False
        # Finish a completed-task turn-in or a door/fishing final approach; those
        # are visible commitments rather than disposable wandering legs.
        if self.state == 'move' and self.onFinalTripLeg:
            if self.__poiIsVisitable(self.tripPoiName):
                return False
            try:
                if (self.tripPoiName == self.taskPoiName
                        and BotQuests.taskReadyToTurnIn(self.toon)):
                    return False
            except Exception:
                pass
        if self.helpStage is not None or self.helpRequester is not None:
            return False
        if self.needsHealing():
            return False
        try:
            if BotQuests.needsGagRestock(self.toon):
                return False
        except Exception:
            pass
        return True

    def assignedStreetBranch(self):
        """Street branch this bot occupies or is currently assigned to."""
        if self.returnBranch is not None:
            return self.returnBranch
        if self.huntPending is not None:
            return self.huntPending[0]
        if self.isOnStreetDuty():
            return self.huntBranch
        return None

    def deployToStreet(self, preferredBranch=None):
        """Post this bot out for a street tour.  True if it set off."""
        if self.state == 'move' or self.tripLegs:
            oldPoi = self.tripPoiName
            self.__clearRoute()
            self.tripFishingSpot = None
            self.__reanchorToNearestNode()
            self.state = 'idle'
            self.log.info('DUTY', '%s(%s) turned from %s toward street duty' %
                          (self.toon.getName(), self.toon.doId,
                           ('poi "%s"' % oldPoi) if oldPoi else 'its stroll'))
        low, high = getattr(self.manager, 'streetTourSeconds', (300.0, 900.0))
        self.streetTourUntil = globalClock.getFrameTime() + random.uniform(low, high)
        self.streetBattlesThisTour = 0
        self.streetBattleBreakAt = self.personality['battleBreakEvery']
        if self.__tryPlanHunt(forced=True, preferredBranch=preferredBranch):
            self.__pickNextLeg()
            return True
        self.streetTourUntil = 0.0
        self.huntBuildingSpec = None
        self.buildingCoverage = None
        return False

    def activeBuildingCoverage(self):
        """Coverage key this Toon is already travelling or grouping for."""
        return self.buildingCoverage

    def deployToBuildingCoverage(self, branch, cogTrack, coverageKey):
        """Walk a resident to a real building and advertise its group.

        This deliberately reuses the BuildingQuest path rather than moving a
        Toon or manufacturing a listing in-place: the resident walks through
        its playground tunnel, claims a live exterior elevator, and only then
        creates the same server-authoritative listing as a task-driven Toon.
        """
        if (not self.isResident() or not self.readyForStreetDuty()
                or not self.readyForBuilding()):
            return False
        spec = {
            'buildingTrack': cogTrack,
            'minFloors': None,
            'location': 1,
            '_groupFinderCoverage': True,
        }
        if not self.manager.hasCogBuilding(branch, spec):
            return False
        tunnelPoi = self.__tunnelPoiForBranch(branch)
        if tunnelPoi is None:
            return False

        if self.state == 'move' or self.tripLegs:
            oldPoi = self.tripPoiName
            self.__clearRoute()
            self.tripFishingSpot = None
            self.__reanchorToNearestNode()
            self.state = 'idle'
            self.log.info(
                'BLDG', '%s(%s) turned from %s toward a Group Finder '
                'building listing' %
                (self.toon.getName(), self.toon.doId,
                 ('poi "%s"' % oldPoi) if oldPoi else 'its stroll'))

        if not self.__queueTripToPoi(tunnelPoi, finalApproach=False):
            return False
        low, high = getattr(self.manager, 'streetTourSeconds',
                            (300.0, 900.0))
        self.streetTourUntil = (globalClock.getFrameTime() +
                                random.uniform(low, high))
        self.streetBattlesThisTour = 0
        self.streetBattleBreakAt = self.personality['battleBreakEvery']
        self.huntPending = (branch, None)
        self.huntBuildingSpec = spec
        self.huntRerouted = False
        self.buildingCoverage = tuple(coverageKey)
        self.__pickNextLeg()
        self.log.info(
            'BLDG', '%s(%s) is covering %s with a public building group on '
            'street %s' %
            (self.toon.getName(), self.toon.doId,
             self.buildingCoverage, branch))
        return True

    def recallToPlayground(self):
        """End the street tour; the bot goes home at its next decision point."""
        self.streetTourUntil = 0.0

    def __reanchorToNearestNode(self):
        """Point currentNode at the waypoint the bot is physically closest to."""
        if not self.nodes:
            return
        pos = self.toon.getPos()
        best = None
        for index, node in enumerate(self.nodes):
            dist = math.hypot(node[0] - pos[0], node[1] - pos[1])
            if best is None or dist < best[0]:
                best = (dist, index)
        if best is not None:
            self.currentNode = best[1]

    def __bfsParents(self, startNode):
        """Parent map of every waypoint reachable from ``startNode``."""
        parents = {startNode: startNode}
        queue = [startNode]
        while queue:
            current = queue.pop(0)
            for neighbor in self.undirected.get(current, ()):
                if neighbor not in parents:
                    parents[neighbor] = current
                    queue.append(neighbor)
        return parents

    def __startLegTo(self, target, targetNode=None, purposeful=False,
                     continuous=False):
        # A sitting/emoting Toon stands before movement, preventing the first
        # running packet from sliding an old body animation across the ground.
        self.__resumeLocomotion()
        self.idleSitStage = None
        self.state = 'move'
        self.targetPos = target
        self.targetNode = targetNode
        self.legArriveDistance = ARRIVE_DISTANCE
        self.legBrakeForArrival = (not purposeful or self.onFinalTripLeg)
        pos = self.toon.getPos()
        dx = target[0] - pos[0]
        dy = target[1] - pos[1]
        self.legLength = max(math.sqrt(dx * dx + dy * dy), 0.001)
        now = globalClock.getFrameTime()
        self.legAccelSeconds = random.uniform(0.2, 0.55)
        # Preserve momentum across the invisible graph nodes of one purposeful
        # trip.  Only a genuine stop/new leg gets the brief walk-to-run ramp.
        self.legStartedAt = (now - self.legAccelSeconds
                             if continuous else now)
        if purposeful and not continuous:
            self.legSpeedScale = self.runSpeedScale * random.uniform(0.96, 1.02)
        elif not purposeful:
            self.legSpeedScale = self.strollSpeedScale * random.uniform(0.9, 1.08)
        # Leave ample time for wall recovery and detours, but never chase a
        # destination forever when the sparse high-level graph is obstructed.
        self.legDeadline = now + (self.legLength / OTPGlobals.ToonForwardSpeed) * 4.0 + 8.0
        self.progressPos = (pos[0], pos[1])
        self.progressCheckAt = now + STUCK_CHECK_PERIOD
        self.legBestDistance = self.legLength
        self.legLastProgressAt = now
        self.legRecoveryCount = 0
        self.recoveryStage = None
        self.recoveryOwner = None
        self.__resetLocalNavigation()

    def __finishLeg(self, arrived):
        if arrived and self.targetNode is not None:
            self.currentNode = self.targetNode
        visiting = False
        finishedPoi = None
        huntEntry = None
        if self.onFinalTripLeg:
            visiting = True
            shortfall = 0.0
            if not arrived and self.targetPos is not None:
                pos = self.toon.getPos()
                shortfall = math.hypot(self.targetPos[0] - pos[0],
                                       self.targetPos[1] - pos[1])
            if self.huntPending is not None:
                # The hunt trip's final leg is the street tunnel.  The exact
                # spot does not matter (the bot is relocated to the Cog), so
                # step onto the street from wherever the walk ended.
                huntEntry = self.huntPending
                self.log.info('HUNT', '%s(%s) reached the tunnel area (%.0f '
                              'units short); stepping onto the street' %
                              (self.toon.getName(), self.toon.doId, shortfall))
            elif arrived:
                finishedPoi = self.tripPoiName
                self.__recordPoiSuccess(finishedPoi)
                self.log.info('TRIP', '%s(%s) arrived at poi "%s"' %
                              (self.toon.getName(), self.toon.doId,
                               self.tripPoiName))
            elif (shortfall <= VISIT_SALVAGE_DISTANCE
                    and self.__poiIsVisitable(self.tripPoiName)):
                # Near enough: the door-queue animation walks the rest.
                finishedPoi = self.tripPoiName
                self.__recordPoiSuccess(finishedPoi)
                self.log.info('TRIP', '%s(%s) reached the door area of poi '
                              '"%s" (%.0f units short)' %
                              (self.toon.getName(), self.toon.doId,
                               self.tripPoiName, shortfall))
            elif (self.__poiIsVisitable(self.tripPoiName)
                    and not self.tripRerouted):
                # Door aprons are intentionally spread across several legal
                # customer positions.  If one final approach hits porch
                # collision, re-anchor and try a different apron once instead
                # of feeding the gag-shop abandonment loop indefinitely.
                poiName = self.tripPoiName
                self.tripLegs = []
                self.tripPoiName = None
                savedDeadline = self.tripDeadline
                self.__reanchorToNearestNode()
                if self.__queueTripToPoi(poiName):
                    # Same trip, so it keeps the same wall clock.
                    self.tripDeadline = savedDeadline
                    self.tripRerouted = True
                    self.huntPending = None
                    self.onFinalTripLeg = False
                    self.targetPos = None
                    self.targetNode = None
                    self.recoveryStage = None
                    self.log.info('TRIP', '%s(%s) is retrying the final '
                                  'approach to "%s" from a different route' %
                                  (self.toon.getName(), self.toon.doId,
                                   poiName))
                    self.__pickNextLeg(continuous=True)
                    return
            else:
                self.__recordPoiFailure(self.tripPoiName)
                self.log.info('TRIP', '%s(%s) gave up short of poi "%s" '
                              '(%.0f units away)' %
                              (self.toon.getName(), self.toon.doId,
                               self.tripPoiName, shortfall))
            self.tripPoiName = None
            self.huntPending = None
        elif self.tripLegs and not arrived:
            # A route leg was obstructed.  A trip on its way out to a street is
            # worth saving: re-plan once from where the bot actually stands, and
            # if that route stalls too, step onto the street from here.  The
            # tunnel is only a staging point -- __enterStreet relocates the bot
            # to the Cog either way -- so giving up on it stranded bots in the
            # playground for whole sessions.
            if self.huntPending is not None:
                poiName = self.tripPoiName
                self.tripLegs = []
                if not self.huntRerouted and poiName:
                    self.huntRerouted = True
                    self.tripPoiName = None
                    # Re-plan from where the bot actually stands.  currentNode
                    # still names the node it left (the leg never arrived), so
                    # routing from it would walk the bot back the way it came.
                    self.__reanchorToNearestNode()
                    if self.__queueTripToPoi(poiName, finalApproach=False):
                        self.log.info('TRIP', '%s(%s) re-routing to "%s" after '
                                      'an obstructed leg' %
                                      (self.toon.getName(), self.toon.doId,
                                       poiName))
                        self.onFinalTripLeg = False
                        self.targetPos = None
                        self.targetNode = None
                        self.recoveryStage = None
                        self.__pickNextLeg(continuous=True)
                        return
                huntEntry = self.huntPending
                self.tripPoiName = None
                self.huntPending = None
                self.log.info('HUNT', '%s(%s) could not walk the whole way to '
                              'the tunnel; heading out from here' %
                              (self.toon.getName(), self.toon.doId))
            else:
                poiName = self.tripPoiName
                self.tripLegs = []
                if self.__canRerouteTrip(poiName):
                    # __queueTripToPoi clears the retry bookkeeping, because
                    # for every other caller it begins a brand new trip.  This
                    # is a continuation of one already in progress, so carry
                    # the budget across or the counter would sit at 1 forever
                    # and an unreachable POI could retry without end.
                    savedCount = self.tripRerouteCount
                    savedStalls = self.tripRerouteStalls
                    savedBest = self.tripBestPoiDistance
                    savedDeadline = self.tripDeadline
                    self.tripPoiName = None
                    self.__reanchorToNearestNode()
                    if self.__queueTripToPoi(poiName):
                        self.tripRerouteCount = savedCount + 1
                        self.tripRerouteStalls = savedStalls
                        self.tripBestPoiDistance = savedBest
                        # The wall clock covers the trip, not the attempt.
                        # Letting the fresh queue reset it would hand every
                        # re-route a full budget again, which is the loop the
                        # clock exists to bound.
                        self.tripDeadline = savedDeadline
                        self.log.info('TRIP', '%s(%s) re-routing to "%s" '
                                      'after an obstructed leg (attempt %s)' %
                                      (self.toon.getName(), self.toon.doId,
                                       poiName, self.tripRerouteCount))
                        self.onFinalTripLeg = False
                        self.targetPos = None
                        self.targetNode = None
                        self.recoveryStage = None
                        self.__pickNextLeg(continuous=True)
                        return
                self.log.info('TRIP', '%s(%s) abandoned the trip to "%s" '
                              'after %s re-route(s)' %
                              (self.toon.getName(), self.toon.doId, poiName,
                               self.tripRerouteCount))
                self.__recordPoiFailure(poiName)
                self.tripPoiName = None
                self.tripFishingSpot = None
        self.onFinalTripLeg = False
        self.targetPos = None
        self.targetNode = None
        self.recoveryStage = None
        self.recoveryOwner = None
        self.__resetLocalNavigation()
        if huntEntry is not None:
            if self.__enterStreet(*huntEntry):
                return
            self.huntBuildingSpec = None
            self.buildingCoverage = None
            self.log.info('HUNT', '%s(%s) could not enter its assigned street; '
                          'staying in the playground' %
                          (self.toon.getName(), self.toon.doId))
            self.__enterIdle()
            return
        if finishedPoi and self.__beginVisit(finishedPoi):
            return
        if finishedPoi and self.__beginFishing(finishedPoi):
            return
        if finishedPoi and self.__beginTrolley(finishedPoi):
            return
        if arrived and self.tripLegs:
            # Look through graph nodes on a purposeful trip.  Stopping for a
            # random beat at every invisible waypoint was the largest source of
            # the old mechanical run/stop/run cadence; steering into the next
            # leg produces the continuous cornering a player would use.
            self.__pickNextLeg(continuous=True)
            return
        self.__enterIdle(visiting=visiting)

    def __beginRecovery(self, now, owner='leg'):
        if self.recoveryStage is not None:
            return
        self.recoveryOwner = owner
        if owner == 'local':
            self.localNavRecoveryCount += 1
            attempt = self.localNavRecoveryCount
        else:
            self.legRecoveryCount += 1
            attempt = self.legRecoveryCount
        self.recoveryStage = 'reverse'
        self.recoveryUntil = now + random.uniform(0.55, 0.85)
        # Alternate sides across attempts so a bot wedged against a concave
        # corner does not repeat the exact same failed escape forever.
        self.recoveryTurnLeft = bool(attempt % 2)

    def __driveRecovery(self, now, dt):
        if self.recoveryStage == 'reverse' and now >= self.recoveryUntil:
            self.recoveryStage = 'detour'
            self.recoveryUntil = now + random.uniform(1.0, 1.8)

        if self.recoveryStage == 'detour' and now >= self.recoveryUntil:
            self.recoveryStage = None
            pos = self.toon.getPos()
            self.progressPos = (pos[0], pos[1])
            self.progressCheckAt = now + STUCK_CHECK_PERIOD
            if self.recoveryOwner == 'local':
                self.localNavLastProgressAt = now
            else:
                self.legLastProgressAt = now
            self.recoveryOwner = None
            return False

        turnLeft = self.recoveryTurnLeft
        turnRight = not turnLeft
        if self.recoveryStage == 'reverse':
            self.walker.setInputs(reverse=True, turnLeft=turnLeft,
                                  turnRight=turnRight, speedScale=0.7,
                                  turnScale=self.turnSpeedScale)
        else:
            self.walker.setInputs(forward=True, turnLeft=turnLeft,
                                  turnRight=turnRight, speedScale=0.75,
                                  turnScale=self.turnSpeedScale)
        self.walker.step(dt)
        return True

    def __resetLocalNavigation(self):
        self.localNavKey = None
        self.localNavTarget = None
        self.localNavBestDistance = float('inf')
        self.localNavLastProgressAt = 0.0
        self.localNavRecoveryCount = 0
        if self.recoveryOwner == 'local':
            self.recoveryStage = None
            self.recoveryOwner = None

    @staticmethod
    def __convergenceSpeedLimit(deltaH, distance, turnScale, speedScale):
        """Cap forward speed so the Toon's turning circle can reach the target.

        A pursuer holding heading error ``theta`` at range ``d`` has to turn
        inside a radius of ``d / (2 sin theta)`` to converge; the radius it can
        actually hold is ``v / omega``.  Solving for v gives the cap applied
        here.  It is inactive at range -- a target 30 units out never
        constrains a run -- and only bites over the last few feet, which is
        exactly where a Toon either arrives or starts orbiting.
        """
        sinTheta = abs(math.sin(math.radians(deltaH)))
        if sinTheta <= 0.02 or distance <= 0.0:
            return speedScale
        omega = math.radians(OTPGlobals.ToonRotateSpeed * turnScale)
        maxSpeed = omega * distance / (2.0 * sinTheta)
        cap = max(TURN_SPEED_FLOOR, maxSpeed / OTPGlobals.ToonForwardSpeed)
        return min(speedScale, cap)

    def __steeringInputs(self, dt, deltaH, distance, speedScale):
        """Turn a heading error into held inputs that actually converge.

        Returns ``(forward, turnLeft, turnRight, speedScale, turnScale)``.

        The old law scaled the turn rate by ``min(1, max(0.28, |deltaH| / 45))``
        -- damping the turn hardest when the heading error was *smallest*,
        which is the opposite of what closing on a target needs.  The 0.28
        floor left a running Toon turning at 20-28 deg/s, a turning circle 40
        to 60 units across, and over 90 units while sprinting.  Any target
        nearer than that circle was unreachable by construction: the Toon
        orbited it until the leg deadline expired.  That is what players were
        watching when bots "ran in slow circles for minutes", and it is why the
        live log is full of walks abandoned 1.5 units from their destination.

        The turn now runs at the Toon's own rate and *speed* gives way instead,
        which is also what a player does -- you come off the throttle to take a
        tight corner rather than turning lazily and sailing past the door.
        """
        # Capability first: the cap below asks what this Toon could turn at,
        # not what it happens to need this frame.
        turnScale = self.turnSpeedScale
        forward = abs(deltaH) <= self.turnInPlaceAngle
        if forward:
            # Ease off through a turn; full speed belongs to a Toon already
            # pointing where it is going.
            speedScale *= max(TURN_SPEED_FLOOR,
                              math.cos(math.radians(min(abs(deltaH), 90.0))))
            speedScale = self.__convergenceSpeedLimit(
                deltaH, distance, turnScale, speedScale)
        else:
            speedScale = 0.0

        # Never turn further in one frame than the error itself.  A district
        # hitch would otherwise swing the Toon past its heading and back again
        # on the next frame, which reads as a wobble on every correction.
        if dt > 0.0:
            turnScale = min(turnScale,
                            abs(deltaH) / (OTPGlobals.ToonRotateSpeed * dt))
        return (forward,
                deltaH > self.turnDeadZone,
                deltaH < -self.turnDeadZone,
                speedScale, turnScale)

    def __walkerStep(self, dt, target, arriveDistance=0.7, navKey='local',
                     steerTarget=None, passThrough=False):
        """Steer the active collision walker toward a local target.

        Returns WALK_MOVING, WALK_ARRIVED, or WALK_FAILED.  Local walks used to
        have no stuck detection at all, which could leave bots pushing into a
        counter, door frame, or occupied treasure until the activity timeout.

        ``steerTarget`` aims the Toon somewhere other than ``target`` for this
        frame -- used on streets to walk around a Cog rather than through it.
        Arrival and stuck detection deliberately keep measuring ``target``, so
        a swerve never reads as reaching the waypoint, and never resets the
        no-progress timer just because the Cog it is avoiding moved.

        ``passThrough`` marks ``target`` as a route waypoint rather than a real
        destination: when it cannot be reached the walker reports WALK_FAILED
        after a short stall so the caller corners straight to the next leg,
        instead of grinding the reverse/detour recovery that made bots shuffle
        in place next to a Cog for fifteen seconds a leg.
        """
        if self.walker is None:
            return WALK_FAILED
        self.__restoreJumpAnimIfLanded()
        pos = self.toon.getPos()
        dx = target[0] - pos[0]
        dy = target[1] - pos[1]
        distance = math.hypot(dx, dy)
        now = globalClock.getFrameTime()
        targetTuple = (float(target[0]), float(target[1]), float(target[2]))
        if (self.localNavKey != navKey or self.localNavTarget is None
                or math.hypot(targetTuple[0] - self.localNavTarget[0],
                              targetTuple[1] - self.localNavTarget[1]) > 2.0):
            self.localNavKey = navKey
            self.localNavTarget = targetTuple
            self.localNavBestDistance = distance
            self.localNavLastProgressAt = now
            self.localNavRecoveryCount = 0

        if distance <= arriveDistance:
            self.walker.setInputs()
            self.__resetLocalNavigation()
            if self.recoveryOwner == 'local':
                self.recoveryStage = None
                self.recoveryOwner = None
            return WALK_ARRIVED

        previousBest = self.localNavBestDistance
        if distance + NAV_PROGRESS_EPSILON < previousBest:
            self.localNavBestDistance = distance
            self.localNavLastProgressAt = now
            # Meaningful forward progress earns another recovery budget.
            if self.localNavRecoveryCount and distance < previousBest - 3.0:
                self.localNavRecoveryCount = 0

        if self.recoveryStage is not None and self.recoveryOwner == 'local':
            if self.__driveRecovery(now, dt):
                return WALK_MOVING

        steerX, steerY = dx, dy
        if steerTarget is not None:
            steerX = steerTarget[0] - pos[0]
            steerY = steerTarget[1] - pos[1]
            if math.hypot(steerX, steerY) <= 0.001:
                steerX, steerY = dx, dy
        # The convergence cap belongs to whatever point the Toon is pursuing
        # this frame, which is the swerve point while it is avoiding a Cog.
        # Measuring it against the real target instead would brake a bot for
        # a corner it is deliberately not taking yet.
        steerDistance = max(math.hypot(steerX, steerY), 0.001)
        desiredH = math.degrees(math.atan2(-steerX, steerY))
        currentH = self.toon.getH()
        desiredH = fitDestAngle2Src(currentH, desiredH)
        deltaH = desiredH - currentH

        # A Toon turning on the spot covers no ground, and the watchdog below
        # cannot tell that from one wedged against a wall.  Credit the pivot as
        # progress: a full reversal at the slowest personality's turn rate
        # takes about 2.5s, which is precisely the passThrough stall bound, so
        # without this a route leg that doubles back would fail on the turn.
        # The leg driver has always applied the same reasoning to progressPos.
        if abs(deltaH) > self.turnInPlaceAngle:
            self.localNavLastProgressAt = now

        stuckSeconds = (HUNT_LEG_STUCK_SECONDS if passThrough
                        else LOCAL_NAV_NO_PROGRESS_SECONDS)
        if now - self.localNavLastProgressAt >= stuckSeconds:
            if passThrough:
                # A route waypoint, not a destination: do not grind the
                # reverse/detour recovery.  Report the leg blocked and let the
                # caller corner straight to the next one -- the milling that
                # recovery produced, on every suit-graph point a Cog stood on,
                # is what read as a Toon running in circles.
                self.walker.setInputs()
                self.__resetLocalNavigation()
                return WALK_FAILED
            if self.localNavRecoveryCount >= LOCAL_NAV_MAX_RECOVERIES:
                self.walker.setInputs()
                self.log.info('NAV', '%s(%s) abandoned local walk "%s" after '
                              '%s recovery attempts (%.1f units away)' %
                              (self.toon.getName(), self.toon.doId, navKey,
                               self.localNavRecoveryCount, distance))
                self.__resetLocalNavigation()
                return WALK_FAILED
            self.__beginRecovery(now, owner='local')
            self.__driveRecovery(now, dt)
            return WALK_MOVING

        if distance < 3.5:
            speedScale = self.strollSpeedScale * max(0.58, distance / 3.5)
        else:
            speedScale = self.__movementSpeedScale(
                self.runSpeedScale, distance, allowSprint=distance >= 18.0)
        # A player crossing a playground does not walk one unbroken line: they
        # stop for a second to get their bearings, and they jump for no reason
        # at all.  Both are throttled and both keep the navigation watchdog
        # informed, so neither can read as a stuck Toon.
        if self.__wantsRoutePause(now, distance):
            self.localNavLastProgressAt = now
            self.walker.setInputs()
            self.walker.step(dt)
            return WALK_MOVING

        forward, turnLeft, turnRight, speedScale, turnScale = \
            self.__steeringInputs(dt, deltaH, steerDistance, speedScale)
        self.walker.setInputs(
            forward=forward, turnLeft=turnLeft, turnRight=turnRight,
            speedScale=speedScale, turnScale=turnScale)
        self.__maybeJump(now, distance, abs(deltaH), steerTarget)
        self.walker.step(dt)
        return WALK_MOVING

    def __wantsRoutePause(self, now, distance):
        """Whether to stand still for a beat in the middle of a walk.

        Returns True for every frame of the pause.  Callers own their own
        stuck detection and must hold those timers for the duration -- a
        deliberate two-second stop is indistinguishable from walking into a
        wall unless the watchdog is told, and would otherwise burn a recovery
        attempt or fail the leg outright.
        """
        if now < self.routePauseUntil:
            return True
        if distance < JUMP_MIN_DISTANCE:
            return False
        if self.state not in ('move', 'hunt'):
            return False
        if not self.nextRoutePauseAt:
            self.nextRoutePauseAt = now + random.uniform(
                *ROUTE_PAUSE_INTERVAL_SECONDS)
            return False
        if now < self.nextRoutePauseAt:
            return False
        self.nextRoutePauseAt = now + random.uniform(
            *ROUTE_PAUSE_INTERVAL_SECONDS)
        if random.random() >= ROUTE_PAUSE_CHANCE:
            return False
        self.routePauseUntil = now + random.uniform(*ROUTE_PAUSE_SECONDS)
        return True

    def __restoreJumpAnimIfLanded(self):
        """Put a landed Toon back into locomotion.

        The 'jump' anim state is one-shot: the client plays it and then holds
        the last frame, so a Toon that is not explicitly returned to Happy
        slides along frozen mid-hop.
        """
        if (self.walker is not None and not self.walker.jumping
                and getattr(self.toon, 'animName', None) == 'jump'):
            self.__resumeLocomotion()

    def __maybeJump(self, now, distance, headingError, steerTarget):
        """Occasionally hop while running, the way players constantly do.

        Only fires with clear road ahead: not on a final approach, not while
        turning hard, and not while steering around a Cog.  A hop that lands
        the Toon short of a door or inside a Cog looks like a physics bug
        rather than like somebody playing.
        """
        if self.walker is None or self.walker.jumping:
            return
        if not getattr(self.manager, 'wantBotJumping', True):
            return
        if distance < JUMP_MIN_DISTANCE or steerTarget is not None:
            return
        if headingError > 20.0:
            return
        if self.state not in ('move', 'hunt', 'companion', 'helpRun'):
            return
        if not self.nextJumpAt:
            self.nextJumpAt = now + random.uniform(*JUMP_INTERVAL_SECONDS)
            return
        if now < self.nextJumpAt:
            return
        self.nextJumpAt = now + random.uniform(*JUMP_INTERVAL_SECONDS)
        # Energetic Toons bounce along; placid ones mostly just run.
        chance = JUMP_CHANCE * max(0.45, min(1.5, self.personality['energy']))
        if random.random() >= chance:
            return
        if self.walker.beginJump():
            self.toon.b_setAnimState('jump', 1.0)

    def __streetStep(self, dt, target, navKey='street',
                     arriveDistance=STREET_LEG_ARRIVE_DISTANCE,
                     avoidCogs=True, passThrough=False):
        """One collision-resolved running step along a street route.

        Returns WALK_MOVING, WALK_ARRIVED, or WALK_FAILED.  There is no
        collision-free path any more: without a walker the bot does not move at
        all, because a Toon that cannot be stopped by a wall is not walking the
        street the way a player does.  Callers treat WALK_FAILED as "this
        street is not walkable for me" and pick something else to do.

        ``passThrough`` marks ``target`` as a route waypoint (see __walkerStep):
        a blocked one fails fast so the caller corners to the next leg instead
        of grinding recovery in place.
        """
        if self.walker is None:
            return WALK_FAILED
        steerTarget = self.__avoidStreetCogs(target) if avoidCogs else None
        if steerTarget is target:
            # __avoidStreetCogs hands the target straight back when no Cog is
            # close enough to steer around.
            steerTarget = None
        return self.__walkerStep(dt, target, arriveDistance=arriveDistance,
                                 navKey=navKey, steerTarget=steerTarget,
                                 passThrough=passThrough)

    def __rebuildWalkerForZone(self, recoverSpawn=False):
        """Ensure the walker matches the zone the bot is standing in.

        A walker belongs to one collision scene.  Crossing between visgroup
        zones of the same street keeps that scene (they share a branch world),
        so the common case costs nothing and the bot never breaks stride.
        Changing branch, hood, or entering an interior does need a new walker.
        """
        zoneId = self.toon.zoneId
        if self.walker is not None and zoneId == self.walkerZoneId:
            # The overwhelmingly common case, hit once per bot per frame:
            # same zone, live walker, nothing to resolve.
            return True
        zoneConfig = self.manager.zoneConfigFor(zoneId)
        if zoneConfig is None:
            zoneConfig = self.zoneConfig
        wanted = collisionZoneFor(zoneId, zoneConfig)
        if self.walker is not None:
            if self.walkerCollisionZone == wanted:
                # Crossed into another visgroup zone of the same street: the
                # branch world already covers it, so keep running.
                self.walkerZoneId = zoneId
                return True
            self.walker.destroy()
            self.walker = None
        self.walkerCollisionZone = None
        if not self.__tryCreateWalker(zoneConfig=zoneConfig,
                                      recoverSpawn=recoverSpawn):
            self.walkerZoneId = None
            return False
        return True

    # ------------------------------------------------------------------ #
    # Playground fishing

    def __fishTankFull(self):
        tank = getattr(self.toon, 'fishTank', None)
        if tank is None:
            return False
        try:
            return len(tank) >= self.toon.getMaxFishTank()
        except Exception:
            return False

    def __setFishingStage(self, stage, delay=0.0):
        self.fishingStage = stage
        self.fishingUntil = globalClock.getFrameTime() + delay

    def __fishingTaskUnfinished(self):
        """Whether a toontask still wants something out of this pond.

        The pond area, not the Toon's hood, is what the quest's own location
        test uses -- so this asks about the water the bot is actually standing
        beside rather than where it happens to live.
        """
        try:
            spec = BotQuests.fishingTaskSpec(self.toon)
        except Exception:
            return False
        if not spec or spec.get('complete'):
            return False
        location = spec.get('location', 1)
        if location == 1:       # Quests.Anywhere
            return True
        try:
            return (ZoneUtil.getCanonicalHoodId(location) ==
                    ZoneUtil.getCanonicalHoodId(self.toon.zoneId))
        except Exception:
            return False

    def __beginFishing(self, poiName):
        poi = self.pois.get(poiName, {})
        if (poi.get('kind') != 'fishing'
                or not getattr(self.manager, 'wantFishing', False)):
            return False

        self.state = 'fishing'
        self.fishingForTask = self.__fishingTaskUnfinished()
        if self.fishingForTask:
            limit = FISHING_TASK_DURATION_LIMIT
            casts = random.randint(*FISHING_TASK_CASTS_PER_VISIT)
        else:
            limit = FISHING_DURATION_LIMIT
            casts = random.randint(*FISHING_CASTS_PER_VISIT)
        self.fishingDeadline = globalClock.getFrameTime() + limit
        self.fishingCastsLeft = casts
        self.fishingBusyRetries = 0

        if self.__fishTankFull():
            self.__prepareFishermanSale()
            return True

        spot = self.tripFishingSpot
        self.tripFishingSpot = None
        if (spot is None or spot.isDeleted()
                or spot.getOccupied() not in (0, self.toon.doId)):
            pos = self.toon.getPos()
            spot = self.manager.findAvailableFishingSpot(
                self.toon, (pos[0], pos[1], pos[2]))
        if spot is None:
            self.log.info('FISH', '%s(%s) found every fishing spot busy' %
                          (self.toon.getName(), self.toon.doId))
            self.__endFishing()
            return True

        # The client-side EnterMovie performs this same last step and snaps the
        # avatar onto the dock origin.  Keep the authoritative transform in
        # sync so smoothing does not pull the toon back when it leaves.
        posHpr = spot.getPosHpr()
        self.toon.setPosHpr(*posHpr)
        if self.walker is not None:
            self.walker.destroy()
            self.walker = None
        if not spot.requestEnterForAvatar(self.toon.doId):
            self.__endFishing()
            return True

        self.fishingSpot = spot
        self.__setFishingStage('ready', FISHING_ENTER_SECONDS)
        self.log.info('FISH', '%s(%s) started fishing at spot %s' %
                      (self.toon.getName(), self.toon.doId, spot.doId))
        return True

    def __startFishingCast(self):
        spot = self.fishingSpot
        if (spot is None or spot.isDeleted()
                or spot.getOccupied() != self.toon.doId
                or self.__fishTankFull()):
            self.__leaveFishingSpot(self.__fishTankFull())
            return
        power = random.uniform(0.55, 1.0)
        heading = random.uniform(-18.0, 18.0)
        if not spot.castForAvatar(self.toon.doId, power, heading):
            self.__leaveFishingSpot(False)
            return
        self.fishingCastsLeft -= 1
        self.__setFishingStage('catch', random.uniform(*FISHING_BITE_SECONDS))

    def __leaveFishingSpot(self, sellFullBucket):
        spot = self.fishingSpot
        if (spot is not None and not spot.isDeleted()
                and spot.getOccupied() == self.toon.doId):
            spot.requestExitForAvatar(self.toon.doId)
        self.__setFishingStage('exitToSell' if sellFullBucket else 'exitDone',
                               FISHING_EXIT_SECONDS)

    def __prepareFishermanSale(self):
        fisherman = self.fishingFisherman
        if (fisherman is None or fisherman.isDeleted()
                or fisherman.zoneId != self.toon.zoneId):
            fisherman = self.manager.findPlaygroundFisherman(self.toon)
        self.fishingFisherman = fisherman
        if fisherman is None:
            self.__sellBucketWithoutFisherman()
            return
        if self.walker is None and not self.__tryCreateWalker():
            self.__sellBucketWithoutFisherman()
            return
        pos = fisherman.getPos()
        self.fishingFishermanSpot = self.__localToWorld(
            (pos[0], pos[1], pos[2]), fisherman.getH(), 0.0, 3.0)
        self.fishingFishermanFaceH = fisherman.getH() + 180.0
        self.__setFishingStage('saleWalk')

    def __sellBucketWithoutFisherman(self):
        manager = getattr(self.manager.air, 'fishManager', None)
        if manager is not None:
            before = len(self.toon.fishTank)
            manager.creditFishTank(self.toon)
            self.log.info('FISH', '%s(%s) sold %s fish (fisherman fallback)' %
                          (self.toon.getName(), self.toon.doId, before))
        self.__setFishingStage('saleFinish', FISHERMAN_FINISH_SECONDS)

    def __tryStartFishermanMovie(self):
        fisherman = self.fishingFisherman
        if fisherman is None or fisherman.isDeleted():
            self.__sellBucketWithoutFisherman()
            return
        if fisherman.isBusy():
            self.fishingBusyRetries += 1
            if self.fishingBusyRetries > FISHERMAN_BUSY_RETRIES:
                self.__sellBucketWithoutFisherman()
            else:
                self.__setFishingStage('saleRetry', NPC_BUSY_RETRY_SECONDS)
            return
        if not fisherman.avatarEnterForAvatar(self.toon.doId):
            self.__setFishingStage('saleRetry', NPC_BUSY_RETRY_SECONDS)
            return
        self.toon.setH(self.fishingFishermanFaceH)
        self.__setFishingStage('saleComplete', FISHERMAN_INTRO_SECONDS)

    def __thinkFishing(self, now):
        if now > self.fishingDeadline:
            self.log.warning('FISH', '%s(%s) fishing took too long; leaving' %
                             (self.toon.getName(), self.toon.doId))
            self.__abortFishing()
            return
        if now < self.fishingUntil:
            return

        stage = self.fishingStage
        if stage in ('ready', 'betweenCasts'):
            self.__startFishingCast()
        elif stage == 'catch':
            spot = self.fishingSpot
            if (spot is None or spot.isDeleted()
                    or not spot.catchForAvatar(self.toon.doId)):
                self.__leaveFishingSpot(False)
            else:
                self.__setFishingStage('afterCatch', FISHING_REEL_SECONDS)
        elif stage == 'afterCatch':
            if self.__fishTankFull():
                self.__leaveFishingSpot(True)
            elif self.fishingForTask and not self.__fishingTaskUnfinished():
                # Got what the toontask wanted; a player packs up and goes to
                # hand it in rather than carrying on out of habit.
                self.fishingForTask = False
                self.log.info('FISH', '%s(%s) finished its fishing toontask' %
                              (self.toon.getName(), self.toon.doId))
                self.__leaveFishingSpot(False)
            elif self.fishingCastsLeft > 0 and self.toon.getMoney() > 0:
                self.__setFishingStage(
                    'betweenCasts', random.uniform(*FISHING_BETWEEN_CASTS))
            else:
                self.__leaveFishingSpot(False)
        elif stage == 'exitDone':
            self.__endFishing()
        elif stage == 'exitToSell':
            self.fishingSpot = None
            self.__prepareFishermanSale()
        elif stage == 'saleWalk':
            dt = max(globalClock.getDt(), 0.0)
            walk = self.__walkerStep(
                dt, self.fishingFishermanSpot, 0.8, 'fisherman')
            if walk == WALK_ARRIVED:
                self.__tryStartFishermanMovie()
            elif walk == WALK_FAILED:
                self.log.info('FISH', '%s(%s) could not reach the fisherman; '
                              'selling safely and ending the visit' %
                              (self.toon.getName(), self.toon.doId))
                self.__sellBucketWithoutFisherman()
        elif stage == 'saleRetry':
            self.__tryStartFishermanMovie()
        elif stage == 'saleComplete':
            fisherman = self.fishingFisherman
            if (fisherman is None or fisherman.isDeleted()
                    or not fisherman.completeSaleForAvatar(self.toon.doId, 1)):
                self.__sellBucketWithoutFisherman()
            else:
                self.log.info('FISH', '%s(%s) sold its full fish bucket' %
                              (self.toon.getName(), self.toon.doId))
                self.__setFishingStage('saleFinish',
                                       FISHERMAN_FINISH_SECONDS)
        elif stage == 'saleFinish':
            self.__endFishing()
        else:
            self.__abortFishing()

    def __releaseFishingActivity(self):
        spot = self.fishingSpot
        self.fishingSpot = None
        self.tripFishingSpot = None
        if (spot is not None and not spot.isDeleted()
                and spot.getOccupied() == self.toon.doId):
            try:
                spot.requestExitForAvatar(self.toon.doId)
            except Exception:
                pass
        fisherman = self.fishingFisherman
        self.fishingFisherman = None
        if (fisherman is not None and not fisherman.isDeleted()
                and getattr(fisherman, 'busy', 0) == self.toon.doId):
            try:
                taskMgr.remove(fisherman.uniqueName('clearMovie'))
                fisherman.sendClearMovie(None)
            except Exception:
                pass
        self.fishingStage = None
        self.fishingFishermanSpot = None

    def __endFishing(self):
        self.__releaseFishingActivity()
        self.__resumeLocomotion()
        if self.walker is None and not self.__tryCreateWalker():
            self.state = 'waitingForWorld'
            self.worldRetryAt = globalClock.getFrameTime() + WORLD_RETRY_PERIOD
            return
        self.__enterIdle(visiting=True)

    def __abortFishing(self):
        self.__releaseFishingActivity()
        self.__resumeLocomotion()
        if self.walker is None and not self.__tryCreateWalker():
            self.state = 'waitingForWorld'
            self.worldRetryAt = globalClock.getFrameTime() + WORLD_RETRY_PERIOD
            return
        self.__enterIdle()

    # ------------------------------------------------------------------ #
    # Trolley rides
    #
    # The brain's share of a ride is small: walk to the platform, take a seat
    # through the real boarding request, and sit still while the car fills.
    # From the moment the trolley leaves, toontown.bots.BotMinigames owns the
    # Toon -- it moves it into the minigame zone, answers the game protocol
    # and plays -- and hands it back here through leftMinigame().

    def __trolleyTaskUnfinished(self):
        """Whether a 'ride the trolley' toontask is still waiting on a ride."""
        try:
            return BotQuests.trolleyTaskUnfinished(self.toon)
        except Exception:
            return False

    def __beginTrolley(self, poiName):
        """Board the trolley at ``poiName``.  False if it did not work out."""
        poi = self.pois.get(poiName, {})
        if (poi.get('kind') != 'trolley'
                or not getattr(self.manager, 'wantBotTrolley', False)):
            return False
        trolley = self.manager.findTrolley(self.toon)
        if trolley is None or not self.manager.boardTrolley(self, trolley):
            # A full car or one already pulling out is an ordinary miss, not a
            # broken POI: try again the next time this errand comes up.
            return False

        self.state = 'trolley'
        self.trolleyStage = 'waiting'
        self.trolleyId = trolley.doId
        self.trolleyUntil = globalClock.getFrameTime() + TROLLEY_WAIT_LIMIT
        self.trolleyReturnZone = self.toon.zoneId
        self.trolleyReturnPos = poi.get('pos')
        # The watching clients park the Toon on the bench themselves and stop
        # smoothing it, so nothing here may keep sending positions.
        if self.walker is not None:
            self.walker.destroy()
            self.walker = None
        return True

    def __thinkTrolley(self, now):
        if self.trolleyStage == 'minigame':
            if now >= self.trolleyUntil:
                self.log.warning('TROLLEY', '%s(%s) was still in a minigame '
                                 'zone after %.0f seconds; going home' %
                                 (self.toon.getName(), self.toon.doId,
                                  TROLLEY_RIDE_LIMIT))
                self.leftMinigame()
            return

        trolley = self.manager.air.doId2do.get(self.trolleyId)
        if (trolley is None or trolley.isDeleted()
                or trolley.findAvatar(self.toon.doId) is None):
            # Bumped off the bench (or the car left without us, which the
            # minigame hook would already have caught): back to the playground.
            self.__endTrolley()
            return
        if now >= self.trolleyUntil:
            self.log.info('TROLLEY', '%s(%s) gave up waiting for the trolley '
                          'to leave' % (self.toon.getName(), self.toon.doId))
            self.manager.leaveTrolley(self, trolley)
            self.__endTrolley()

    def enteredMinigame(self, zoneId):
        """BotMinigames has moved this Toon into a minigame zone."""
        self.state = 'trolley'
        self.trolleyStage = 'minigame'
        self.trolleyUntil = globalClock.getFrameTime() + TROLLEY_RIDE_LIMIT
        if not self.trolleyReturnZone:
            self.trolleyReturnZone = self.__nearestPlaygroundZone()
        if self.walker is not None:
            self.walker.destroy()
            self.walker = None
        self.__clearRoute()
        self.log.info('TROLLEY', '%s(%s) is playing a trolley minigame in '
                      'zone %s' % (self.toon.getName(), self.toon.doId,
                                   zoneId))

    def leftMinigame(self):
        """The minigame and its results screen are done; go back outside."""
        if self.trolleyStage is None and self.state != 'trolley':
            return
        self.__returnToTrolleyStop()
        self.__endTrolley()

    def __returnToTrolleyStop(self):
        """Put the Toon back beside the station it boarded from."""
        zone = self.trolleyReturnZone or self.__nearestPlaygroundZone()
        pos = self.trolleyReturnPos
        if pos is None:
            zoneConfig = self.manager.zoneConfigFor(zone) or {}
            nodes = zoneConfig.get('nodes') or [(0.0, 0.0, 0.0)]
            pos = random.choice(nodes)
        # Real clients come back out beside the trolley station; spread the
        # car's worth of Toons so they do not arrive inside one another.
        angle = random.uniform(0.0, 2.0 * math.pi)
        spread = random.uniform(2.0, 7.0)
        self.__relocate(zone,
                        (pos[0] + math.cos(angle) * spread,
                         pos[1] + math.sin(angle) * spread,
                         pos[2]),
                        random.uniform(0.0, 360.0))

    def __endTrolley(self):
        # A ride can also end badly -- a game torn down before its results
        # screen, a seat lost while the car was already gone -- and there is
        # nothing to walk back from a minigame zone, so make sure the Toon is
        # standing in a real playground before it starts making decisions.
        if self.trolleyReturnZone and self.toon.zoneId != self.trolleyReturnZone:
            self.__returnToTrolleyStop()
        self.trolleyStage = None
        self.trolleyId = 0
        self.trolleyUntil = 0.0
        self.trolleyReturnPos = None
        self.trolleyReturnZone = 0
        self.__resumeLocomotion()
        if not self.__rebuildWalkerForZone(recoverSpawn=True):
            self.state = 'waitingForWorld'
            self.worldRetryAt = globalClock.getFrameTime() + WORLD_RETRY_PERIOD
            return
        self.__enterIdle(visiting=True)

    # ------------------------------------------------------------------ #
    # Building visits (Toon HQ / gag shop)
    #
    # A visit reuses the real DistributedDoorAI machinery so every watching
    # client plays the same queue-up / door-swing / slide-through animations
    # it plays for players, then relocates the toon into the building's
    # interior zone, loads the interior's real floor/wall/counter collision,
    # walks it to an NPC, runs the real quest-manager or restock interaction,
    # and walks back out through the doors.

    def __poiIsVisitable(self, poiName):
        poi = self.pois.get(poiName)
        if not poi:
            return False
        return self.manager.visitDoorApproach(self.toon, poi) is not None

    def __beginVisit(self, poiName):
        # Playground-only bots may stroll up to a landmark, but do not vanish
        # into its interior.  Player-recruited behavior has its own explicit
        # travel/heal paths and is unaffected by this idle-world restriction.
        if (getattr(self.manager, 'playgroundOnly', False)
                and not self.companionPlayerId):
            return False
        poi = self.pois.get(poiName) or {}
        info = self.manager.resolveBuildingVisit(self.toon, poi)
        if not info:
            return False
        doors = info['zoneCfg'].get('doors', {})
        intDoorCfgs = info['interiorCfg'].get('doors', {})
        if not doors or not intDoorCfgs:
            return False
        pos = self.toon.getPos()
        doorIndex = min(doors, key=lambda idx: math.hypot(
            doors[idx]['pos'][0] - pos[0], doors[idx]['pos'][1] - pos[1]))
        extDoor = info['extDoors'].get(doorIndex)
        intDoor = info['intDoors'].get(doorIndex)
        intDoorCfg = intDoorCfgs.get(doorIndex)
        if intDoorCfg is None:
            intDoorCfg = intDoorCfgs[sorted(intDoorCfgs)[0]]
        if extDoor is None or intDoor is None:
            return False
        if extDoor.isDeleted() or intDoor.isDeleted():
            return False
        candidates = self.__visitNpcCandidates(info, intDoorCfg)
        if not candidates:
            return False
        npc, npcSpot, npcFaceH = candidates[0]

        self.visitKind = info['kind']
        self.visitInteriorZone = info['interiorZone']
        self.visitExtDoor = extDoor
        self.visitIntDoor = intDoor
        self.visitExtDoorCfg = doors[doorIndex]
        self.visitIntDoorCfg = intDoorCfg
        self.visitInteriorCfg = info['interiorCfg']
        self.visitNpc = npc
        self.visitNpcSpot = npcSpot
        self.visitNpcFaceH = npcFaceH
        self.visitNpcQueue = candidates[1:]
        self.visitDoorReturnSpot = self.__doorPoint(intDoorCfg, -1.5, -4.0)
        self.visitReturnZone = self.toon.zoneId
        self.visitBusyRetries = 0
        try:
            rewardTier, rewardHistory = self.toon.getRewardHistory()
            offerKey = (rewardTier, tuple(rewardHistory),
                        len(getattr(self.toon, 'quests', ()) or ()))
        except Exception:
            offerKey = None
        if offerKey != self.questOfferKey:
            self.questOfferKey = offerKey
            self.questOfferExcludeIds = []
        self.visitQuestExcludeIds = list(self.questOfferExcludeIds)
        self.visitQuestRerolls = 0
        self.visitDeadline = globalClock.getFrameTime() + VISIT_DURATION_LIMIT

        # No collision walking from here on; the doors and interiors are
        # driven by animation timing and straight ghost-walk legs.
        if self.walker is not None:
            self.walker.destroy()
            self.walker = None

        doorPos = self.visitExtDoorCfg['pos']
        self.toon.setH(math.degrees(math.atan2(-(doorPos[0] - pos[0]),
                                               doorPos[1] - pos[1])))
        extDoor.enqueueAvatarIdEnter(self.toon.doId)
        self.state = 'visit'
        self.__setVisitStage('goInside', DOOR_TRANSIT_SECONDS)
        visitLabel = {'hq': 'Toon HQ', 'gag_shop': 'gag shop',
                      'toon_shop': 'ToonTask shop'}.get(
                          self.visitKind, 'Toon building')
        self.log.info('VISIT', '%s(%s) is entering the %s' %
                      (self.toon.getName(), self.toon.doId, visitLabel))
        return True

    # An interior is not one open room.  Toon HQ is two counter blocks set back
    # to back, and the block between them is solid collision: a bot that comes
    # in the south door and picks a north counter presses into that block for
    # its entire visit -- which every client sees as a Toon walking on the spot
    # -- and never reaches an officer to talk to at all.  Counters within this
    # much of the nearest one count as being on the bot's own side of the room.
    VISIT_NPC_SIDE_MARGIN = 8.0

    def __visitNpcCandidates(self, info, intDoorCfg):
        """Ordered ``[(npc, spot, faceH), ...]``, nearest usable counter first.

        Ranked by distance from the door the bot is actually walking in
        through, so it uses the counter on its own side the way a player would.
        A task that names a particular officer only wins among counters on that
        same side -- any HQ officer satisfies a ToonHQ quest, so reaching one
        matters far more than reaching a specific one.
        """
        npcCfgs = info['interiorCfg'].get('npcs', {})
        entry = self.__doorPoint(intDoorCfg, -1.5, -3.0)

        targetNpcId = info.get('targetNpcId')
        if targetNpcId is None:
            try:
                hoodZone = self.homeZone or self.toon.zoneId
                targetNpcId = BotQuests.npcIdForToonTask(
                    self.toon, hoodZone, self.pois, poiName=self.tripPoiName)
            except Exception:
                targetNpcId = None

        entries = []
        for npc in info['npcs']:
            cfg = npcCfgs.get(str(getattr(npc, 'posIndex', 0)))
            if cfg is None:
                continue
            distance = math.hypot(cfg['pos'][0] - entry[0],
                                  cfg['pos'][1] - entry[1])
            # Stop on the customer side of the physical counter collision.
            # The old 3-unit offset put the desired avatar center inside the
            # counter; a real 1.4-radius toon stands farther back from the NPC.
            spot = self.__localToWorld(cfg['pos'], cfg['hpr'][0], 0.0, 5.5)
            entries.append((distance, npc, spot, cfg['hpr'][0] + 180.0))
        if not entries:
            return []

        nearest = min(entry[0] for entry in entries)
        cutoff = nearest + self.VISIT_NPC_SIDE_MARGIN

        def rank(item):
            distance, npc, _spot, _faceH = item
            onThisSide = 0 if distance <= cutoff else 1
            isTarget = 0 if (targetNpcId is not None and
                             getattr(npc, 'getNpcId', lambda: None)()
                             == targetNpcId) else 1
            return (onThisSide, isTarget, distance)

        entries.sort(key=rank)
        return [(npc, spot, faceH) for _distance, npc, spot, faceH in entries]

    @staticmethod
    def __localToWorld(pos, headingDeg, lx, ly):
        h = math.radians(headingDeg)
        return (pos[0] + lx * math.cos(h) - ly * math.sin(h),
                pos[1] + lx * math.sin(h) + ly * math.cos(h),
                pos[2])

    def __doorPoint(self, doorCfg, lx, ly):
        """World point at a door-frame-local offset (-Y is the approach side)."""
        return self.__localToWorld(doorCfg['pos'], doorCfg['hpr'][0], lx, ly)

    def __setVisitStage(self, stage, delay=0.0):
        self.visitStage = stage
        self.visitUntil = globalClock.getFrameTime() + delay

    def __relocate(self, zoneId, pos, h):
        toon = self.toon
        toon.setPosHpr(pos[0], pos[1], pos[2], h, 0.0, 0.0)
        toon.b_setLocation(toon.parentId, zoneId)
        # Location changes do not move the AI-side NodePath between AIZoneData
        # scene roots.  Re-applying SPRender binds the Toon to this zone's
        # parent manager, which is required for its floor collider to see the
        # newly loaded interior/street collision geometry.
        toon.b_setParent(OTPGlobals.SPRender)
        try:
            # Snap clients in the new zone to the fresh position instead of
            # letting smoothing lerp the toon across the room.
            toon.b_clearSmoothing()
            toon.sendCurrentPosition()
        except Exception:
            pass

    def __movementSpeedScale(self, baseScale, distance, allowSprint=True):
        """Return a run/sprint scale while maintaining real stamina timing."""
        now = globalClock.getFrameTime()
        elapsed = max(0.0, now - self.sprintLastUpdate)
        self.sprintLastUpdate = now
        # A battle, dialogue, elevator, or long idle can suspend movement for
        # several seconds.  Treat that gap as recovery rather than draining an
        # old sprint burst the instant the Toon starts moving again.
        if elapsed > 0.5 and self.sprintActive:
            self.sprintActive = False
            self.sprintBurstUntil = 0.0

        if self.sprintActive:
            self.sprintStamina = max(0.0, self.sprintStamina - elapsed)
            if self.sprintStamina <= 0.0:
                self.sprintActive = False
                self.sprintExhausted = True
                self.sprintBurstUntil = 0.0
        elif self.sprintStamina < self.sprintStaminaMax:
            refillDuration = max(float(OTPGlobals.ToonSprintRefillDuration), 0.001)
            refillRate = self.sprintStaminaMax / refillDuration
            self.sprintStamina = min(
                self.sprintStaminaMax,
                self.sprintStamina + elapsed * refillRate)
            if (self.sprintExhausted and self.sprintStamina >=
                    self.sprintStaminaMax * SPRINT_RESTART_RATIO):
                self.sprintExhausted = False

        canSprint = (allowSprint and distance >= SPRINT_MIN_DISTANCE and
                     not self.sprintExhausted and
                     self.sprintStamina >= SPRINT_MIN_START_STAMINA)
        if not canSprint:
            self.sprintActive = False
            self.sprintBurstUntil = 0.0
        elif self.sprintActive:
            if now >= self.sprintBurstUntil:
                self.sprintActive = False
                self.sprintDecisionAt = now + random.uniform(1.25, 3.5)
        elif now >= self.sprintDecisionAt:
            # Most long runs use sprint, but staggered decisions keep a crowd
            # from accelerating in lockstep.
            if random.random() < self.personality['sprintChance']:
                self.sprintActive = True
                burst = random.uniform(*SPRINT_BURST_SECONDS)
                burst *= max(0.75, min(1.25, self.personality['energy']))
                self.sprintBurstUntil = now + min(
                    self.sprintStamina, burst)
            else:
                self.sprintDecisionAt = now + random.uniform(1.0, 2.5)

        if self.sprintActive:
            return baseScale * OTPGlobals.ToonSprintSpeedMultiplier
        return baseScale

    def __offsetStreetRoute(self, route, fromPos=None):
        """Move intermediate suit-graph legs into a parallel Toon lane."""
        if not route or len(route) < 2:
            return route
        start = tuple(fromPos or self.toon.getPos())
        points = [start] + [tuple(leg[1]) for leg in route]
        shifted = []
        lastIndex = len(route) - 1
        for index, (zoneId, point) in enumerate(route):
            # Keep the exact final interaction/battle/elevator point. Earlier
            # legs get a stable side lane, fading near the destination.
            if index == lastIndex:
                shifted.append((zoneId, point))
                continue
            previous = points[index]
            following = points[min(index + 2, len(points) - 1)]
            tx = following[0] - previous[0]
            ty = following[1] - previous[1]
            length = math.hypot(tx, ty)
            if length < 0.001:
                shifted.append((zoneId, point))
                continue
            fade = 1.0 if index < lastIndex - 1 else 0.55
            offset = STREET_LANE_OFFSET * self.streetLaneSign * fade
            px = -ty / length
            py = tx / length
            shifted.append((zoneId, (point[0] + px * offset,
                                     point[1] + py * offset,
                                     point[2])))
        return shifted

    def __streetObstacles(self, planner):
        """Everything on this street a Toon should walk around.

        Cogs it is not currently hunting, plus every active battle it is not
        part of.  Battles were missing entirely, which is why bots walked
        straight through other Toons' fights.
        """
        obstacles = []
        for suit in list(getattr(planner, 'suitList', ())):
            if suit is None or suit is self.huntSuit:
                continue
            try:
                if suit.isDeleted() or suit.getHP() <= 0:
                    continue
            except Exception:
                continue
            # Never suit.getPos(): the AI leaves a Cog's NodePath at the origin
            # for its whole life, so that reads (0, 0, 0) for every Cog on the
            # street.  See BotSuitObstacles.
            suitPos = suitWorldPos(suit)
            if suitPos is None:
                continue
            obstacles.append((suitPos[0], suitPos[1],
                              STREET_COG_AVOID_RADIUS,
                              STREET_COG_HARD_RADIUS))

        # Active battles.  A bot inside the battle, or on its way to join that
        # exact battle, must not be pushed away from it -- so the battle it is
        # currently fighting AND the one it is running to join (helpRunBattleId,
        # set for both a reserved helper and a spontaneous friendly join) are
        # both exempt.  Steering a joiner away from its target is what left it
        # orbiting the fight it was trying to reach.
        try:
            myBattleId = int(self.toon.getBattleId() or 0)
        except Exception:
            myBattleId = 0
        joinBattleId = int(getattr(self, 'helpRunBattleId', 0) or 0)
        battleMgr = getattr(planner, 'battleMgr', None)
        for battle in list(
                getattr(battleMgr, 'cellId2battle', {}).values() or ()):
            try:
                battleId = int(getattr(battle, 'doId', 0))
                if battleId == myBattleId or battleId == joinBattleId:
                    continue
                if battle.isDeleted():
                    continue
                battlePos = battle.pos
            except Exception:
                continue
            obstacles.append((battlePos[0], battlePos[1],
                              STREET_BATTLE_AVOID_RADIUS,
                              STREET_BATTLE_HARD_RADIUS))
        return obstacles

    def __avoidStreetCogs(self, target):
        """Steer around nearby Cogs and battles without ever blocking arrival.

        Returns ``target`` itself (identity, which the caller checks) when
        there is nothing to steer around.
        """
        try:
            if ZoneUtil.getWhereName(self.toon.zoneId, 1) != 'street':
                return target
            branch = ZoneUtil.getBranchZone(self.toon.zoneId)
            planner = self.manager.air.suitPlanners.get(branch)
        except Exception:
            return target
        if planner is None:
            return target

        pos = self.toon.getPos()
        tx = target[0] - pos[0]
        ty = target[1] - pos[1]
        targetDistance = math.hypot(tx, ty)
        if targetDistance < 0.001:
            return target
        fx = tx / targetDistance
        fy = ty / targetDistance
        sideX = -fy * self.streetLaneSign
        sideY = fx * self.streetLaneSign
        avoidX = 0.0
        avoidY = 0.0

        for obsX, obsY, avoidRadius, hardRadius in self.__streetObstacles(
                planner):
            awayX = pos[0] - obsX
            awayY = pos[1] - obsY
            distance = math.hypot(awayX, awayY)
            if distance <= 0.001 or distance >= avoidRadius:
                continue
            toward = (obsX - pos[0]) * fx + (obsY - pos[1]) * fy
            lateral = abs((obsX - pos[0]) * (-fy) + (obsY - pos[1]) * fx)
            if toward < -2.0 or toward > avoidRadius + 4.0:
                continue
            strength = (avoidRadius - distance) / avoidRadius
            avoidX += (awayX / distance) * strength * 7.0
            avoidY += (awayY / distance) * strength * 7.0
            if lateral < hardRadius:
                # A deterministic pass side prevents left/right oscillation as
                # the obstacle and the Toon both advance.
                extra = ((hardRadius - lateral) / hardRadius) * 7.5
                avoidX += sideX * extra
                avoidY += sideY * extra

        if not avoidX and not avoidY:
            self.avoidSince = 0.0
            return target

        now = globalClock.getFrameTime()
        if not self.avoidSince:
            self.avoidSince = now

        # Rule 1: never steer harder than the room left before the target, so
        # the last stretch of every leg always closes.
        headroom = max(0.0, targetDistance - STREET_LEG_ARRIVE_DISTANCE * 2.0)
        allowance = min(9.0, headroom * 0.55)

        # Rule 2: an obstacle parked on the destination itself would otherwise
        # hold the Toon off forever.  After a few seconds of fruitless shoving,
        # release the steering and let it walk up to where it is going.
        shoving = now - self.avoidSince
        if shoving > STREET_AVOID_PATIENCE:
            fade = 1.0 - (shoving - STREET_AVOID_PATIENCE) / STREET_AVOID_RELEASE
            allowance *= max(0.0, fade)

        if allowance <= 0.01:
            return target
        magnitude = math.hypot(avoidX, avoidY)
        if magnitude > allowance:
            avoidX *= allowance / magnitude
            avoidY *= allowance / magnitude
        return (target[0] + avoidX, target[1] + avoidY, target[2])

    def __estateStep(self, dt, target, allowSprint=True):
        """One collision-free running step, for the estate and nowhere else.

        Every place a player can watch a bot work -- playgrounds, streets,
        shop and building interiors -- now moves under the real collision
        walker, so a wall stops a bot there exactly as it stops a Toon.

        The estate is the one zone with no collision scene to walk in.  Its
        geometry is assembled per owner (houses, gardens, and furniture placed
        from the owner's own data) rather than coming from a single .dna file
        the AI can load the way it loads a street, so there is nothing for
        BotCollisionWorld to build a world from.  Giving estates real collision
        means building that scene from the estate's live contents first; until
        then a bot healing at its own estate walks this way, and this is the
        only caller.
        """
        pos = self.toon.getPos()
        dx = target[0] - pos[0]
        dy = target[1] - pos[1]
        dz = target[2] - pos[2]
        dist = math.hypot(dx, dy)
        originalDistance = dist
        speedScale = self.__movementSpeedScale(
            self.runSpeedScale, originalDistance, allowSprint=allowSprint)
        step = OTPGlobals.ToonForwardSpeed * speedScale * max(dt, 0.0)
        if originalDistance <= max(step, 0.3):
            self.toon.setPos(target[0], target[1], target[2])
            return True
        if dist <= 0.001:
            return False
        desiredH = math.degrees(math.atan2(-dx, dy))
        currentH = self.toon.getH()
        desiredH = fitDestAngle2Src(currentH, desiredH)
        deltaH = desiredH - currentH
        maxTurn = (OTPGlobals.ToonRotateSpeed * self.turnSpeedScale *
                   max(dt, 0.0))
        appliedTurn = max(-maxTurn, min(maxTurn, deltaH))
        self.toon.setH(currentH + appliedTurn)
        if abs(deltaH) > self.turnInPlaceAngle:
            return False
        fraction = min(1.0, step / dist)
        self.toon.setPos(pos[0] + dx * fraction,
                         pos[1] + dy * fraction,
                         pos[2] + dz * fraction)
        return False

    def __showNpcMoviePage(self, pageNumber):
        """Broadcast a bot-addressed NPC page to every observing client.

        A real customer's client normally echoes setPageNumber back to the AI.
        Bots have no client, so without this update nearby players receive the
        movie payload but never get a page number and see no quest balloon.
        """
        npc = self.visitNpc
        if npc is None or npc.isDeleted():
            return
        timestamp = ClockDelta.globalClockDelta.getFrameNetworkTime()
        npc.sendUpdate('setPageNumber', [0, pageNumber, timestamp])

    def __releaseVisitNpc(self):
        npc = self.visitNpc
        self.visitNpc = None
        if npc is None:
            return
        try:
            if not npc.isDeleted() and getattr(npc, 'busy', 0) == self.toon.doId:
                taskMgr.remove(npc.uniqueName('clearMovie'))
                npc.sendClearMovie(None)
        except Exception as e:
            self.log.warning('VISIT', '%s(%s) could not release NPC: %s' %
                             (self.toon.getName(), self.toon.doId, e))

    def __thinkVisit(self, now):
        if now > self.visitDeadline:
            self.log.warning('VISIT', '%s(%s) visit took too long; leaving' %
                             (self.toon.getName(), self.toon.doId))
            self.__abortVisit()
            return
        stage = self.visitStage
        if stage not in VISIT_WALK_STAGES and now < self.visitUntil:
            return
        handler = getattr(self, '_BotBrain__visit_%s' % stage, None)
        if handler is None:
            self.log.warning('VISIT', '%s(%s) unknown visit stage %s' %
                             (self.toon.getName(), self.toon.doId, stage))
            self.__abortVisit()
            return
        handler(now)

    def __visit_goInside(self, now):
        dropPos = self.__doorPoint(self.visitIntDoorCfg, -1.5, -3.0)
        dropH = self.visitIntDoorCfg['hpr'][0] + 180.0
        self.__relocate(self.visitInteriorZone, dropPos, dropH)
        intDoor = self.visitIntDoor
        if intDoor is not None and not intDoor.isDeleted():
            # Interior clients play the walk-out-of-the-door animation.
            intDoor.sendUpdate('avatarExit', [self.toon.doId])
            intDoor.enqueueAvatarIdExit(self.toon.doId)
        collisionConfig = {
            'collisionModel': self.visitInteriorCfg.get('model')
        }
        if (not collisionConfig['collisionModel']
                or not self.__tryCreateWalker(collisionConfig)):
            self.log.warning('VISIT', '%s(%s) could not load the interior '
                             'floor; leaving instead of air-walking' %
                             (self.toon.getName(), self.toon.doId))
            self.__abortVisit()
            return
        self.__setVisitStage('walkToNpc', DOOR_EMERGE_SECONDS)

    def __visit_walkToNpc(self, now):
        if now < self.visitUntil:
            return
        dt = max(globalClock.getDt(), 0.0)
        walk = self.__walkerStep(dt, self.visitNpcSpot, navKey='visitNpc',
                                 arriveDistance=NPC_ARRIVE_DISTANCE)
        if walk == WALK_MOVING:
            return
        if walk == WALK_FAILED:
            # Ranking by door normally keeps the bot on its own side of the
            # room, but an interior this code has no layout knowledge of can
            # still put furniture in the way.  Try the next counter before
            # giving up, rather than standing against the obstruction.
            if self.visitNpcQueue:
                self.visitNpc, self.visitNpcSpot, self.visitNpcFaceH = \
                    self.visitNpcQueue.pop(0)
                self.__resetLocalNavigation()
                self.log.info('VISIT', '%s(%s) could not reach that counter; '
                              'trying another one' %
                              (self.toon.getName(), self.toon.doId))
                return
            self.log.info('VISIT', '%s(%s) could not reach any shop counter; '
                          'ending the visit cleanly' %
                          (self.toon.getName(), self.toon.doId))
            self.__abortVisit()
            return
        self.toon.setH(self.visitNpcFaceH)
        if self.visitKind == 'gag_shop':
            added = BotQuests.restockGagsStrongestFirst(self.toon)
            self.log.info('VISIT', '%s(%s) restocked %s gag(s), balanced '
                          'across unlocked tracks' %
                          (self.toon.getName(), self.toon.doId, added))
            self.saySpeedChat(1600)
            self.__setVisitStage('leaveShop', 3.5)
        else:
            self.__setVisitStage('npcTalk', 0.8)

    def __visit_npcTalk(self, now):
        npc = self.visitNpc
        if npc is None or npc.isDeleted():
            self.__setVisitStage('walkToDoor')
            return
        if npc.isBusy():
            self.visitBusyRetries += 1
            if self.visitBusyRetries > NPC_BUSY_RETRIES:
                self.log.info('VISIT', '%s(%s) found the officer busy and '
                              'left' % (self.toon.getName(), self.toon.doId))
                self.visitNpc = None
                self.__setVisitStage('walkToDoor')
            else:
                self.__setVisitStage('npcTalk', NPC_BUSY_RETRY_SECONDS)
            return
        # The stock QuestManager fully restores Laff when a completed task is
        # turned in.  Remember whether this interaction is a completion so we
        # can defensively synchronize the bot's AI-side HP afterward; unlike a
        # player, it has no client repository to repair a missed RAM update.
        completingQuest = False
        questManager = self.manager.air.questManager
        try:
            BotQuests.completeSilentlySkippedTasks(self.toon, self.log)
            for questDesc in list(getattr(self.toon, 'quests', ())):
                if (questManager.isQuestComplete(self.toon, npc, questDesc)
                        == Quests.COMPLETE):
                    completingQuest = True
                    break
        except Exception:
            completingQuest = False
        try:
            questManager.requestInteract(self.toon.doId, npc)
        except Exception as e:
            self.log.warning('VISIT', '%s(%s) quest interact failed: %s\n%s' %
                             (self.toon.getName(), self.toon.doId, e,
                              traceback.format_exc()))
            self.visitNpc = None
            self.__setVisitStage('walkToDoor')
            return
        if completingQuest:
            # Finishing a task is the good day a Toon carries into whatever it
            # does next.
            BotDecisions.applyOutcome(self.mood, 'taskDone',
                                      globalClock.getFrameTime())
        if completingQuest and self.toon.getHp() < self.toon.getMaxHp():
            self.toon.toonUp(self.toon.getMaxHp())
            self.log.info('VISIT', '%s(%s) restored to full Laff after task '
                          'turn-in' %
                          (self.toon.getName(), self.toon.doId))
        self.__showNpcMoviePage(0)
        self.__setVisitStage('npcAdvance', NPC_PAGE_SECONDS)

    def __visit_npcAdvance(self, now):
        # Quest greetings and completion/incomplete text commonly occupy two
        # pages.  Advancing here makes the meaningful task line visible instead
        # of leaving observers on the greeting until the movie is cleared.
        self.__showNpcMoviePage(1)
        self.__setVisitStage('npcResolve', NPC_PAGE_SECONDS)

    def __visit_npcResolve(self, now):
        """Answer any quest/track choice the NPC movie left waiting on us."""
        npc = self.visitNpc
        toonId = self.toon.doId
        try:
            if (npc is not None and not npc.isDeleted()
                    and getattr(npc, 'pendingAvId', None) == toonId):
                questManager = self.manager.air.questManager
                if getattr(npc, 'pendingQuests', None):
                    quests = list(npc.pendingQuests)
                    hoodZone = (self.homeZone or self.visitReturnZone
                                or self.toon.zoneId)
                    # A playground resident only signs up for work it can do
                    # forever; anything else falls through to the reroll below.
                    acceptable = self.manager.filterResidentQuestChoices(
                        self.toon, quests)
                    choice = BotQuests.chooseQuest(
                        self.toon, acceptable, hoodZone, self.pois)
                    if choice is None:
                        # Every visible offer was impossible for this bot's
                        # current navigation/activity set.  Ask the same real
                        # QuestManager for another distinct set and let nearby
                        # players see the officer present it, too.
                        for offered in quests:
                            if offered[0] not in self.visitQuestExcludeIds:
                                self.visitQuestExcludeIds.append(offered[0])
                        self.questOfferExcludeIds = list(
                            self.visitQuestExcludeIds)
                        alternates = []
                        if self.visitQuestRerolls < QUEST_OFFER_REROLLS:
                            alternates = questManager.getNextQuestIds(
                                npc, self.toon,
                                excludeQuestIds=tuple(
                                    self.visitQuestExcludeIds))
                        if alternates:
                            self.visitQuestRerolls += 1
                            npc.presentQuestChoice(toonId, alternates)
                            self.log.info(
                                'VISIT', '%s(%s) asked officer for another '
                                'set after %s unreachable offer(s)' %
                                (self.toon.getName(), toonId, len(quests)))
                            self.__showNpcMoviePage(0)
                            self.__setVisitStage('npcResolve',
                                                 NPC_PAGE_SECONDS)
                            return

                        npc.pendingAvId = None
                        npc.pendingQuests = None
                        npc.cancelChoseQuest(toonId)
                        self.questOfferRetryAt = max(
                            self.questOfferRetryAt,
                            now + QUEST_OFFER_RETRY_SECONDS)
                        self.log.info(
                            'VISIT', '%s(%s) found no reachable ToonTask '
                            'after %s offer set(s)' %
                            (self.toon.getName(), toonId,
                             self.visitQuestRerolls + 1))
                        self.__setVisitStage('npcFinish',
                                             NPC_FINISH_SECONDS)
                        return

                    npc.pendingAvId = None
                    npc.pendingQuests = None
                    questManager.avatarChoseQuest(toonId, npc, *choice)
                    BotQuests.completeSilentlySkippedTasks(
                        self.toon, self.log)
                    # A playground resident's first accepted task becomes the
                    # one it repeats forever.  This is the moment the real
                    # fromNpc/toNpc fields exist to remember.
                    try:
                        self.manager.captureResidentTask(self.toon)
                    except Exception as e:
                        self.log.warning('RESIDENT', '%s(%s) could not pin its '
                                         'task: %s' %
                                         (self.toon.getName(), toonId, e))
                    self.questOfferKey = None
                    self.questOfferExcludeIds = []
                    self.questOfferRetryAt = max(
                        self.questOfferRetryAt,
                        now + QUEST_OFFER_ACCEPT_PAUSE)
                    self.log.info('VISIT', '%s(%s) chose toontask %s from %s '
                                  'offered' %
                                  (self.toon.getName(), toonId, choice[0],
                                   len(quests)))
                    self.__showNpcMoviePage(0)
                    self.__setVisitStage('npcAssignAdvance',
                                         NPC_PAGE_SECONDS)
                    return
                if getattr(npc, 'pendingTracks', None):
                    tracks = npc.pendingTracks
                    trackQuest = npc.pendingTrackQuest
                    npc.pendingAvId = None
                    npc.pendingTracks = None
                    npc.pendingTrackQuest = None
                    questManager.avatarChoseTrack(toonId, npc, trackQuest,
                                                  random.choice(tracks))
                    self.__showNpcMoviePage(0)
                    self.__setVisitStage('npcAssignAdvance',
                                         NPC_PAGE_SECONDS)
                    return
        except Exception as e:
            self.log.warning('VISIT', '%s(%s) quest choice failed: %s\n%s' %
                             (self.toon.getName(), toonId, e,
                              traceback.format_exc()))
        # Tier 0 auto-assigns its one tutorial task without pendingQuests.  A
        # tier with no complementary offer follows the same route.  If a slot
        # remains open, wait before asking again instead of cycling through the
        # HQ doorway forever.
        try:
            if self.manager.air.questManager.needsQuest(self.toon):
                self.questOfferRetryAt = max(
                    self.questOfferRetryAt,
                    now + QUEST_OFFER_RETRY_SECONDS)
        except Exception:
            pass
        self.__setVisitStage('npcFinish', NPC_FINISH_SECONDS)

    def __visit_npcAssignAdvance(self, now):
        self.__showNpcMoviePage(1)
        self.__setVisitStage('npcFinish', NPC_FINISH_SECONDS)

    def __visit_npcFinish(self, now):
        self.__releaseVisitNpc()
        if random.random() < 0.5:
            self.saySpeedChat(random.choice((500, 502, 503)))
        self.__refreshTaskPoi()
        self.__setVisitStage('walkToDoor')

    def __visit_leaveShop(self, now):
        self.__setVisitStage('walkToDoor')

    def __visit_walkToDoor(self, now):
        dt = max(globalClock.getDt(), 0.0)
        walk = self.__walkerStep(
            dt, self.visitDoorReturnSpot, navKey='visitDoor')
        if walk == WALK_MOVING:
            return
        if walk == WALK_FAILED:
            self.log.info('VISIT', '%s(%s) could not reach the interior door; '
                          'using the normal visit abort path' %
                          (self.toon.getName(), self.toon.doId))
            self.__abortVisit()
            return
        self.toon.setH(self.visitIntDoorCfg['hpr'][0])
        if self.walker is not None:
            self.walker.destroy()
            self.walker = None
        intDoor = self.visitIntDoor
        if intDoor is None or intDoor.isDeleted():
            self.__abortVisit()
            return
        intDoor.enqueueAvatarIdEnter(self.toon.doId)
        self.__setVisitStage('goOutside', DOOR_TRANSIT_SECONDS)

    def __visit_goOutside(self, now):
        outPos = self.__doorPoint(self.visitExtDoorCfg, -1.5, -3.0)
        outH = self.visitExtDoorCfg['hpr'][0] + 180.0
        self.__relocate(self.visitReturnZone, outPos, outH)
        extDoor = self.visitExtDoor
        if extDoor is not None and not extDoor.isDeleted():
            extDoor.sendUpdate('avatarExit', [self.toon.doId])
            extDoor.enqueueAvatarIdExit(self.toon.doId)
        self.__setVisitStage('finishVisit', 1.5)

    def __visit_finishVisit(self, now):
        self.__endVisit()

    def __abortVisit(self):
        self.__releaseVisitNpc()
        if self.walker is not None:
            self.walker.destroy()
            self.walker = None
        if self.toon.zoneId != self.visitReturnZone:
            outPos = self.__doorPoint(self.visitExtDoorCfg, -1.5, -4.0)
            outH = self.visitExtDoorCfg['hpr'][0] + 180.0
            self.__relocate(self.visitReturnZone, outPos, outH)
            extDoor = self.visitExtDoor
            if extDoor is not None and not extDoor.isDeleted():
                extDoor.sendUpdate('avatarExit', [self.toon.doId])
                extDoor.enqueueAvatarIdExit(self.toon.doId)
        self.__endVisit()

    def __endVisit(self):
        streetTaskVisit = False
        try:
            streetTaskVisit = (self.visitKind == 'toon_shop' and
                               ZoneUtil.getWhereName(
                                   self.visitReturnZone, 1) == 'street')
        except Exception:
            pass
        self.__releaseVisitNpc()
        self.visitStage = None
        self.visitKind = None
        self.visitExtDoor = None
        self.visitIntDoor = None
        self.visitInteriorCfg = None
        if streetTaskVisit:
            self.pendingNpcVisitPoi = None
            self.streetTaskWaitingForRestore = False
            self.streetTaskWaitUntil = 0.0
            self.streetTaskRetryAt = 0.0
        self.__refreshTaskPoi()
        self.__resumeLocomotion()
        # A visit taken as a detour (restocking on the way to a player who
        # asked for help) resumes that trip instead of idling here.
        continuation = self.afterVisit
        self.afterVisit = None
        if continuation is not None:
            try:
                continuation()
                return
            except Exception as e:
                self.log.warning('VISIT', '%s(%s) could not resume after '
                                          'its visit: %s' %
                                 (self.toon.getName(), self.toon.doId, e))
        if streetTaskVisit:
            self.log.info('TASK', '%s(%s) finished the real NPC interaction '
                          'and is walking back through the street tunnel' %
                          (self.toon.getName(), self.toon.doId))
            self.__returnToPlayground(restoreLaff=False)
            return
        if self.__tryCreateWalker():
            self.__enterIdle(visiting=True)
        else:
            self.state = 'waitingForWorld'
            self.worldRetryAt = globalClock.getFrameTime() + WORLD_RETRY_PERIOD
        self.log.info('VISIT', '%s(%s) is back outside' %
                      (self.toon.getName(), self.toon.doId))

    def __refreshTaskPoi(self):
        if getattr(self, 'dynamicTaskPoiName', None) is not None:
            self.pois.pop(self.dynamicTaskPoiName, None)
            self.dynamicTaskPoiName = None
        try:
            BotQuests.completeSilentlySkippedTasks(self.toon, self.log)
            hoodZone = self.homeZone or self.visitReturnZone or self.toon.zoneId
            npcSpec = BotQuests.taskNpcSpec(self.toon, hoodZone)
            staticName = BotQuests.poiNameForToonTask(
                self.toon, hoodZone, self.pois)
            staticReady = False
            try:
                staticReady = bool(BotQuests.taskReadyToTurnIn(self.toon))
            except Exception:
                pass
            # Do not let an unfinished named-NPC task hide a different,
            # completed HQ task in another Shticker Book slot.
            useNamed = bool(npcSpec is not None and
                            (npcSpec.get('objectiveComplete') or
                             not (staticName and staticReady)))
            if useNamed:
                poi = self.manager.npcVisitPoi(
                    npcSpec['npcId'], referenceZone=hoodZone)
                if poi is not None:
                    poi = dict(poi)
                    poi['taskObjectiveComplete'] = bool(
                        npcSpec.get('objectiveComplete'))
                    poi['taskQuestId'] = npcSpec.get('questId')
                    name = poi.get('name') or ('task_npc_%s' %
                                               npcSpec['npcId'])
                    self.pois[name] = poi
                    self.dynamicTaskPoiName = name
                    self.taskPoiName = name
                    return
            self.taskPoiName = (staticName
                                if staticName in self.pois else None)
        except Exception:
            self.taskPoiName = None

    # ------------------------------------------------------------------ #
    # Social battle help

    def saySpeedChat(self, msgId):
        """Broadcast a normal SpeedChat phrase on this bot's behalf."""
        try:
            self.toon.sendUpdate('setSC', [int(msgId)])
        except Exception:
            pass

    # ------------------------------------------------------------------ #
    # Conversation
    #
    # Players whisper bots and receive existing SpeedChat phrases back; bots
    # use those same stock phrases for nearby open-chat exchanges. Intent
    # matching lives in BotChat, while this class supplies only live state.

    ACTIVITY_TEXT = {
        'idle': 'Just wandering around the playground!',
        'move': 'Walking somewhere. No rush!',
        'waitingForWorld': 'Just taking in the scenery!',
        'fishing': "I'm fishing right now!",
        'hunt': "I'm out looking for Cogs.",
        'streetTaskWait': "I'm waiting for a ToonTask shop to open.",
        'battle': "I'm in a Cog battle right now!",
        'askHelp': "I'm trying to round up help for a Cog.",
        'helpReserved': "I'm about to go help someone with a Cog.",
        'helpRun': "I'm running over to help with a Cog!",
        'helpTravel': "I'm on my way to help a friend!",
        'companion': "I'm adventuring with another Toon!",
        'heal': "I'm healing up in the playground.",
        'building': "I'm clearing out a Cog building!",
        'visit': "I'm inside a shop right now.",
        'trolley': "I'm riding the trolley!",
    }

    def whisperSpeedChatTo(self, playerId, msgId):
        """Whisper one existing static SpeedChat phrase to a player safely."""
        try:
            return self.manager.sendSpeedChatWhisper(
                self.toon, playerId, msgId)
        except Exception as e:
            # Acknowledgement chatter is never important enough to interrupt
            # companion cleanup, battle recovery, or the AI network reader.
            self.log.warning('CHAT',
                             '%s(%s) could not SpeedChat whisper %s to %s: %s' %
                             (self.toon.getName(), self.toon.doId, msgId,
                              playerId, e))
            return False

    def __toonTaskSpeedChatPayload(self):
        hoodZone = self.homeZone or self.toon.zoneId
        return BotQuests.taskSpeedChatPayload(self.toon, hoodZone)

    def sayToonTaskSpeedChat(self):
        """Broadcast this bot's live quest-generated SpeedChat sentence."""
        payload = self.__toonTaskSpeedChatPayload()
        if payload is None:
            return False
        try:
            self.toon.sendUpdate('setSCToontask', list(payload))
        except Exception as e:
            self.log.warning('CHAT', '%s(%s) could not say ToonTask %s: %s' %
                             (self.toon.getName(), self.toon.doId,
                              payload, e))
            return False
        return True

    def whisperToonTaskTo(self, playerId):
        """Whisper this bot's live quest-generated SpeedChat sentence."""
        payload = self.__toonTaskSpeedChatPayload()
        if payload is None:
            return False
        try:
            return self.manager.sendToonTaskWhisper(
                self.toon, playerId, payload)
        except Exception as e:
            self.log.warning('CHAT', '%s(%s) could not ToonTask-whisper %s '
                                     'to %s: %s' %
                             (self.toon.getName(), self.toon.doId, payload,
                              playerId, e))
            return False

    def chatContext(self, playerId=None):
        """Snapshot live bot state for BotChat.responseSpeedChat()."""
        player = self.manager.air.doId2do.get(playerId) if playerId else None
        try:
            hoodId = ZoneUtil.getCanonicalHoodId(self.homeZone
                                                 or self.toon.zoneId)
            hood = ToontownGlobals.hoodNameMap.get(hoodId, ('', '', ''))[-1]
        except Exception:
            hood = ''
        return {
            'player': player.getName() if player is not None else '',
            'name': self.toon.getName(),
            'hood': hood,
            'persona': self.persona,
            'laff': self.toon.getHp(),
            'maxLaff': self.toon.getMaxHp(),
            'gags': self.__describeGags(),
            'location': self.__describeLocation(),
            'activity': self.ACTIVITY_TEXT.get(self.state),
            'task': self.__describeTask(),
        }

    def __describeGags(self):
        """Top few stocked gag tracks as ``[(trackName, count), ...]``."""
        inventory = getattr(self.toon, 'inventory', None)
        if inventory is None:
            return []
        totals = []
        for track in range(ToontownBattleGlobals.NUM_GAG_TRACKS):
            count = 0
            for level in range(ToontownBattleGlobals.MAX_LEVEL_INDEX + 1):
                try:
                    count += inventory.numItem(track, level)
                except Exception:
                    pass
            if count > 0:
                try:
                    name = ToontownBattleGlobals.Tracks[track].capitalize()
                except Exception:
                    name = 'Gag'
                totals.append((name, count))
        totals.sort(key=lambda item: item[1], reverse=True)
        return totals[:3]

    def __describeLocation(self):
        """Readable street or playground name for this bot's current zone."""
        zoneId = self.toon.zoneId
        try:
            if ZoneUtil.isPlayground(zoneId):
                hoodId = ZoneUtil.getCanonicalHoodId(zoneId)
                return ToontownGlobals.hoodNameMap.get(hoodId,
                                                       ('', '', ''))[-1]
            branch = ZoneUtil.getCanonicalBranchZone(zoneId)
            return TTLocalizer.GlobalStreetNames.get(branch, ('', '', ''))[-1]
        except Exception:
            return ''

    def __describeTask(self):
        """Readable primary ToonTask objective, or None when task-free."""
        quests = getattr(self.toon, 'quests', None)
        if not quests:
            return None
        try:
            from toontown.quest import Quests
            quest = Quests.getQuest(quests[0][0])
            if quest is None:
                return None
            return quest.getString()
        except Exception:
            return None

    def canRespondToOpenChat(self, playerId):
        """Whether this visible bot can answer public SpeedChat in place."""
        if not getattr(self.manager, 'wantBotChat', False):
            return False
        if self.isAfk():
            return False
        now = globalClock.getFrameTime()
        if now < self.openChatReplyUntil:
            return False
        if self.state in ('off', 'waitingForWorld', 'battle', 'building',
                          'streetReturn', 'sadReturn', 'heal', 'helpTravel',
                          'helpRun'):
            return False
        player = self.manager.air.doId2do.get(playerId)
        if player is None or player.isDeleted():
            return False
        try:
            return (self.manager.sameLocalArea(self.toon, player)
                    and self.toon.getHp() > 0)
        except Exception:
            return False


    def respondToOpenSpeedChat(self, playerId, intent):
        """Answer a nearby player's public SpeedChat with stock SpeedChat."""
        if not self.canRespondToOpenChat(playerId):
            return False
        now = globalClock.getFrameTime()
        self.openChatReplyUntil = now + 4.0
        player = self.manager.air.doId2do.get(playerId)
        if player is not None:
            try:
                self.__faceToward(player.getPos())
            except Exception:
                pass
        phrase = BotChat.responseSpeedChat(intent, self.chatContext(playerId))
        botId = self.toon.doId

        def sendReply(task):
            brain = self.manager.activeBots.get(botId)
            playerNow = self.manager.air.doId2do.get(playerId)
            if (brain is not self or playerNow is None or playerNow.isDeleted()
                    or self.state in ('off', 'battle', 'building', 'streetReturn',
                                      'sadReturn', 'heal', 'helpTravel',
                                      'helpRun')):
                return Task.done
            try:
                samePlace = self.manager.sameLocalArea(self.toon, playerNow)
            except Exception:
                samePlace = False
            if samePlace:
                if (intent != BotChat.Intent.STATUS_TASK
                        or not self.sayToonTaskSpeedChat()):
                    self.saySpeedChat(phrase)
            return Task.done

        taskMgr.doMethodLater(random.uniform(*OPEN_CHAT_REPLY_DELAY), sendReply,
                              'botOpenReply-%s-%s' % (botId, playerId))
        return True


    def performEmoteResponse(self, playerId, emoteIndex):
        """Act out a safe emote a nearby player named in chat ("wave", ...).

        Mirrors respondToOpenSpeedChat: same eligibility, same short natural
        delay, same guard that the bot and player are still together when the
        gesture fires.  The gesture *is* the reply, so nothing is spoken.
        """
        if not self.canRespondToOpenChat(playerId):
            return False
        now = globalClock.getFrameTime()
        self.openChatReplyUntil = now + 4.0
        player = self.manager.air.doId2do.get(playerId)
        if player is not None:
            try:
                self.__faceToward(player.getPos())
            except Exception:
                pass
        botId = self.toon.doId

        def sendEmote(task):
            brain = self.manager.activeBots.get(botId)
            playerNow = self.manager.air.doId2do.get(playerId)
            if (brain is not self or playerNow is None or playerNow.isDeleted()
                    or self.state in ('off', 'battle', 'building',
                                      'streetReturn', 'sadReturn', 'heal',
                                      'helpTravel', 'helpRun')):
                return Task.done
            try:
                samePlace = self.manager.sameLocalArea(self.toon, playerNow)
            except Exception:
                samePlace = False
            if samePlace:
                self.__sendEmote(emoteIndex)
            return Task.done

        taskMgr.doMethodLater(random.uniform(*OPEN_CHAT_REPLY_DELAY), sendEmote,
                              'botEmoteReply-%s-%s' % (botId, playerId))
        return True


    def readyForSocialGroup(self):
        try:
            return (self.state == 'idle' and self.toon.getBattleId() == 0
                    and self.toon.getHp() > 0 and not self.companionPlayerId
                    and not self.groupFinderLeaderId and not self.isAfk()
                    and globalClock.getFrameTime() >= self.smallTalkUntil)
        except Exception:
            return False


    def beginSocialGroup(self, groupId, target, leaderId, duration,
                         sit=True):
        if not self.readyForSocialGroup():
            return False
        self.__clearRoute()
        self.socialGroupId = groupId
        self.socialGroupLeaderId = leaderId
        self.socialGroupTarget = tuple(target)
        self.socialGroupStage = 'gather'
        self.socialGroupStageUntil = 0.0
        self.socialGroupSit = bool(sit)
        self.socialGroupUntil = globalClock.getFrameTime() + max(
            duration, SOCIAL_GATHER_SECONDS)
        self.state = 'socialGroup'
        return True


    def socialGroupReady(self, groupId):
        return (self.state == 'socialGroup' and self.socialGroupId == groupId
                and self.socialGroupStage in ('sitStart', 'sitting', 'standing'))


    def finishSocialGroup(self, groupId=0):
        if groupId and self.socialGroupId != groupId:
            return False
        if not self.socialGroupId:
            return False
        self.socialGroupId = 0
        self.socialGroupLeaderId = 0
        self.socialGroupTarget = None
        self.socialGroupStage = None
        self.socialGroupStageUntil = 0.0
        self.socialGroupUntil = 0.0
        self.socialGroupSit = True
        self.smallTalkUntil = globalClock.getFrameTime() + SMALL_TALK_COOLDOWN
        self.__resumeLocomotion()
        self.__enterIdle(visiting=True)
        return True


    def __thinkSocialGroup(self, now):
        if not self.socialGroupId or now >= self.socialGroupUntil:
            self.manager.endSocialGroupForBrain(self)
            return
        if self.socialGroupStage == 'gather':
            self.__resumeLocomotion()
            result = self.__walkerStep(
                max(globalClock.getDt(), 0.0), self.socialGroupTarget,
                1.75, 'socialGroup')
            if result == WALK_FAILED:
                self.manager.endSocialGroupForBrain(self)
                return
            if result == WALK_ARRIVED:
                if self.walker is not None:
                    self.walker.setInputs()
                # Ground-sitting is off by default (the trolley 'Sit' pose
                # floats on open ground); a gathered group stands and emotes at
                # each other instead, which reads as a huddle rather than a row
                # of Toons hovering.  ``want-bot-ground-sit`` restores sitting.
                if self.socialGroupSit and getattr(
                        self.manager, 'wantBotGroundSit', False):
                    self.toon.b_setAnimState('SitStart', 1.0)
                    self.socialGroupStage = 'sitStart'
                    self.socialGroupStageUntil = now + SOCIAL_SIT_SECONDS
                else:
                    self.__resumeLocomotion()
                    self.socialGroupStage = 'standing'
                    if random.random() < 0.35:
                        self.__sendEmote(0)
                return
        elif self.socialGroupStage == 'sitStart':
            if now < self.socialGroupStageUntil:
                return
            self.toon.b_setAnimState('Sit', 1.0)
            self.socialGroupStage = 'sitting'

    def handleWhisper(self, playerId, text):
        """Answer one whispered line from a real player."""
        intent = BotChat.classify(text)
        self.log.info('CHAT', '%s(%s) heard %r from %s -> %s' %
                      (self.toon.getName(), self.toon.doId, text,
                       playerId, intent))
        # A named gesture ("wave", "shrug") is acted out rather than answered
        # in words -- the emote is the reply.  Only the always-available emotes
        # come back from emoteRequest, so a bot never appears to ignore one.
        emote = BotChat.emoteRequest(text)
        if emote is not None:
            self.__sendEmote(emote)
            return
        if intent == BotChat.Intent.STATUS_TASK:
            if not self.whisperToonTaskTo(playerId):
                self.whisperSpeedChatTo(playerId, 1299)
            return
        if intent == BotChat.Intent.HELP:
            self.handleHelpWhisper(playerId, text)
            return
        if intent in (BotChat.Intent.COMPANION_FOLLOW,
                      BotChat.Intent.COMPANION_WAIT,
                      BotChat.Intent.COMPANION_RESUME,
                      BotChat.Intent.COMPANION_LEAVE):
            self.manager.handleCompanionCommand(
                playerId, intent, preferredBotId=self.toon.doId,
                source='whisper')
            return
        if (intent == BotChat.Intent.FAREWELL
                and self.companionPlayerId == playerId):
            self.endCompanion(playerId, reason='farewell', say=True)
            return
        self.whisperSpeedChatTo(
            playerId, BotChat.responseSpeedChat(
                intent, self.chatContext(playerId)))

    def handleWhisperSpeedChat(self, playerId, msgId):
        """Answer one whispered SpeedChat phrase from a real player."""
        intent = BotChat.classifySpeedChat(msgId)
        self.log.info('CHAT', '%s(%s) heard SpeedChat %s from %s -> %s' %
                      (self.toon.getName(), self.toon.doId, msgId,
                       playerId, intent))
        if intent == BotChat.Intent.STATUS_TASK:
            if not self.whisperToonTaskTo(playerId):
                self.whisperSpeedChatTo(playerId, 1299)
            return
        if intent == BotChat.Intent.HELP:
            self.handleHelpWhisper(playerId, '')
            return
        if intent in (BotChat.Intent.COMPANION_FOLLOW,
                      BotChat.Intent.COMPANION_WAIT,
                      BotChat.Intent.COMPANION_RESUME,
                      BotChat.Intent.COMPANION_LEAVE):
            self.manager.handleCompanionCommand(
                playerId, intent, preferredBotId=self.toon.doId,
                source='whisperSpeedChat')
            return
        if intent == BotChat.Intent.UNKNOWN:
            # An unmapped phrase is usually chatter, not a question.  Staying
            # quiet reads better than answering "I didn't catch that" to every
            # SpeedChat line a player sends.
            return
        self.whisperSpeedChatTo(
            playerId, BotChat.responseSpeedChat(
                intent, self.chatContext(playerId)))

    def __sayHelp(self, playerId, key):
        """Whisper one stock SpeedChat response for the current help state."""
        self.whisperSpeedChatTo(playerId, BotChat.helpSpeedChat(key))

    def handleHelpWhisper(self, playerId, text):
        """Answer a whispered call for battle help, and act on it.

        The bot excuses itself to heal or restock first when it would other-
        wise arrive useless, then teleports using the ordinary friends-list
        handshake.  Every branch tells the player what is actually happening.
        """
        if not self.manager.areFriends(self.toon.doId, playerId):
            # Asking a stranger for help is answered with "Please be my friend!"
            # because befriending a bot *is* how a player recruits it.  Only
            # make that offer when the friendship could still become help: a
            # player whose party is already full would send the request and be
            # declined a moment later, which reads as the Toon lying.
            if self.__playerPartyFull(playerId):
                self.__sayHelp(playerId, 'partyFull')
            else:
                self.__sayHelp(playerId, 'notFriends')
            return
        if self.state == 'battle':
            self.__sayHelp(playerId, 'busyBattle')
            return
        if self.state == 'building':
            # A building is a committed run; teleporting out mid-floor would
            # strand the toons still inside with fewer gags than they planned.
            self.__sayHelp(playerId, 'busyBuilding')
            return
        if self.state == 'helpTravel' and self.travelPlayerId == playerId:
            # Already coming; re-asking should not restart the trip.
            self.__sayHelp(playerId, 'onMyWay')
            return
        if self.companionPlayerId == playerId:
            self.resumeCompanion(playerId, recall=True)
            return
        if not self.isInterruptible() or self.state in ('helpTravel', 'heal'):
            self.__sayHelp(playerId, 'busy')
            return
        if getattr(self.manager, 'wantCompanions', False):
            if self.__playerPartyFull(playerId):
                self.__sayHelp(playerId, 'partyFull')
                return
            self.beginCompanion(playerId, source='friendWhisper')
        else:
            self.__beginHelpTravel(playerId)

    def __playerPartyFull(self, playerId):
        """True when a player has already gathered all the AI Toons allowed."""
        if not getattr(self.manager, 'wantCompanions', False):
            return False
        room = getattr(self.manager, 'companionRoomForPlayer', None)
        if room is None:
            return False
        try:
            return room(playerId) <= 0
        except Exception:
            return False

    # ------------------------------------------------------------------ #
    # Answering a call for help ('helpTravel' state)
    #
    # Stages:
    #   prepare     decide whether to heal / restock before setting out
    #   query       teleportQuery sent, waiting for the player's client
    #   teleportOut playing the outbound teleport animation
    #   approach    arrived in the player's zone, walking to them
    # A player who becomes unreachable at any point ends the trip politely.

    def readyForGroupFinder(self, leaderId=0, minLaff=0, minGagLevel=0):
        """Whether this bot may be recruited by an in-game group listing."""
        if not self.started or self.toon is None:
            return False
        if self.isAfk():
            return False
        # Hunting and fishing are safe to interrupt before a battle begins.
        # Visits/buildings/battles own door or battle movies and are left alone.
        if self.state not in ('idle', 'move', 'hunt', 'fishing', 'heal'):
            return False
        if self.helpRequester is not None or self.helpStage is not None:
            return False
        try:
            if self.toon.getBattleId() != 0 or self.toon.getHp() <= 0:
                return False
            if self.toon.getMaxHp() < int(minLaff or 0):
                return False
        except Exception:
            return False

        strongest = -1
        experience = getattr(self.toon, 'experience', None)
        inventory = getattr(self.toon, 'inventory', None)
        if experience is not None and inventory is not None:
            for track in range(len(getattr(inventory, 'inventory', []) or [])):
                try:
                    if self.toon.hasTrackAccess(track):
                        strongest = max(strongest, int(experience.getExpLevel(track)))
                except Exception:
                    continue
        return strongest >= int(minGagLevel or 0)

    def __setGroupFinderGatherAnchor(self, gatherZone, gatherPos,
                                     gatherHeading=0.0, slotIndex=1):
        """Assign one fixed waiting slot around an activity entrance."""
        anchor = tuple(gatherPos or self.toon.getPos())
        angle = math.radians(float(gatherHeading or 0.0))
        # Keep the three helpers in one tidy sidewalk row just behind the
        # leader.  Positive local Y faces the building, so the small negative
        # Y offset keeps every helper outside the facade while all four Toons
        # look toward the elevator.
        slotOffsets = ((-4.2, -2.0), (0.0, -2.0), (4.2, -2.0))
        slot = slotOffsets[max(0, min(len(slotOffsets) - 1,
                                      int(slotIndex or 1) - 1))]
        localX, localY = slot
        self.groupFinderGatherZone = int(gatherZone or self.toon.zoneId)
        self.groupFinderGatherPos = (
            anchor[0] + localX * math.cos(angle) - localY * math.sin(angle),
            anchor[1] + localX * math.sin(angle) + localY * math.cos(angle),
            anchor[2])
        self.groupFinderGatherHeading = float(gatherHeading or 0.0)

    def joinGroupFinder(self, leaderId, minLaff=0, minGagLevel=0,
                        activity='', objective='', gatherZone=0, gatherPos=None,
                        gatherHeading=0.0, slotIndex=1):
        """Reserve this bot for a listing and gather at its fixed anchor."""
        leader = self.manager.air.doId2do.get(leaderId)
        if (leader is None or leader.isDeleted() or
                not self.readyForGroupFinder(leaderId, minLaff, minGagLevel)):
            return False

        if self.state == 'fishing':
            self.__releaseFishingActivity()
        try:
            maxHp = int(self.toon.getMaxHp())
            if self.toon.getHp() < maxHp:
                self.toon.b_setHp(maxHp)
        except Exception:
            pass
        try:
            if BotQuests.needsGagRestock(self.toon):
                BotQuests.restockGagsStrongestFirst(self.toon)
        except Exception:
            pass

        self.__clearHelpConversation()
        self.__clearRoute()
        self.streetTourUntil = 0.0
        self.huntBranch = None
        self.huntSpec = None
        self.huntBuildingSpec = None
        self.buildingCoverage = None
        self.huntSuit = None
        self.huntTarget = None
        self.groupFinderLeaderId = leaderId
        self.groupFinderOriginZone = int(getattr(leader, 'zoneId', 0) or 0)
        self.groupFinderActivity = str(activity or '')
        self.groupFinderObjective = str(objective or '')
        self.__setGroupFinderGatherAnchor(
            gatherZone or self.groupFinderOriginZone,
            gatherPos or tuple(leader.getPos()), gatherHeading, slotIndex)
        self.groupFinderBattle = False
        self.groupFinderMissingSince = 0.0
        self.groupFinderDetached = False
        self.groupFinderActivityUntil = 0.0
        self.activityBattle = False
        self.state = 'groupFinder'
        self.groupFinderStage = 'teleportOut'
        self.groupFinderUntil = (globalClock.getFrameTime() +
                                 BotTeleport.TELEPORT_OUT_SECONDS)
        if self.walker is not None:
            self.walker.setInputs()
        BotTeleport.beginTeleportOut(self.toon)
        self.log.info('GROUP', "%s(%s) joined %s's Group Finder listing and "
                      'is gathering at the fixed activity entrance' %
                      (self.toon.getName(), self.toon.doId, leaderId))
        return True

    def gatherForGroupFinder(self, leaderId, gatherZone=0, gatherPos=None,
                             gatherHeading=0.0, slotIndex=1):
        """Gather at the leader's Start-position, then stop tailing them."""
        if (not self.started or self.toon is None
                or self.groupFinderLeaderId != leaderId
                or self.state not in ('groupFinder', 'idle', 'move')):
            return False
        try:
            if self.toon.getBattleId() != 0 or self.toon.getHp() <= 0:
                return False
        except Exception:
            return False
        leader = self.manager.air.doId2do.get(leaderId)
        if leader is None or leader.isDeleted():
            return False
        self.__setGroupFinderGatherAnchor(
            gatherZone or getattr(leader, 'zoneId', self.toon.zoneId),
            gatherPos or tuple(leader.getPos()), gatherHeading, slotIndex)
        self.__clearRoute()
        self.state = 'groupFinder'
        self.groupFinderMissingSince = 0.0
        if self.walker is not None:
            self.walker.setInputs()
        if self.toon.zoneId != self.groupFinderGatherZone:
            self.groupFinderStage = 'teleportOut'
            self.groupFinderUntil = (globalClock.getFrameTime() +
                                     BotTeleport.TELEPORT_OUT_SECONDS)
            BotTeleport.beginTeleportOut(self.toon)
        else:
            # Start may move the fixed anchor from the listing's creation spot
            # to the actual elevator. Even an already-seated helper must stand
            # and walk to its newly assigned slot.
            self.__resumeLocomotion()
            self.groupFinderStage = 'approach'
            self.groupFinderUntil = 0.0
        return True

    def groupFinderBuildingBoarded(self, leaderId, elevator):
        """Hand a Group Finder follower to the normal Cog-building FSM."""
        if (not self.started or self.toon is None
                or int(self.groupFinderLeaderId or 0) != int(leaderId or 0)
                or elevator is None or elevator.isDeleted()
                or elevator.findAvatar(self.toon.doId) is None):
            return False
        self.__clearRoute()
        if self.walker is not None:
            self.walker.setInputs()
        self.__resumeLocomotion()
        self.state = 'building'
        self.buildingElevator = elevator
        self.buildingDoId = int(getattr(elevator, 'bldgDoId', 0) or 0)
        self.buildingInteriorId = 0
        self.buildingTarget = None
        self.buildingTaskRun = False
        self.buildingCoverage = None
        self.buildingGroupId = 0
        self.buildingGroupHasHuman = False
        now = globalClock.getFrameTime()
        self.buildingDeadline = now + BUILDING_BOARD_SECONDS
        self.buildingTransitUntil = 0.0
        self.__setBuildingStage('boarded')
        self.log.info(
            'GROUP', '%s(%s) boarded Cog building elevator %s with leader %s' %
            (self.toon.getName(), self.toon.doId,
             getattr(elevator, 'doId', '?'), leaderId))
        return True

    def detachGroupFinderForActivity(self, leaderId=0):
        """Clear the public listing while leaving the Toon in the activity."""
        if (self.groupFinderLeaderId and leaderId and
                self.groupFinderLeaderId != leaderId):
            return False
        self.groupFinderLeaderId = 0
        self.groupFinderStage = None
        self.groupFinderBattle = False
        self.groupFinderMissingSince = 0.0
        self.groupFinderOriginZone = 0
        self.groupFinderGatherZone = 0
        self.groupFinderGatherPos = None
        self.groupFinderGatherHeading = 0.0
        # The coverage slot describes an open listing, not the building run
        # after that listing has assembled and disappeared. Let the resident
        # director send another Toon while this team is inside.
        self.buildingCoverage = None
        self.groupFinderDetached = True
        self.groupFinderActivityUntil = (globalClock.getFrameTime() +
                                         GROUP_FINDER_ACTIVITY_WAIT_SECONDS)
        if self.state == 'groupFinder':
            if self.walker is not None:
                self.walker.setInputs()
            self.__resumeLocomotion()
            self.state = 'activityWait'
        return True

    def leaveGroupFinder(self, leaderId=0, originZone=0, force=False):
        """Release a bot when a listing ends outside an entered activity."""
        if self.groupFinderLeaderId and leaderId and self.groupFinderLeaderId != leaderId:
            return
        if self.state not in ('groupFinder', 'activityWait') and not self.groupFinderBattle:
            return
        if (not force and originZone and self.toon.zoneId != originZone):
            self.detachGroupFinderForActivity(leaderId)
            return
        self.groupFinderLeaderId = 0
        self.groupFinderStage = None
        self.groupFinderBattle = False
        self.groupFinderMissingSince = 0.0
        self.groupFinderOriginZone = 0
        self.groupFinderActivity = ''
        self.groupFinderObjective = ''
        self.groupFinderGatherZone = 0
        self.groupFinderGatherPos = None
        self.groupFinderGatherHeading = 0.0
        self.groupFinderDetached = False
        self.groupFinderActivityUntil = 0.0
        self.activityBattle = False
        if self.state in ('groupFinder', 'activityWait'):
            self.__returnToPlayground(restoreLaff=False)

    def __thinkGroupFinder(self, now):
        leader = self.manager.air.doId2do.get(self.groupFinderLeaderId)
        if leader is None or leader.isDeleted():
            self.leaveGroupFinder(force=True)
            return
        if self.groupFinderStage == 'teleportOut':
            if now < self.groupFinderUntil:
                return
            if self.walker is not None:
                self.walker.destroy()
                self.walker = None
            anchor = self.groupFinderGatherPos or tuple(leader.getPos())
            stationaryArrival = self.groupFinderActivity in (
                'Cog Building', 'Sellbot Factory', 'Cashbot Mint',
                'Lawbot Office', 'Bossbot Country Club', 'Cog Boss')
            if stationaryArrival:
                # ``groupFinderGatherPos`` is already this helper's assigned
                # waiting slot.  Spawning on a random ring around that slot is
                # unsafe beside a Cog-building facade: half of the ring can
                # land inside the building or beyond the sidewalk collision
                # floor.  A walker then fails to ground the Toon and the
                # approach state tries to rebuild it every AI frame, flooding
                # the district log.  Instanced-activity helpers may teleport
                # directly to their fixed entrance slots; mobile listings keep
                # their existing natural-looking arrival spread below.
                BotTeleport.arriveAt(
                    self.toon, self.groupFinderGatherZone, anchor,
                    self.groupFinderGatherHeading)
            else:
                angle = random.uniform(0.0, 2.0 * math.pi)
                distance = random.uniform(6.0, 10.0)
                spawn = (anchor[0] + math.cos(angle) * distance,
                         anchor[1] + math.sin(angle) * distance,
                         anchor[2])
                heading = math.degrees(math.atan2(-(anchor[0] - spawn[0]),
                                                   anchor[1] - spawn[1]))
                BotTeleport.arriveAt(self.toon,
                                     self.groupFinderGatherZone,
                                     spawn, heading)
            BotTeleport.sendTeleportGreeting(self.toon, self.groupFinderLeaderId)
            groupFinder = getattr(
                self.manager.air, 'groupFinderManager', None)
            if groupFinder is not None:
                try:
                    groupFinder.handleMemberArrived(
                        self.groupFinderLeaderId, self.toon.doId)
                except Exception:
                    pass
            self.groupFinderStage = 'waiting'
            self.groupFinderUntil = now + BotTeleport.TELEPORT_IN_SECONDS
            return
        if now < self.groupFinderUntil:
            return
        if self.toon.getBattleId() != 0:
            self.groupFinderBattle = True
            self.state = 'battle'
            self.sawBattle = True
            return
        if self.toon.zoneId != self.groupFinderGatherZone:
            if not self.groupFinderMissingSince:
                self.groupFinderMissingSince = now
            elif now - self.groupFinderMissingSince > 3.0:
                self.groupFinderMissingSince = 0.0
                self.groupFinderStage = 'teleportOut'
                self.groupFinderUntil = now + BotTeleport.TELEPORT_OUT_SECONDS
                BotTeleport.beginTeleportOut(self.toon)
            return
        self.groupFinderMissingSince = 0.0

        # Street-battle/help listings remain mobile. Instanced activities keep
        # their helpers planted at the advertised entrance.
        stationary = self.groupFinderActivity in (
            'Cog Building', 'Sellbot Factory', 'Cashbot Mint',
            'Lawbot Office', 'Bossbot Country Club', 'Cog Boss')
        if not stationary:
            if leader.getBattleId() and self.__joinPlayerBattle(leader):
                self.assistingBattle = False
                self.groupFinderBattle = True
                return
            target = leader.getPos()
            here = self.toon.getPos()
            distance = math.hypot(target[0] - here[0], target[1] - here[1])
            if distance > 8.0 and self.__rebuildWalkerForZone():
                self.__resumeLocomotion()
                self.__streetStep(max(globalClock.getDt(), 0.0), target,
                                  navKey='groupFinderLeader')
            else:
                self.__faceToward(target)
            return

        anchor = self.groupFinderGatherPos or tuple(leader.getPos())
        here = self.toon.getPos()
        distance = math.hypot(anchor[0] - here[0], anchor[1] - here[1])
        if self.groupFinderStage in ('waiting', 'approach'):
            self.groupFinderStage = 'approach'
            if distance > 1.1:
                # Group Finder destroys the old zone's walker during its
                # teleport.  Normally the direct arrival above already puts
                # the helper on this exact slot.  If Start re-anchors the team
                # within the same street, reuse a live walker when available;
                # otherwise move once to the server-owned fixed slot instead
                # of attempting (and logging) a failed walker rebuild every
                # frame.  The slot is derived from the leader's reached
                # building apron, not from an arbitrary street coordinate.
                if self.walker is None:
                    self.toon.setPos(anchor[0], anchor[1], anchor[2])
                    try:
                        self.toon.sendCurrentPosition()
                    except Exception:
                        pass
                else:
                    self.__resumeLocomotion()
                    walk = self.__streetStep(
                        max(globalClock.getDt(), 0.0), anchor,
                        navKey='groupFinderAnchor', arriveDistance=1.1)
                    if walk == WALK_MOVING:
                        return
                    if walk == WALK_FAILED:
                        self.toon.setPos(anchor[0], anchor[1], anchor[2])
                        try:
                            self.toon.sendCurrentPosition()
                        except Exception:
                            pass
                distance = 0.0
            # Face the same direction the leader faced when Start was
            # pressed, normally toward the building/elevator, rather than
            # tracking the leader after they move around.
            self.toon.setH(self.groupFinderGatherHeading)
            # Wait for the team standing at the elevator, not sitting: the
            # trolley 'Sit' pose floats on open ground.  ``want-bot-ground-sit``
            # restores the seated wait.
            if getattr(self.manager, 'wantBotGroundSit', False):
                self.toon.b_setAnimState('SitStart', 1.0)
                self.groupFinderStage = 'sitStart'
                self.groupFinderUntil = now + SOCIAL_SIT_SECONDS
            else:
                self.__resumeLocomotion()
                self.groupFinderStage = 'seated'
            return
        if self.groupFinderStage == 'sitStart':
            if now >= self.groupFinderUntil:
                self.toon.b_setAnimState('Sit', 1.0)
                self.groupFinderStage = 'seated'
            return
        if self.groupFinderStage == 'seated':
            # Stay put even when the owner circles around or steps into the
            # elevator sphere. The elevator/boarding-party code moves the Toon.
            if distance > 2.5:
                self.groupFinderStage = 'approach'
            return

    def __thinkActivityWait(self, now):
        """Let an entered activity own movement after its listing disappears."""
        if self.toon.getBattleId() != 0:
            self.activityBattle = True
            self.state = 'battle'
            self.sawBattle = True
            return
        if now >= self.groupFinderActivityUntil:
            self.groupFinderDetached = False
            self.groupFinderActivity = ''
            self.groupFinderObjective = ''
            self.activityBattle = False
            self.__returnToPlayground(restoreLaff=False)

    # ------------------------------------------------------------------
    # Cog HQ facility and boss task runs

    def __tryPlanFactory(self):
        if self.state in ('battle', 'building', 'factory'):
            return False
        spec = None
        if not self.isResident():
            try:
                spec = self.manager.cogHqArcSpec(self.toon)
            except Exception:
                spec = None
        if spec is None and getattr(self.manager, 'wantBosses', False):
            bossSpec = BotQuests.bossTaskSpec(self.toon)
            if (bossSpec and not bossSpec.get('complete') and
                    bossSpec.get('eligible')):
                spec = bossSpec
            elif not bossSpec:
                spec = BotBosses.promotionBossSpec(self.toon)
        if (spec is None and
                getattr(self.manager, 'wantFactories', False)):
            spec = BotQuests.facilityTaskSpec(self.toon)
            if not spec:
                spec = BotFacilities.disguiseFacilitySpec(self.toon)
            if not spec:
                spec = BotFacilities.promotionFacilitySpec(self.toon)
        if not spec or spec.get('complete'):
            return False

        activity = spec.get('activity', BotFacilities.SELLBOT_FACTORY)
        if activity == BotBosses.COG_BOSS:
            routeName = BotBosses.normalizeObjective(
                spec.get('objective'))
            facilityId = 0
        else:
            routeName = spec.get('objective') or (
                BotFacilities.objectiveForToon(activity, self.toon))
            routeName = BotFacilities.normalizeObjective(
                activity, routeName)
            facilityId = int(spec.get('facilityId') or
                             BotFacilities.facilityIdFor(
                                 activity, routeName))
        elevator = self.manager.findCogFacilityElevator(
            activity, routeName, facilityId)
        if elevator is None:
            return False
        try:
            maxHp = int(self.toon.getMaxHp())
            if self.toon.getHp() < maxHp:
                self.toon.b_setHp(maxHp)
            if BotQuests.needsGagRestock(self.toon):
                BotQuests.restockGagsStrongestFirst(self.toon)
        except Exception:
            pass

        self.__clearHelpConversation()
        self.__clearRoute()
        if self.walker is not None:
            self.walker.setInputs()
        self.factoryRoute = routeName
        self.factoryActivity = activity
        self.factoryFacilityId = facilityId
        self.factorySpec = spec
        self.factoryNewbieLaff = int(spec.get('newbieLevel', 0) or 0)
        self.factoryElevator = elevator
        self.factoryGroupId = 0
        self.factoryRunId = 0
        self.factoryStage = 'teleportOut'
        now = globalClock.getFrameTime()
        self.factoryUntil = now + BotTeleport.TELEPORT_OUT_SECONDS
        self.factoryDeadline = now + self.__factoryGroupLimit()
        self.state = 'factory'
        BotTeleport.beginTeleportOut(self.toon)
        self.log.info(
            'FACTORY', '%s(%s) is forming a public %s: %s group' %
            (self.toon.getName(), self.toon.doId,
             activity, routeName))
        return True

    def __factoryGroupLimit(self):
        """How long to keep a Cog HQ listing open before giving up on it."""
        groupFinder = getattr(
            getattr(self.manager, 'air', None), 'groupFinderManager', None)
        try:
            playerWait = float(
                getattr(groupFinder, 'BOT_FACTORY_PLAYER_WAIT', 0.0) or 0.0)
        except (TypeError, ValueError):
            playerWait = 0.0
        return max(FACTORY_GROUP_LIMIT, playerWait + FACTORY_GROUP_LIMIT_SLACK)

    def __thinkFactory(self, now):
        if now >= self.factoryDeadline:
            self.__abortFactory('factory assembly/elevator timed out')
            return
        if self.factoryStage == 'teleportOut':
            if now < self.factoryUntil:
                return
            if self.walker is not None:
                self.walker.destroy()
                self.walker = None
            if self.factoryActivity == BotBosses.COG_BOSS:
                gatherZone, gather = BotBosses.exteriorFor(
                    self.factoryRoute)
            else:
                gatherZone, gather = BotFacilities.exteriorFor(
                    self.factoryActivity, self.factoryRoute)
            gatherPos, gatherHeading = gather
            BotTeleport.arriveAt(
                self.toon, gatherZone,
                gatherPos, gatherHeading)
            self.factoryStage = 'teleportIn'
            self.factoryUntil = now + BotTeleport.TELEPORT_IN_SECONDS
            return
        if self.factoryStage == 'teleportIn':
            if now < self.factoryUntil:
                return
            self.__resumeLocomotion()
            if self.factoryActivity == BotBosses.COG_BOSS:
                gatherZone, gather = BotBosses.exteriorFor(
                    self.factoryRoute)
            else:
                gatherZone, gather = BotFacilities.exteriorFor(
                    self.factoryActivity, self.factoryRoute)
            gatherPos, gatherHeading = gather
            self.factoryGroupId = self.manager.createBotFactoryGroup(
                self, activity=self.factoryActivity,
                objective=self.factoryRoute,
                gatherZone=gatherZone,
                gatherPos=gatherPos, gatherHeading=gatherHeading,
                newbieLaff=self.factoryNewbieLaff)
            if not self.factoryGroupId:
                self.__abortFactory('could not create Group Finder listing')
                return
            self.factoryStage = 'recruit'
            self.factoryUntil = self.factoryDeadline
            self.saySpeedChat(random.choice((1103, 1104, 1410)))
            return
        if self.factoryStage == 'recruit':
            state = self.manager.botFactoryGroupState(self)
            if not state.get('exists'):
                self.__abortFactory('factory group disappeared')
                return
            if not state.get('ready'):
                return
            if not self.manager.startBotFactoryGroup(self):
                return
            gatherSeconds = (FACTORY_PLAYER_GATHER_SECONDS
                             if state.get('humanHelpers')
                             else FACTORY_AI_GATHER_SECONDS)
            self.factoryStage = 'groupGather'
            self.factoryUntil = now + gatherSeconds
            self.factoryDeadline = now + FACTORY_BOARD_LIMIT
            return
        if self.factoryStage == 'groupGather':
            if now < self.factoryUntil:
                return
            self.factoryStage = 'board'
        if self.factoryStage == 'board':
            elevator = self.factoryElevator
            if (elevator is None or elevator.isDeleted() or
                    not getattr(elevator, 'accepting', 0)):
                return
            try:
                if elevator.findAvatar(self.toon.doId) is None:
                    elevator.partyAvatarBoard(self.toon)
            except Exception as error:
                self.__abortFactory('factory elevator rejected boarding: %s' %
                                    error)
                return
            if elevator.findAvatar(self.toon.doId) is None:
                return
            self.factoryStage = 'boarded'
            self.factoryUntil = now + FACTORY_BOARD_LIMIT
            self.log.info(
                'FACTORY', '%s(%s) boarded %s elevator %s' %
                (self.toon.getName(), self.toon.doId,
                 self.factoryActivity,
                 getattr(elevator, 'doId', '?')))
            return
        # The exterior elevator/kart creates the private Cog HQ activity, whose
        # controller calls facilityEntered or bossEntered. Until then the
        # seated elevator FSM owns motion.

    def __abortFactory(self, reason):
        self.log.info('FACTORY', '%s(%s) ended Cog HQ attempt: %s' %
                      (self.toon.getName(), self.toon.doId, reason))
        if self.factoryGroupId:
            self.manager.cancelBotFactoryGroup(self)
        self.factoryStage = None
        self.factoryUntil = 0.0
        self.factoryDeadline = 0.0
        self.factoryElevator = None
        self.factoryGroupId = 0
        self.factoryRunId = 0
        self.factoryRoute = ''
        self.factoryNewbieLaff = 0
        self.factoryActivity = ''
        self.factoryFacilityId = 0
        self.factorySpec = None
        self.__returnToPlayground(restoreLaff=False)

    def factoryEntered(self, factoryDoId, routeName):
        """Handoff from the generated factory's server-side route controller."""
        return self.facilityEntered(
            factoryDoId, BotFacilities.SELLBOT_FACTORY, routeName)

    def facilityEntered(self, facilityDoId, activity, objective):
        """Handoff from a generated facility, including a new floor."""
        activity = (activity if activity in
                    BotFacilities.FACILITY_ACTIVITIES
                    else BotFacilities.SELLBOT_FACTORY)
        objective = BotFacilities.normalizeObjective(activity, objective)
        facilityId = BotFacilities.facilityIdFor(activity, objective)
        return self.__cogHQActivityEntered(
            facilityDoId, activity, objective, facilityId)

    def bossEntered(self, bossDoId, activity, objective):
        """Handoff from a generated Cog boss battle."""
        if activity != BotBosses.COG_BOSS:
            return False
        objective = BotBosses.normalizeObjective(objective)
        return self.__cogHQActivityEntered(
            bossDoId, activity, objective, 0)

    def __cogHQActivityEntered(self, activityDoId, activity, objective,
                               facilityId):
        if not self.started or self.toon is None:
            return False
        if self.walker is not None:
            self.walker.destroy()
            self.walker = None
        self.__clearRoute()
        self.factoryRunId = int(activityDoId or 0)
        self.factoryActivity = activity
        self.factoryRoute = objective
        self.factoryFacilityId = int(facilityId or 0)
        self.factoryStage = 'inside'
        self.factoryUntil = 0.0
        self.factoryDeadline = 0.0
        self.factoryElevator = None
        self.factoryGroupId = 0
        self.groupFinderLeaderId = 0
        self.groupFinderStage = None
        self.groupFinderObjective = ''
        self.groupFinderDetached = True
        self.groupFinderActivity = self.factoryActivity
        self.groupFinderObjective = self.factoryRoute
        self.groupFinderActivityUntil = (
            globalClock.getFrameTime() + FACTORY_ACTIVITY_WAIT_SECONDS)
        self.activityBattle = False
        self.state = 'activityWait'
        self.__resumeLocomotion()
        return True

    def factoryFinished(self, factoryDoId, success):
        """Leave a completed/aborted factory without manufacturing task credit."""
        return self.facilityFinished(factoryDoId, success)

    def bossFinished(self, bossDoId, success):
        """Leave a boss only after its authoritative reward path completes."""
        return self.facilityFinished(bossDoId, success)

    def facilityFinished(self, facilityDoId, success):
        """Leave a facility only after its authoritative boss reward."""
        if (self.factoryRunId and int(facilityDoId or 0) !=
                int(self.factoryRunId)):
            return False
        if (not self.factoryRunId and self.state not in
                ('factory', 'activityWait', 'battle')):
            return False
        self.log.info(
            'FACTORY', '%s(%s) %s %s %s' %
            (self.toon.getName(), self.toon.doId,
             'completed' if success else 'left',
             self.factoryActivity or 'Cog facility',
             self.factoryRoute or 'route'))
        spec = self.factorySpec
        if (spec and (spec.get('cogHqArc') or spec.get('sellbotArc'))
                and spec.get('activity') == self.factoryActivity):
            try:
                self.manager.noteCogHqRun(self.toon, spec, bool(success))
            except Exception as error:
                self.log.warning('COGHQ', 'Could not record the Cog HQ run '
                                 'for %s(%s): %s' % (self.toon.getName(),
                                                     self.toon.doId, error))
        self.factorySpec = None
        self.factoryRunId = 0
        self.factoryStage = None
        self.factoryRoute = ''
        self.factoryNewbieLaff = 0
        self.factoryActivity = ''
        self.factoryFacilityId = 0
        self.groupFinderDetached = False
        self.groupFinderActivity = ''
        self.groupFinderObjective = ''
        self.groupFinderActivityUntil = 0.0
        self.activityBattle = False
        self.__refreshTaskPoi()
        restoreLaff = self.toon.getHp() <= 0
        self.__returnToPlayground(restoreLaff=restoreLaff)
        return True

    def readyForPlayerSummon(self, playerId=0):
        """Whether open SpeedChat may pull this bot into player assistance."""
        if not self.started or self.toon is None:
            return False
        if self.isAfk():
            return False
        if self.state == 'helpTravel' and self.travelPlayerId == playerId:
            return False
        interruptible = self.isInterruptible()
        # Street-duty bots are visible bystanders.  They may abandon an
        # unstarted Cog approach to answer a nearby player's public help call.
        if self.state == 'hunt' and self.toon.getBattleId() == 0:
            interruptible = True
        if not interruptible:
            return False
        if self.state in ('battle', 'building', 'heal', 'helpReserved',
                          'helpRun'):
            return False
        if self.helpRequester is not None or self.helpStage is not None:
            return False
        if self.needsHealing():
            return False
        # Playground-only helpers do not make autonomous gag-shop trips.  Top
        # them up at recruitment time instead so a bot never becomes
        # permanently unrecruitable after spending its pouch on a player.
        if getattr(self.manager, 'playgroundOnly', False):
            try:
                if BotQuests.needsGagRestock(self.toon):
                    BotQuests.restockGagsStrongestFirst(self.toon)
            except Exception:
                return False
        try:
            if BotQuests.needsGagRestock(self.toon):
                return False
        except Exception:
            return False
        try:
            return self.toon.getBattleId() == 0 and self.toon.getHp() > 0
        except Exception:
            return False

    def answerPlayerSummon(self, playerId):
        """Answer an open help call by starting a persistent companion session."""
        if getattr(self.manager, 'wantCompanions', False):
            return self.beginCompanion(playerId, source='summon')
        player = self.manager.air.doId2do.get(playerId)
        if player is None or player.isDeleted() or not self.readyForPlayerSummon(playerId):
            return False
        self.__beginHelpTravel(playerId)
        return True

    def __companionDeadline(self, now):
        """Return the expiry timestamp, or zero for an indefinite session."""
        seconds = max(0.0, float(getattr(
            self.manager, 'companionSessionSeconds', 0.0)))
        return now + seconds if seconds else 0.0

    def beginCompanion(self, playerId, source='chat', sayBusy=True):
        """Attach this bot to a player until dismissed or the session expires.

        ``sayBusy`` is False when an automatic retry is driving this.  The
        friend-recruitment retry re-enters here once a second for minutes, and
        a bot that answers "I'm busy" on every one of those attempts whispers
        the player a hundred times over.  The player is told once, by the
        attempt they actually triggered; the retries wait in silence.
        """
        player = self.manager.air.doId2do.get(playerId)
        if (player is None or player.isDeleted() or player.getHp() <= 0
                or not self.manager.isPublicZone(player.zoneId)):
            return False
        if self.companionPlayerId == playerId:
            return self.resumeCompanion(playerId, recall=True)
        if not self.readyForPlayerSummon(playerId):
            if sayBusy:
                self.__sayHelp(playerId, 'busy')
            return False
        if not self.manager.claimCompanion(self, playerId):
            return False

        now = globalClock.getFrameTime()
        self.__clearHelpConversation()
        self.__clearRoute()
        self.streetTourUntil = 0.0
        self.huntBranch = None
        self.huntSpec = None
        self.huntBuildingSpec = None
        self.buildingCoverage = None
        self.huntSuit = None
        self.huntTarget = None
        self.huntRoute = None
        self.huntLeg = 0
        self.travelStage = None
        self.travelPlayerId = 0
        self.companionPlayerId = playerId
        self.companionUntil = self.__companionDeadline(now)
        self.companionMissingSince = 0.0
        self.companionRecallAt = 0.0
        self.companionPaused = False
        self.companionBattle = False
        self.companionBuilding = False
        self.companionWaitingZone = 0
        self.companionRoute = None
        self.companionRouteLeg = 0
        self.companionRouteTarget = None
        self.companionRepathAt = 0.0
        self.companionFarSince = 0.0
        self.companionStuckSince = 0.0
        self.__clearCompanionCrossing()
        self.state = 'companion'

        # A call for help should be answered by a Toon that runs over, not one
        # that vanishes and reappears through a teleport hole.  Following is the
        # normal entry point even when the player is across the block: the
        # follow logic below runs the street graph to close the gap, and only an
        # unreachable player (another hood, no walkable route) falls back to the
        # ordinary friends-list teleport.
        self.companionStage = 'following'
        self.companionStageUntil = 0.0
        self.__resumeLocomotion()
        # Agreeing to follow means becoming friends: it is what lets a stranded
        # companion teleport back to the player instead of falling behind
        # forever, and it stops the player's own friend requests from bouncing.
        self.manager.befriendCompanionPlayer(self, playerId)
        self.whisperSpeedChatTo(playerId, 508)
        self.log.info('COMPANION', '%s(%s) began following player %s via %s' %
                      (self.toon.getName(), self.toon.doId, playerId, source))
        return True

    def pauseCompanion(self, playerId):
        if self.companionPlayerId != playerId:
            return False
        self.companionPaused = True
        self.companionStage = 'paused'
        self.companionStageUntil = 0.0
        self.companionRoute = None
        self.__resetLocalNavigation()
        if self.walker is not None:
            self.walker.setInputs()
        self.whisperSpeedChatTo(playerId, 3)
        return True

    def resumeCompanion(self, playerId, recall=False,
                        preservePause=False, announce=True):
        if self.companionPlayerId != playerId:
            return False
        player = self.manager.air.doId2do.get(playerId)
        if player is None or player.isDeleted() or player.getHp() <= 0:
            return False
        keepPaused = bool(preservePause and self.companionPaused)
        self.companionUntil = self.__companionDeadline(
            globalClock.getFrameTime())
        self.companionPaused = keepPaused
        self.companionMissingSince = 0.0
        self.companionWaitingZone = 0
        self.companionRoute = None
        self.companionRouteLeg = 0
        self.companionFarSince = 0.0
        self.companionStuckSince = 0.0
        self.__clearCompanionCrossing()
        self.__resetLocalNavigation()
        # A command received during a battle, building, or active heal changes
        # the pending companion preference without tearing down that committed
        # activity.  A finished heal has healStage == None and may safely hand
        # control back to the companion state here.
        activeHeal = self.state == 'heal' and self.healStage is not None
        if self.state not in ('battle', 'building') and not activeHeal:
            self.state = 'companion'
            if keepPaused:
                self.companionStage = 'paused'
                self.companionStageUntil = 0.0
            elif recall or not self.manager.sameLocalArea(self.toon, player):
                # "Follow me again" from across the hood is a run, not a blink.
                self.__catchUpToCompanion(globalClock.getFrameTime(), player)
            else:
                self.companionStage = 'following'
                self.companionStageUntil = 0.0
        if announce:
            self.whisperSpeedChatTo(playerId, 1000)
        return True

    def __resumeCompanionAfterHeal(self, playerId):
        """Finish a healing detour without leaking a stale reservation."""
        if self.resumeCompanion(playerId, recall=True, preservePause=True,
                                announce=False):
            return True
        if self.companionPlayerId == playerId:
            self.endCompanion(playerId, reason='playerUnavailableAfterHeal',
                              say=False)
        return False

    def endCompanion(self, playerId=0, reason='ended', say=False):
        if playerId and self.companionPlayerId != playerId:
            return False
        oldPlayerId = self.companionPlayerId
        if not oldPlayerId:
            return False
        if say:
            self.whisperSpeedChatTo(oldPlayerId, 500)
        if self.state == 'battle':
            # Let the current battle finish, then use the ordinary one-shot
            # assistance return path rather than dropping into autonomous hunt
            # logic with no hunt target.
            self.assistingBattle = True
        elif self.state == 'heal':
            # A companion heal uses an afterHeal callback to recall the player.
            # Dismissing during that detour must remove both possible copies of
            # the callback or __finishHeal would return early into no state.
            self.afterHeal = None
            self.healFinishedContinuation = None
        self.manager.releaseCompanion(self, oldPlayerId)
        self.companionPlayerId = 0
        self.companionStage = None
        self.companionUntil = 0.0
        self.companionStageUntil = 0.0
        self.companionMissingSince = 0.0
        self.companionRecallAt = 0.0
        self.companionPaused = False
        self.companionBattle = False
        self.companionBuilding = False
        self.companionWaitingZone = 0
        self.companionRoute = None
        self.companionRouteLeg = 0
        self.companionRouteTarget = None
        self.companionFarSince = 0.0
        self.companionStuckSince = 0.0
        self.__clearCompanionCrossing()
        self.__resetLocalNavigation()
        self.log.info('COMPANION', '%s(%s) ended player %s session (%s)' %
                      (self.toon.getName(), self.toon.doId,
                       oldPlayerId, reason))
        if self.state == 'companion':
            self.__returnToPlayground(restoreLaff=False)
        return True

    def __distanceTo(self, target):
        pos = self.toon.getPos()
        return math.hypot(target[0] - pos[0], target[1] - pos[1])

    def __hoodOf(self, zoneId):
        try:
            return ZoneUtil.getCanonicalHoodId(zoneId)
        except Exception:
            return None

    def __catchUpToCompanion(self, now, player=None):
        """Close a gap the ordinary follow step cannot cross, on foot.

        A companion that pops out of existence and reappears beside you is the
        most artificial thing an AI Toon can do, so this never teleports while
        a walkable crossing exists.  Another block, or the playground, is
        reached the way a player reaches it: run to the tunnel, step through,
        keep running.  Only a genuinely unreachable player (another hood, or a
        street whose graph will not route) falls back to the friends-list
        teleport -- and only between actual friends.
        """
        if player is None:
            player = self.manager.air.doId2do.get(self.companionPlayerId)
        if player is None or player.isDeleted():
            return False
        if self.manager.sameLocalArea(self.toon, player):
            # Already on this block; the normal follow step does the running.
            self.companionStage = 'following'
            self.companionStageUntil = 0.0
            self.__clearCompanionCrossing()
            self.__resumeLocomotion()
            return True
        if self.companionCrossStage is not None and now < self.companionCrossDeadline:
            return True     # a crossing is already under way
        if now < self.companionRecallAt:
            return False
        self.companionRecallAt = now + COMPANION_RECALL_COOLDOWN

        botZone = self.toon.zoneId
        playerZone = player.zoneId
        if self.__hoodOf(botZone) != self.__hoodOf(playerZone):
            # Nothing to run along between hoods.  In practice a player is
            # standing in front of the bot when they ask for help, so this is
            # the rare tail rather than the normal path.
            return self.__teleportToCompanion(now, player)

        botBranch = self.manager.canonicalStreetBranch(botZone)
        playerBranch = self.manager.canonicalStreetBranch(playerZone)
        if botBranch is not None:
            # On a street and the player is not: leave the way it came in.
            # Street A -> street B chains through the playground, exactly as a
            # player would have to walk it.
            return self.__beginCompanionExit(now, botBranch)
        if playerBranch is not None:
            # In the playground with the player out on a street: run to that
            # street's tunnel and step out onto the block.
            return self.__beginCompanionEntry(now, playerBranch)
        # Same hood, neither on a street, but not the same local area: two
        # different playground-side zones with no route between them.
        return self.__teleportToCompanion(now, player)

    def __clearCompanionCrossing(self):
        self.companionCrossStage = None
        self.companionCrossBranch = None
        self.companionCrossRoute = None
        self.companionCrossLeg = 0
        self.companionCrossDeadline = 0.0

    def __beginCompanionExit(self, now, branch):
        """Run to this street's tunnel so the bot can follow into the hood."""
        _name, tunnelPoi = self.__tunnelDataForBranch(branch)
        exitInfo = self.manager.streetExitRoute(
            branch, tuple(self.toon.getPos()),
            preferredZone=tunnelPoi.get('targetZone'))
        if exitInfo is None:
            return self.__teleportToCompanion(now)
        self.companionStage = 'crossing'
        self.companionCrossStage = 'toExit'
        self.companionCrossBranch = branch
        self.companionCrossRoute = self.__offsetStreetRoute(
            exitInfo[0], fromPos=tuple(self.toon.getPos()))
        self.companionCrossLeg = 0
        self.companionCrossDeadline = now + COMPANION_CROSS_SECONDS
        self.companionRoute = None
        self.__resetLocalNavigation()
        self.__resumeLocomotion()
        self.__sayHelp(self.companionPlayerId, 'onMyWay')
        self.log.info('COMPANION', '%s(%s) is running to street %s\'s tunnel to '
                      'follow player %s' %
                      (self.toon.getName(), self.toon.doId, branch,
                       self.companionPlayerId))
        return True

    def __beginCompanionEntry(self, now, branch):
        """Run to the playground tunnel that leads to the player's street."""
        _name, tunnelPoi = self.__tunnelDataForBranch(branch)
        tunnelPos = tuple(tunnelPoi.get('pos', ()))
        if len(tunnelPos) != 3:
            return self.__teleportToCompanion(now)
        self.companionStage = 'crossing'
        self.companionCrossStage = 'toTunnel'
        self.companionCrossBranch = branch
        self.companionCrossRoute = [(None, tunnelPos)]
        self.companionCrossLeg = 0
        self.companionCrossDeadline = now + COMPANION_CROSS_SECONDS
        self.companionRoute = None
        self.__resetLocalNavigation()
        self.__resumeLocomotion()
        self.__sayHelp(self.companionPlayerId, 'onMyWay')
        self.log.info('COMPANION', '%s(%s) is running to the tunnel for street '
                      '%s to follow player %s' %
                      (self.toon.getName(), self.toon.doId, branch,
                       self.companionPlayerId))
        return True

    def __teleportToCompanion(self, now, player=None):
        """Last resort only: the ordinary friends-list teleport.

        Reached when there is no walkable crossing at all.  A bot that is not
        actually on the player's friends list has no player-legal way to make
        the trip, so it says so and the session ends rather than the bot
        materialising somewhere a player could never have reached it from.
        """
        playerId = self.companionPlayerId
        if player is None:
            player = self.manager.air.doId2do.get(playerId)
        if player is None or not self.manager.isPublicZone(player.zoneId):
            # Inside a shop, an estate, or a Cog interior.  A player walks in
            # through the door; there is nothing to land on in there, so wait
            # outside for them the way the follow logic already does.
            self.companionStage = 'waitingOutside'
            self.companionWaitingZone = self.toon.zoneId
            self.__clearCompanionCrossing()
            if self.walker is not None:
                self.walker.setInputs()
            return False
        if not self.manager.areFriends(self.toon.doId, playerId):
            self.__sayHelp(playerId, 'cannotReach')
            self.log.info('COMPANION', '%s(%s) cannot reach player %s on foot '
                          'and is not on their friends list' %
                          (self.toon.getName(), self.toon.doId, playerId))
            self.endCompanion(playerId, reason='unreachable', say=False)
            return False
        self.__clearCompanionCrossing()
        self.companionStage = 'teleportOut'
        self.companionStageUntil = now + BotTeleport.TELEPORT_OUT_SECONDS
        self.companionRoute = None
        self.companionRouteLeg = 0
        self.__resetLocalNavigation()
        if self.walker is not None:
            self.walker.setInputs()
        BotTeleport.beginTeleportOut(self.toon)
        self.log.info('COMPANION', '%s(%s) had no walkable route to player %s '
                      'and is using the friends-list teleport' %
                      (self.toon.getName(), self.toon.doId, playerId))
        return True

    def __thinkCompanionCrossing(self, now, player):
        """Drive one on-foot tunnel crossing toward the player."""
        if now >= self.companionCrossDeadline:
            self.__clearCompanionCrossing()
            self.companionStage = 'following'
            return
        if self.manager.sameLocalArea(self.toon, player):
            # The player came back to this block while the bot was crossing.
            self.__clearCompanionCrossing()
            self.companionStage = 'following'
            self.__resetLocalNavigation()
            return

        route = self.companionCrossRoute or []
        if self.companionCrossLeg >= len(route):
            self.__stepThroughCompanionTunnel(now, player)
            return

        zoneId, target = route[self.companionCrossLeg]
        if zoneId is not None and self.toon.zoneId != zoneId:
            # Location only: a b_setParent here would drop the Toon out of the
            # street's collision scene mid-stride.
            self.toon.b_setLocation(self.toon.parentId, zoneId)
            try:
                self.toon.sendCurrentPosition()
            except Exception:
                pass
        if not self.__rebuildWalkerForZone():
            self.__clearCompanionCrossing()
            self.__teleportToCompanion(now, player)
            return

        dt = max(globalClock.getDt(), 0.0)
        walk = self.__streetStep(dt, target, navKey='companionCross',
                                 arriveDistance=STREET_LEG_ARRIVE_DISTANCE)
        if walk == WALK_ARRIVED:
            self.companionCrossLeg += 1
            if self.companionCrossLeg >= len(route):
                self.__stepThroughCompanionTunnel(now, player)
        elif walk == WALK_FAILED:
            self.__clearCompanionCrossing()
            self.__teleportToCompanion(now, player)

    def __stepThroughCompanionTunnel(self, now, player):
        """Emerge on the far side of the tunnel the bot just ran to."""
        branch = self.companionCrossBranch
        stage = self.companionCrossStage
        self.__clearCompanionCrossing()

        if stage == 'toExit':
            # Street -> playground, the same transition __finishStreetReturn
            # performs, but the session continues instead of ending.
            zone = self.homeZone or self.toon.zoneId
            if self.manager.zoneConfigFor(zone):
                self.__adoptZoneConfig(zone)
            arrival, heading = self.__playgroundTunnelArrival(branch)
            if self.walker is not None:
                self.walker.destroy()
                self.walker = None
            self.walkerCollisionZone = None
            self.toon.setPosHpr(arrival[0], arrival[1], arrival[2],
                                heading, 0.0, 0.0)
            self.toon.b_setLocation(self.toon.parentId, zone)
            self.toon.b_setParent(OTPGlobals.SPRender)
            self.huntBranch = None
            self.__reanchorToNearestNode()
        else:
            # Playground -> street, the same transition __enterStreet performs.
            _name, tunnelPoi = self.__tunnelDataForBranch(branch)
            approach = self.manager.streetPatrolEntry(
                branch, preferredZone=tunnelPoi.get('targetZone'))
            if approach is None:
                approach = self.manager.streetPatrolEntry(branch,
                                                          preferredZone=None)
            if approach is None:
                self.companionStage = 'following'
                self.__teleportToCompanion(now, player)
                return
            spawnZone, spawn, _entryRoute = approach
            if self.walker is not None:
                self.walker.destroy()
                self.walker = None
            self.walkerCollisionZone = None
            playerPos = player.getPos()
            heading = math.degrees(math.atan2(-(playerPos[0] - spawn[0]),
                                              playerPos[1] - spawn[1]))
            self.toon.setPosHpr(spawn[0], spawn[1], spawn[2], heading, 0.0, 0.0)
            self.toon.b_setLocation(self.toon.parentId, spawnZone)
            self.toon.b_setParent(OTPGlobals.SPRender)
            self.huntBranch = branch

        try:
            self.toon.b_clearSmoothing()
            self.toon.sendCurrentPosition()
        except Exception:
            pass
        self.__resetLocalNavigation()
        self.__resumeLocomotion()
        if not self.__rebuildWalkerForZone(recoverSpawn=True):
            self.companionStage = 'following'
            self.__teleportToCompanion(now, player)
            return
        self.companionStage = 'following'
        self.companionRecallAt = 0.0
        # Still not beside them (street A -> street B crosses two tunnels), so
        # queue the next leg of the crossing right away.
        if not self.manager.sameLocalArea(self.toon, player):
            self.__catchUpToCompanion(now, player)

    def __arriveBesideCompanion(self, player, now):
        if self.walker is not None:
            self.walker.destroy()
            self.walker = None
        target = player.getPos()
        angle = random.uniform(0.0, 2.0 * math.pi)
        distance = random.uniform(5.5, 8.5)
        spawn = (target[0] + math.cos(angle) * distance,
                 target[1] + math.sin(angle) * distance,
                 target[2])
        heading = math.degrees(math.atan2(-(target[0] - spawn[0]),
                                           target[1] - spawn[1]))
        BotTeleport.arriveAt(self.toon, player.zoneId, spawn, heading)
        BotTeleport.sendTeleportGreeting(self.toon, player.doId)
        zoneConfig = self.manager.zoneConfigFor(player.zoneId)
        if zoneConfig:
            # Recovery waypoints must belong to the arrival zone.  Keeping the
            # old playground graph here could relocate an invalid spawn to a
            # coordinate from the bot's previous hood.
            self.__adoptZoneConfig(player.zoneId)
            if self.__tryCreateWalker(zoneConfig, recoverSpawn=True):
                try:
                    self.toon.sendCurrentPosition()
                except Exception:
                    pass
        self.companionStage = 'settling'
        self.companionStageUntil = now + BotTeleport.TELEPORT_IN_SECONDS
        self.companionMissingSince = 0.0
        self.companionWaitingZone = 0

    def __boardCompanionBuilding(self, elevator):
        if not self.manager.boardCogBuilding(self, elevator):
            return False
        self.__clearRoute()
        if self.walker is not None:
            self.walker.setInputs()
        self.state = 'building'
        self.companionBuilding = True
        self.buildingElevator = elevator
        self.buildingDoId = int(getattr(elevator, 'bldgDoId', 0) or 0)
        self.buildingInteriorId = 0
        self.buildingTarget = None
        now = globalClock.getFrameTime()
        self.buildingDeadline = now + BUILDING_BOARD_SECONDS
        self.buildingTransitUntil = 0.0
        self.__setBuildingStage('boarded')
        self.log.info('COMPANION', '%s(%s) boarded building %s with player %s' %
                      (self.toon.getName(), self.toon.doId,
                       getattr(elevator, 'doId', '?'),
                       self.companionPlayerId))
        return True

    def __thinkCompanion(self, now):
        playerId = self.companionPlayerId
        player = self.manager.air.doId2do.get(playerId)
        if self.companionUntil and now >= self.companionUntil:
            self.endCompanion(reason='timeout', say=True)
            return
        if player is None or player.isDeleted() or player.getHp() <= 0:
            if not self.companionMissingSince:
                self.companionMissingSince = now
            elif now - self.companionMissingSince >= COMPANION_MISSING_LIMIT:
                self.endCompanion(reason='playerUnavailable', say=False)
            return
        if self.companionStage == 'teleportOut':
            if now >= self.companionStageUntil:
                if self.manager.isPublicZone(player.zoneId):
                    self.__arriveBesideCompanion(player, now)
                else:
                    # The player entered a private/teleport-disabled interior
                    # while the outbound animation was playing.  Keep the bot
                    # at its last public location and restore a normal pose
                    # until the player returns instead of leaving it frozen in
                    # TeleportOut.
                    self.companionStage = 'waitingOutside'
                    self.companionWaitingZone = self.toon.zoneId
                    self.__resumeLocomotion()
            return
        if self.companionStage == 'settling':
            if now < self.companionStageUntil:
                return
            self.companionStage = 'following'
        if self.companionStage == 'crossing':
            self.__thinkCompanionCrossing(now, player)
            return
        if self.companionPaused or self.companionStage == 'paused':
            self.companionStage = 'paused'
            if self.walker is not None:
                self.walker.setInputs()
            if self.toon.zoneId == player.zoneId:
                self.__faceToward(player.getPos())
            return

        if not self.manager.isPublicZone(player.zoneId):
            self.companionStage = 'waitingOutside'
            self.companionWaitingZone = self.toon.zoneId
            if self.walker is not None:
                self.walker.setInputs()
            return
        if self.companionStage == 'waitingOutside':
            self.__catchUpToCompanion(now, player)
            return

        playerBranch = self.manager.canonicalStreetBranch(player.zoneId)
        if not self.manager.sameLocalArea(self.toon, player):
            # The player left this block.  Follow them through the tunnel on
            # foot rather than blinking to wherever they went.
            if not self.companionMissingSince:
                self.companionMissingSince = now
            elif now - self.companionMissingSince >= COMPANION_ZONE_GRACE:
                self.companionMissingSince = 0.0
                self.__catchUpToCompanion(now, player)
            return
        self.companionMissingSince = 0.0

        target = player.getPos()
        distance = self.__distanceTo(target)
        if (self.needsHealing()
                and getattr(self.manager, 'wantBotHealing', False)
                and now >= self.healCooldownUntil):
            self.whisperSpeedChatTo(playerId, 1414)
            self.beginHeal(afterHeal=lambda: self.__resumeCompanionAfterHeal(
                playerId))
            return
        elevator = self.manager.findCompanionBuildingElevator(playerId,
                                                               self.toon)
        if elevator is not None and distance <= 35.0:
            if self.__boardCompanionBuilding(elevator):
                return
        if player.getBattleId() and distance <= 35.0:
            # Within 35 units the companion is standing beside the player, so
            # this is a visgroup crossing inside one collision world: location
            # only, never a reparent (see __startHuntBattle).
            if self.toon.zoneId != player.zoneId:
                self.toon.b_setLocation(self.toon.parentId, player.zoneId)
            if self.__joinPlayerBattle(player):
                return

        catchup = getattr(self.manager, 'companionCatchupDistance',
                          COMPANION_CATCHUP_DISTANCE)
        followDistance = getattr(self.manager, 'companionFollowDistance',
                                 COMPANION_FOLLOW_DISTANCE)
        if distance >= catchup:
            # Being left behind is first a reason to run harder -- that is what
            # a friend trying to keep up does.  But a player who stays out of
            # reach this long is either faster than a Toon can run or has left
            # the bot wedged on scenery, and trailing forever while spamming
            # "wait for me" is exactly the behaviour that looked broken.  A
            # companion is always on the player's friends list now, so once it
            # has genuinely fallen behind it does what any friend does to catch
            # up: it teleports to them.
            if not self.companionFarSince:
                self.companionFarSince = now
                self.__sayHelp(playerId, 'waitForMe')
            elif now - self.companionFarSince >= COMPANION_LOST_SECONDS:
                self.companionFarSince = 0.0
                if self.__teleportToCompanion(now, player):
                    return
                # Not teleportable this instant (player stepped into a private
                # interior, etc.): keep running and try again next interval.
                self.companionFarSince = now
        elif self.companionFarSince:
            self.companionFarSince = 0.0
        if distance <= followDistance:
            if self.walker is not None:
                self.walker.setInputs()
            self.companionStuckSince = 0.0
            self.__resetLocalNavigation()
            self.__faceToward(target)
            return

        self.__resumeLocomotion()
        dt = max(globalClock.getDt(), 0.0)
        if not self.__rebuildWalkerForZone():
            # No collision scene at all: there is no walk to make here, honest
            # or otherwise.  The recall cooldown keeps a broken zone from
            # turning the fallback into a teleport loop.
            self.__teleportToCompanion(now, player)
            return

        # On a street, follow the validated suit-point graph rather than taking
        # a straight line at the player: collision alone would have the Toon
        # grinding along the front of a building instead of running the road,
        # which is not how a player crosses a block.
        branch = playerBranch
        if branch is not None:
            movedTarget = (self.companionRouteTarget is None or
                           math.hypot(target[0] - self.companionRouteTarget[0],
                                      target[1] - self.companionRouteTarget[1]) > 8.0)
            if (self.companionRoute is None or movedTarget
                    or now >= self.companionRepathAt):
                route = self.manager.streetRoute(
                    branch, self.toon.getPos(), target, player.zoneId)
                self.companionRoute = self.__offsetStreetRoute(
                    route, fromPos=tuple(self.toon.getPos())) if route else None
                self.companionRouteLeg = 0
                self.companionRouteTarget = tuple(target)
                self.companionRepathAt = now + COMPANION_REPATH_SECONDS
            if self.companionRoute:
                zoneId, legTarget = self.companionRoute[
                    min(self.companionRouteLeg,
                        len(self.companionRoute) - 1)]
                if zoneId is not None and self.toon.zoneId != zoneId:
                    # Location only: a b_setParent here would drop the Toon out
                    # of the street's collision scene mid-stride.
                    self.toon.b_setLocation(self.toon.parentId, zoneId)
                    if not self.__rebuildWalkerForZone():
                        self.__teleportToCompanion(now, player)
                        return
                walk = self.__streetStep(dt, legTarget, navKey='companionLeg')
                if walk == WALK_ARRIVED:
                    self.companionStuckSince = 0.0
                    self.companionRouteLeg += 1
                    if self.companionRouteLeg >= len(self.companionRoute):
                        self.companionRoute = None
                elif walk == WALK_FAILED:
                    self.__companionWalkFailed(now, player)
                return
            # On a street but with no usable route: fall through to the direct
            # collision walk rather than standing there.

        walk = self.__walkerStep(dt, target, followDistance, 'companionFollow')
        if walk == WALK_FAILED:
            self.__companionWalkFailed(now, player)

    def __companionWalkFailed(self, now, player):
        """A follow leg wedged.  Re-plan; teleport only if it keeps wedging.

        ``__walkerStep`` has already spent its own recovery budget by the time
        it reports a failure, but one wedged leg is normally just a bad lane
        past a mailbox -- re-routing from where the bot actually stands clears
        it.  Only a bot that cannot make a leg stick for this long has really
        run out of walkable options.
        """
        self.companionRoute = None
        self.companionRouteLeg = 0
        self.companionRouteTarget = None
        self.companionRepathAt = 0.0
        self.__resetLocalNavigation()
        if not self.companionStuckSince:
            self.companionStuckSince = now
            return
        if now - self.companionStuckSince < COMPANION_LOST_SECONDS:
            return
        self.companionStuckSince = 0.0
        self.log.info('COMPANION', '%s(%s) could not walk to player %s for %ss'
                      % (self.toon.getName(), self.toon.doId,
                         self.companionPlayerId, int(COMPANION_LOST_SECONDS)))
        self.__teleportToCompanion(now, player)

    def __beginHelpTravel(self, playerId):
        now = globalClock.getFrameTime()
        self.__clearRoute()
        self.state = 'helpTravel'
        self.travelPlayerId = playerId
        self.travelDeadline = now + HELP_TRAVEL_LIMIT
        self.travelZone = 0
        self.travelHood = 0
        self.travelTarget = None
        self.__setTravelStage('prepare')
        self.log.info('HELP', '%s(%s) is answering %s\'s call for help' %
                      (self.toon.getName(), self.toon.doId, playerId))

    def __setTravelStage(self, stage, delay=0.0):
        self.travelStage = stage
        self.travelUntil = globalClock.getFrameTime() + delay

    def __clearRoute(self):
        """Drop any queued walking route so a new activity starts clean."""
        self.tripLegs = []
        self.tripPoiName = None
        self.onFinalTripLeg = False
        self.huntPending = None
        self.targetPos = None
        self.targetNode = None
        self.recoveryStage = None
        self.recoveryOwner = None
        self.__resetLocalNavigation()
        if self.walker is not None:
            self.walker.setInputs()

    def needsHealing(self):
        maxHp = self.toon.getMaxHp()
        return maxHp > 0 and self.toon.getHp() < maxHp * HEAL_LAFF_RATIO

    def canBeTeleportedTo(self):
        """Whether a player may teleport to this bot right now.

        The bot's zone is checked by the manager (interiors are not public);
        this covers the states where the Toon is mid-transit and about to stop
        being where it currently appears to be, which would land the visitor
        somewhere the bot has already left.
        """
        if self.state == 'helpTravel' and self.travelStage == 'teleportOut':
            return False
        if self.state == 'companion' and self.companionStage == 'teleportOut':
            return False
        if self.state == 'heal' and self.healStage == 'arrive':
            return False
        if self.state == 'streetReturn' and self.returnStage == 'teleportOut':
            return False
        # A door/fishing movie owns the Toon's position and animation, and a
        # building interior is not somewhere a visitor can be dropped into.
        return self.state not in ('visit', 'fishing', 'building')

    def __thinkHelpTravel(self, now):
        if now > self.travelDeadline:
            self.__endHelpTravel('gaveUp')
            return
        player = self.manager.air.doId2do.get(self.travelPlayerId)
        if player is None or player.isDeleted() or player.getHp() <= 0:
            self.__endHelpTravel(None)
            return
        if now < self.travelUntil:
            return

        stage = self.travelStage
        if stage == 'prepare':
            self.__travel_prepare(now)
        elif stage == 'query':
            # Reaching the timer without a response means the client never
            # answered; silence is not a refusal, but it is not an invitation.
            self.__endHelpTravel('noAnswer')
        elif stage == 'teleportOut':
            self.__travel_arrive(now)
        elif stage == 'approach':
            self.__travel_approach(now, player)
        else:
            self.__endHelpTravel(None)

    def __travel_prepare(self, now):
        playerId = self.travelPlayerId
        if self.needsHealing():
            self.__sayHelp(playerId, 'needHeal')
            self.beginHeal(afterHeal=lambda: self.__resumeHelpTravel(playerId))
            return
        if BotQuests.needsGagRestock(self.toon):
            if self.__tryRestockForHelp(playerId):
                return
        self.__sayHelp(playerId, 'onMyWay')
        self.__travel_sendQuery()

    def __travel_sendQuery(self):
        if not BotTeleport.sendTeleportQuery(self.toon, self.travelPlayerId):
            self.__endHelpTravel('noAnswer')
            return
        self.__setTravelStage('query', BotTeleport.QUERY_TIMEOUT_SECONDS)

    def __tryRestockForHelp(self, playerId):
        """Detour through the gag shop, resuming the trip afterwards."""
        poiName = None
        for name in self.pois:
            if 'gag' in name.lower() and self.__poiIsVisitable(name):
                poiName = name
                break
        if poiName is None:
            return False
        self.__sayHelp(playerId, 'needGags')
        self.afterVisit = lambda: self.__resumeHelpTravel(playerId)
        if not self.__beginVisit(poiName):
            self.afterVisit = None
            return False
        return True

    def __resumeHelpTravel(self, playerId):
        """Re-enter the trip after a heal or gag-shop detour finished."""
        player = self.manager.air.doId2do.get(playerId)
        if player is None or player.isDeleted():
            return
        self.__clearRoute()
        self.state = 'helpTravel'
        self.travelPlayerId = playerId
        self.travelDeadline = globalClock.getFrameTime() + HELP_TRAVEL_LIMIT
        self.__sayHelp(playerId, 'ready')
        self.__travel_sendQuery()

    def handleTeleportResponse(self, playerId, available, shardId,
                               hoodId, zoneId):
        """Receive the player's client answer to our teleport query."""
        if (self.state != 'helpTravel' or self.travelStage != 'query'
                or self.travelPlayerId != playerId):
            return
        if available != BotTeleport.AVAILABLE:
            self.log.info('TELEPORT', '%s(%s) cannot reach %s: %s' %
                          (self.toon.getName(), self.toon.doId, playerId,
                           BotTeleport.describeRefusal(available)))
            self.__endHelpTravel('cannotReach')
            return
        self.travelHood = hoodId
        self.travelZone = zoneId
        # The client answered with its real hood/zone; play the outbound
        # teleport now and land when the animation would have finished.
        BotTeleport.beginTeleportOut(self.toon)
        self.__setTravelStage('teleportOut', BotTeleport.TELEPORT_OUT_SECONDS)
        self.log.info('TELEPORT', '%s(%s) is teleporting to %s in zone %s' %
                      (self.toon.getName(), self.toon.doId, playerId, zoneId))

    def __travel_arrive(self, now):
        player = self.manager.air.doId2do.get(self.travelPlayerId)
        if player is None or player.isDeleted():
            self.__endHelpTravel(None)
            return
        # Prefer the player's live zone over the one they answered with: they
        # may have walked through a tunnel during the teleport animation.
        zoneId = player.zoneId or self.travelZone
        pos = player.getPos()
        angle = random.uniform(0.0, 2.0 * math.pi)
        distance = random.uniform(6.0, 11.0)
        spawn = (pos[0] + math.cos(angle) * distance,
                 pos[1] + math.sin(angle) * distance,
                 pos[2])
        heading = math.degrees(math.atan2(-(pos[0] - spawn[0]),
                                          pos[1] - spawn[1]))
        if self.walker is not None:
            self.walker.destroy()
            self.walker = None
        BotTeleport.arriveAt(self.toon, zoneId, spawn, heading)
        BotTeleport.sendTeleportGreeting(self.toon, self.travelPlayerId)
        self.travelZone = zoneId
        self.walkerCollisionZone = None
        # Build a walker for wherever the teleport landed.  The bot arrives
        # close to the player and only has to close the last stretch, so it
        # walks it under collision instead of clipping the fence on the way;
        # if it wedges, __walkerStep reports the failure and the trip ends
        # rather than the bot sliding through the scenery.
        self.__rebuildWalkerForZone(recoverSpawn=True)
        self.__setTravelStage('approach', BotTeleport.TELEPORT_IN_SECONDS)
        self.travelDeadline = min(
            self.travelDeadline,
            now + BotTeleport.TELEPORT_IN_SECONDS + HELP_APPROACH_SECONDS)
        self.__sayHelp(self.travelPlayerId, 'arrived')

    def __travel_approach(self, now, player):
        """Walk to the player, then join whatever fight they are in."""
        if self.__joinPlayerBattle(player):
            return
        if player.zoneId != self.toon.zoneId:
            # They left the zone (tunnel, building, teleport of their own).
            self.__endHelpTravel('gaveUp')
            return
        self.__resumeLocomotion()
        dt = max(globalClock.getDt(), 0.0)
        target = player.getPos()
        pos = self.toon.getPos()
        if math.hypot(target[0] - pos[0], target[1] - pos[1]) <= HELP_ARRIVE_DISTANCE:
            # Standing with them and still no battle: wait it out here rather
            # than walking in circles, until the trip deadline expires.
            self.__faceToward(target)
            return
        if not self.__rebuildWalkerForZone():
            self.__endHelpTravel('cannotReach')
            return
        if self.__streetStep(dt, target, navKey='helpApproach',
                             arriveDistance=HELP_ARRIVE_DISTANCE) == WALK_FAILED:
            # Wedged on the way in and out of recovery attempts.  Say so
            # instead of standing against a wall until the deadline.
            self.__endHelpTravel('cannotReach')

    def __joinPlayerBattle(self, player):
        """Join the player's battle if they are in one; True when joined."""
        battleId = 0
        try:
            battleId = player.getBattleId()
        except Exception:
            return False
        if not battleId:
            return False
        battle = self.manager.air.doId2do.get(battleId)
        if battle is None:
            return False
        if not self.manager.joinPlayerBattle(self, battle):
            return False
        isCompanion = self.companionPlayerId == player.doId
        self.assistingBattle = not isCompanion
        self.companionBattle = isCompanion
        self.state = 'battle'
        self.sawBattle = False
        self.battleGraceUntil = globalClock.getFrameTime() + 8.0
        self.travelStage = None
        self.log.info('COMPANION' if isCompanion else 'HELP',
                      '%s(%s) joined %s\'s battle %s' %
                      (self.toon.getName(), self.toon.doId,
                       player.doId, battleId))
        return True

    def __endHelpTravel(self, sayKey):
        playerId = self.travelPlayerId
        if sayKey and playerId:
            self.__sayHelp(playerId, sayKey)
        self.travelStage = None
        self.travelPlayerId = 0
        self.travelZone = 0
        self.travelHood = 0
        self.travelTarget = None
        if self.state == 'helpTravel':
            self.__returnToPlayground(restoreLaff=False)

    # ------------------------------------------------------------------ #
    # Cog buildings ('building' state)
    #
    # A bot walks to a Cog building's front door, boards the exterior
    # elevator like a player, and from then on the building's own server FSMs
    # drive it: DistributedSuitInteriorAI answers on the bot's behalf (see
    # toontown.bots.BotBuildings) and the floor battles are handled by the
    # existing bot battle support.  The brain's remaining job is to walk in,
    # stay put while inside, and notice when the run has ended.

    def readyForBuilding(self):
        """Whether this bot is in shape to take on a Cog building."""
        maxHp = self.toon.getMaxHp()
        if maxHp <= 0 or self.toon.getHp() < maxHp * BUILDING_LAFF_RATIO:
            return False
        return not BotQuests.needsGagRestock(self.toon)

    def readyForBuildingInvite(self):
        if self.state not in ('idle', 'move', 'hunt'):
            return False
        if self.isAfk():
            return False
        if self.companionPlayerId or self.groupFinderLeaderId or self.socialGroupId:
            return False
        try:
            return self.readyForBuilding()
        except Exception:
            return False


    def joinBuildingGroup(self, building, elevator, target, doorZone):
        """Walk over and join an AI/real-player recruitment group."""
        if not self.readyForBuildingInvite():
            return False
        branch = None
        try:
            branch = ZoneUtil.getBranchZone(self.toon.zoneId)
        except Exception:
            pass
        block = getattr(building, 'block', None)
        if isinstance(block, (tuple, list)):
            block = block[0] if block else None
        route = (self.manager.streetBuildingRoute(
            branch, block, tuple(self.toon.getPos()), tuple(target),
            toZone=doorZone)
                 if branch is not None else None)
        if route is None:
            return False
        # This helper is already standing in the same street collision world.
        # Keep that live walker for the route to the elevator.  Destroying it
        # here made every route leg report WALK_FAILED immediately, so helpers
        # never actually walked to the building.  Validate it before clearing
        # the helper's current route, so a rare world-load failure is harmless.
        if not self.__rebuildWalkerForZone():
            return False
        self.__clearHelpConversation()
        self.__clearRoute()
        self.walker.setInputs()
        self.state = 'building'
        self.huntBranch = branch
        self.huntSuit = None
        self.buildingElevator = elevator
        self.buildingDoId = getattr(building, 'doId', 0)
        self.buildingInteriorId = 0
        self.buildingTarget = tuple(target)
        self.buildingDoorZone = doorZone
        self.buildingGatherHeading = 0.0
        self.buildingApproachReplans = 0
        self.buildingSkipRecruit = True
        self.buildingTaskRun = False
        self.buildingCoverage = None
        self.buildingGroupId = 0
        self.buildingGroupHasHuman = False
        self.__setHuntRoute(route, self.buildingTarget)
        self.buildingDeadline = globalClock.getFrameTime() + BUILDING_APPROACH_SECONDS
        self.__setBuildingStage('approach')
        self.saySpeedChat(random.choice((1, 508, 1416)))
        return True

    def answerFriendBuildingCall(self, building, elevator, target, doorZone,
                                 callerPos):
        """Teleport in beside a friend's Cog building and join their team.

        A friend that whispered for help is usually a street or a playground
        away, so the bot makes the ordinary friends-list-style hop to the door
        and then drops into the exact ``joinBuildingGroup`` path a nearby
        recruit uses.  The manager has already checked this bot is free, in the
        same hood, and that the elevator has room; anything that still goes
        wrong just aborts the trip rather than stranding a walkerless bot.
        """
        if not self.readyForBuildingInvite():
            return False
        if elevator is None or elevator.isDeleted() or not target:
            return False
        try:
            # ``target`` is always the door's 3-tuple, so it doubles as the
            # arrival anchor when the manager did not pass a separate point.
            anchor = callerPos if callerPos else target
            angle = random.uniform(0.0, 2.0 * math.pi)
            distance = random.uniform(6.0, 10.0)
            spawn = (anchor[0] + math.cos(angle) * distance,
                     anchor[1] + math.sin(angle) * distance,
                     anchor[2])
            heading = math.degrees(math.atan2(-(target[0] - spawn[0]),
                                              target[1] - spawn[1]))
            if self.walker is not None:
                self.walker.destroy()
                self.walker = None
            # Land in the building's exterior zone (same pattern as a help-run
            # teleport arrival) so getBranchZone matches and the join route can
            # be planned from where we actually stand.
            BotTeleport.arriveAt(self.toon, doorZone, spawn, heading)
            self.walkerCollisionZone = None
            self.__rebuildWalkerForZone(recoverSpawn=True)
        except Exception as e:
            self.log.warning('FRIEND', '%s(%s) could not teleport to a friend\'s '
                             'Cog building: %s' %
                             (self.toon.getName(), self.toon.doId, e))
            self.__returnToPlayground(restoreLaff=False)
            return False
        self.saySpeedChat(random.choice((1, 206, 1000)))  # Yes / on my way / go!
        if self.joinBuildingGroup(building, elevator, target, doorZone):
            self.log.info('FRIEND', '%s(%s) teleported in to help a friend take '
                          'on a Cog building' %
                          (self.toon.getName(), self.toon.doId))
            return True
        # Landed but could not plan a route to the door: go home cleanly.
        self.__returnToPlayground(restoreLaff=False)
        return False

    def __beginBuildingRecruit(self, now):
        # Only the reserved leader may advertise here.  Helpers bypass recruit
        # and board directly; this guard also cleans up any legacy/exceptional
        # duplicate leader before it can stand on the apron forever.
        if not self.manager.claimBuildingElevator(
                self, self.buildingElevator):
            self.log.info('BLDG', '%s(%s) yielded an already claimed Cog '
                          'building elevator' %
                          (self.toon.getName(), self.toon.doId))
            self.__leaveBuilding()
            return
        self.buildingRecruitStarted = now
        self.buildingRecruitChatAt = now
        self.__setBuildingStage('recruit')
        if self.walker is not None:
            self.walker.setInputs()
        # Wait out front standing rather than sitting: the 'Sit' pose floats on
        # open pavement (see ``want-bot-ground-sit``).  The recruit chat and the
        # gathering crowd already read as "waiting for a team".
        if getattr(self.manager, 'wantBotGroundSit', False):
            self.toon.b_setAnimState('SitStart', 1.0)
        else:
            self.__resumeLocomotion()
        if self.buildingTaskRun:
            building = self.manager.air.doId2do.get(self.buildingDoId)
            floors = max(1, int(getattr(building, 'numFloors', 1) or 1))
            self.buildingGroupId = self.manager.createBotBuildingGroup(
                self, numFloors=floors, buildingDoId=self.buildingDoId,
                cogTrack=getattr(building, 'track', ''),
                gatherZone=self.buildingDoorZone,
                gatherPos=self.buildingTarget,
                gatherHeading=self.buildingGatherHeading)
            if not self.buildingGroupId:
                self.log.info('BLDG', '%s(%s) could not create its public '
                              'task-building group' %
                              (self.toon.getName(), self.toon.doId))
                self.__leaveBuilding()
                return
            self.buildingDeadline = now + BUILDING_TASK_GROUP_LIMIT
            self.buildingUntil = self.buildingDeadline
            self.saySpeedChat(random.choice((1103, 1104, 1410)))
            self.log.info('BLDG', '%s(%s) listed Cog building %s in Group '
                          'Finder; AI helpers join now and the last seat is '
                          'reserved for a player for ten minutes' %
                          (self.toon.getName(), self.toon.doId,
                           self.buildingDoId))
            return
        self.buildingUntil = now + random.uniform(*BUILDING_RECRUIT_SECONDS)
        self.manager.recruitBuildingHelpers(self, self.buildingElevator)


    def __building_recruit(self, now):
        elevator = self.buildingElevator
        if elevator is None or elevator.isDeleted():
            self.__leaveBuilding()
            return
        if (getattr(self.manager, 'wantBotGroundSit', False)
                and now - self.buildingRecruitStarted >= SOCIAL_SIT_SECONDS):
            if getattr(self.toon, 'animName', None) != 'Sit':
                self.toon.b_setAnimState('Sit', 1.0)
        recruitPulse = now >= self.buildingRecruitChatAt
        if self.buildingTaskRun:
            group = self.manager.botBuildingGroupState(self)
            if not group.get('exists'):
                self.__leaveBuilding()
                return
            if group.get('ready'):
                if not self.manager.startBotBuildingGroup(self):
                    return
                self.buildingGroupHasHuman = bool(group.get('humanHelpers'))
                gatherSeconds = (BUILDING_TASK_PLAYER_GATHER_SECONDS
                                 if self.buildingGroupHasHuman else
                                 BUILDING_TASK_AI_GATHER_SECONDS)
                self.buildingDeadline = now + max(
                    BUILDING_BOARD_SECONDS, gatherSeconds + 30.0)
                self.__resumeLocomotion()
                self.__setBuildingStage('groupGather', gatherSeconds)
                self.log.info('BLDG', '%s(%s) started its full Group Finder '
                              'team (%s real player helper(s)); gathering at '
                              'the elevator' %
                              (self.toon.getName(), self.toon.doId,
                               group.get('humanHelpers', 0)))
            elif recruitPulse:
                self.saySpeedChat(random.choice((1103, 1410, 508)))
                self.buildingRecruitChatAt = now + random.uniform(
                    *BUILDING_RECRUIT_CHAT_SECONDS)
            return
        if recruitPulse:
            # The task branch above never directly recruits; this is only the
            # lightweight leisure-building behavior.  Pull in nearby AI first,
            # then reach out to friends (their own throttle keeps this rare):
            # real-player friends get a whisper, free AI friends teleport in.
            self.saySpeedChat(random.choice((1103, 1104, 1410, 508)))
            self.buildingRecruitChatAt = now + random.uniform(
                *BUILDING_RECRUIT_CHAT_SECONDS)
            self.manager.recruitBuildingHelpers(self, elevator)
            self.manager.callFriendsForBuildingHelp(self, elevator)
        # No Cog building is ever taken on short-handed.  Board only once a real
        # team -- this bot plus enough other bots and/or real players on the
        # elevator -- has gathered.  ``partySize`` already counts every other
        # avatar aboard, so ``partySize + 1`` is the whole party.
        minGroup = max(2, int(getattr(self.manager, 'buildingMinGroupTotal',
                                      BUILDING_MIN_GROUP_TOTAL)))
        partySize = self.manager.elevatorPartySize(elevator, excludeId=self.toon.doId)
        if (partySize + 1 >= minGroup
                and now - self.buildingRecruitStarted >= BUILDING_RECRUIT_MIN_SECONDS):
            # The leader calls it and boards; the helpers it recruited are
            # already boarding off their own building routes, so the party goes
            # in together.
            self.saySpeedChat(random.choice((1104, 1000)))
            self.__resumeLocomotion()
            self.__setBuildingStage('board')
            return
        if now >= self.buildingUntil:
            # The advertising window lapsed without a full team.  Rather than
            # walking in alone to die, keep waiting out front (re-arming the
            # shorter window) until a generous overall deadline, then give up
            # and wander off -- a building can wait for another day.
            if now - self.buildingRecruitStarted < BUILDING_RECRUIT_GIVEUP_SECONDS:
                self.buildingUntil = now + random.uniform(*BUILDING_RECRUIT_SECONDS)
            else:
                self.log.info('BLDG', '%s(%s) could not gather a team for the '
                              'Cog building; leaving instead of going in alone' %
                              (self.toon.getName(), self.toon.doId))
                self.__leaveBuilding()

    def __tryEnterBuilding(self, force=False, spec=None):
        """Walk to and board a Cog building on the current street.

        ``force`` is reserved for an actual BuildingQuest.  Leisure building
        runs still use the configured chance.  The exterior visibility zone is
        carried through the street route so the Toon crosses each block exactly
        as a player does instead of ghost-walking to a door in the wrong zone.
        """
        manager = self.manager
        if not getattr(manager, 'wantBuildings', False):
            return False
        if not self.readyForBuilding():
            return False
        if not force and (self.isResident() or self.isCogHqCrew()):
            # Four floors of Cogs is a twenty-minute errand.  A playground's
            # permanent cast takes buildings only when an actual BuildingQuest
            # asks for one, and a Cog HQ crew Toon -- which has no task book at
            # all -- is wanted back at its facility, not on a street.
            return False
        if not force:
            # Taking on a building is a taste as much as a decision: some Toons
            # go looking for them, others would rather not.  Confidence counts
            # too -- a Toon fresh off a defeat is not walking into four floors
            # of Cogs.
            chance = getattr(manager, 'buildingChance', 0.0)
            chance *= self.activityPrefs.get(BotDecisions.BUILDING, 1.0)
            chance *= 1.0 + self.mood.get('confidence', 0.0) * 0.45
            if random.random() > max(0.0, min(1.0, chance)):
                return False
        found = manager.findCogBuilding(self, spec=spec)
        if found is None:
            return False
        building, elevator, doorPoint, doorZone, gatherHeading = found
        branch = self.huntBranch
        if branch is None:
            try:
                branch = ZoneUtil.getBranchZone(self.toon.zoneId)
            except Exception:
                branch = None
        target = (doorPoint[0], doorPoint[1], doorPoint[2])
        block = getattr(building, 'block', None)
        if isinstance(block, (tuple, list)):
            block = block[0] if block else None
        route = (manager.streetBuildingRoute(
                     branch, block, tuple(self.toon.getPos()), target,
                     toZone=doorZone)
                 if branch is not None else None)
        if route is None:
            # Refuse an unplanned shortcut even within one visibility zone.
            # The bot can patrol and retry when a route/boardable elevator
            # becomes available.
            return False

        # The bot is already walking this street with a valid branch collision
        # walker.  Preserve it when switching from hunt/patrol into the building
        # approach.  The previous destroy left the building FSM walkerless; its
        # pass-through route then skipped every leg and the later entrance check
        # correctly abandoned the run before a Group Finder listing was made.
        # Validate before clearing the current route so failure leaves the bot's
        # previous street behavior intact.
        if not self.__rebuildWalkerForZone():
            return False
        # Claim the elevator before exposing this bot as a building leader.
        # AI brains are stepped serially, so this makes selection atomic: the
        # next bot sees the claim and remains eligible to be recruited by this
        # leader instead of choosing the same building for itself.
        if not manager.claimBuildingElevator(self, elevator):
            return False
        self.__clearRoute()
        self.walker.setInputs()
        self.state = 'building'
        self.huntBranch = branch
        self.huntSuit = None
        self.buildingElevator = elevator
        self.buildingDoId = getattr(building, 'doId', 0)
        self.buildingInteriorId = 0
        self.buildingTarget = target
        self.buildingDoorZone = doorZone
        self.buildingGatherHeading = float(gatherHeading or 0.0)
        self.buildingApproachReplans = 0
        self.buildingSkipRecruit = False
        self.buildingTaskRun = bool(force and spec)
        self.buildingGroupId = 0
        self.buildingGroupHasHuman = False
        self.__setHuntRoute(route, target)
        self.buildingDeadline = (globalClock.getFrameTime() +
                                 max(BUILDING_APPROACH_SECONDS,
                                     self.huntUntil - globalClock.getFrameTime()
                                     + 10.0))
        self.__setBuildingStage('approach')
        self.saySpeedChat(random.choice((1103, 1104)))
        self.log.info('BLDG', '%s(%s) heads for a %sCog building in exterior '
                      'zone %s (%s route legs)' %
                      (self.toon.getName(), self.toon.doId,
                       'task-matching ' if spec else '', doorZone,
                       len(route) if route else 0))
        return True

    def __setBuildingStage(self, stage, delay=0.0):
        self.buildingStage = stage
        self.buildingUntil = globalClock.getFrameTime() + delay

    def __thinkBuilding(self, now):
        stage = self.buildingStage
        if stage == 'inside':
            self.__building_inside(now)
            return
        if stage == 'exit':
            # Owns its own timing, and runs after the interior is gone, so it
            # must not be cut short by the run's watchdog deadline below.
            self.__building_exit(now)
            return
        if now > self.buildingDeadline:
            self.log.info('BLDG', '%s(%s) gave up on the Cog building' %
                          (self.toon.getName(), self.toon.doId))
            self.__leaveBuilding()
            return
        if stage != 'recruit' and now < self.buildingUntil:
            return
        if stage == 'approach':
            self.__building_approach(now)
        elif stage == 'recruit':
            self.__building_recruit(now)
        elif stage == 'groupGather':
            group = self.manager.botBuildingGroupState(self)
            if not group.get('exists') or not group.get('ready'):
                self.__setBuildingStage('recruit')
            else:
                self.__setBuildingStage('board')
        elif stage == 'board':
            self.__building_board()
        elif stage == 'boarded':
            self.__building_boarded()
        else:
            self.__leaveBuilding()

    def __building_approach(self, now):
        elevator = self.buildingElevator
        if elevator is None or elevator.isDeleted():
            self.__leaveBuilding()
            return
        self.__resumeLocomotion()
        # Building approaches must always own a collision walker.  This is a
        # one-shot guard for unusual transitions (for example, a helper arriving
        # from a teleport) and deliberately leaves the run on failure instead of
        # retrying every frame and spamming the district log.
        if self.walker is None and not self.__rebuildWalkerForZone():
            self.log.info(
                'BLDG', '%s(%s) could not start a grounded walk to the Cog '
                'building; abandoning the run' %
                (self.toon.getName(), self.toon.doId))
            self.__leaveBuilding()
            return
        dt = max(globalClock.getDt(), 0.0)
        if not self.__followHuntRoute(dt):
            return

        # Hunt routes are intentionally allowed to skip an obstructed waypoint
        # because a moving Cog can be closed on directly afterward.  A fixed
        # building entrance is different: skipped legs must never be accepted
        # as "we reached the door", or the leader creates its group wherever it
        # happened to stop and the whole crew lines up in the street.  Re-plan
        # from the current position when the route ended far from the apron.
        target = self.buildingTarget
        if target is None:
            self.__leaveBuilding()
            return
        pos = self.toon.getPos()
        gap = math.hypot(target[0] - pos[0], target[1] - pos[1])
        if gap > BUILDING_APPROACH_REPLAN_DISTANCE:
            route = None
            if self.buildingApproachReplans < BUILDING_APPROACH_REPLAN_LIMIT:
                building = self.manager.air.doId2do.get(self.buildingDoId)
                block = getattr(building, 'block', None)
                if isinstance(block, (tuple, list)):
                    block = block[0] if block else None
                branch = self.huntBranch
                if branch is None:
                    try:
                        branch = ZoneUtil.getBranchZone(self.toon.zoneId)
                    except Exception:
                        branch = None
                if branch is not None and block is not None:
                    route = self.manager.streetBuildingRoute(
                        branch, block, tuple(pos), tuple(target),
                        toZone=self.buildingDoorZone)
            if route:
                self.buildingApproachReplans += 1
                self.__resetLocalNavigation()
                self.__setHuntRoute(route, target, resetDeadline=False)
                self.log.info(
                    'BLDG', '%s(%s) re-planned its building approach after '
                    'the sidewalk route ended %.1f units from the entrance' %
                    (self.toon.getName(), self.toon.doId, gap))
                return
            self.log.info(
                'BLDG', '%s(%s) could not reach the Cog building entrance '
                '(%.1f units away); abandoning it instead of recruiting in '
                'the street' %
                (self.toon.getName(), self.toon.doId, gap))
            self.__leaveBuilding()
            return

        # Close the last few feet with the collision walker.  The route's
        # pass-through tolerance is useful for corners, but the group anchor
        # itself should be the real entrance apron.
        finalWalk = self.__streetStep(
            dt, target, navKey='buildingEntrance',
            arriveDistance=BUILDING_ENTRANCE_DISTANCE)
        if finalWalk == WALK_MOVING:
            return
        if finalWalk == WALK_FAILED:
            self.log.info(
                'BLDG', '%s(%s) could not step onto the Cog building apron; '
                'abandoning it instead of starting a misplaced group' %
                (self.toon.getName(), self.toon.doId))
            self.__leaveBuilding()
            return

        # Face the actual doorway before the helpers form their shallow arc.
        # Negative local-Y slots then fall outward across the sidewalk rather
        # than into the facade or the road.
        try:
            self.toon.setH(self.buildingGatherHeading)
            self.toon.sendCurrentPosition()
        except Exception:
            pass
        if self.buildingSkipRecruit:
            self.__setBuildingStage('board')
        else:
            self.__beginBuildingRecruit(now)

    def __building_board(self):
        elevator = self.buildingElevator
        if elevator is None or elevator.isDeleted():
            self.__leaveBuilding()
            return
        if not self.manager.boardCogBuilding(self, elevator):
            # Full, closed, or laff too low by the time we arrived.
            self.__leaveBuilding()
            return
        # From here the elevator's countdown owns the pace.  Allow generously
        # for the ride and the interior handing us over to 'inside'.
        self.buildingDeadline = globalClock.getFrameTime() + BUILDING_BOARD_SECONDS
        self.__setBuildingStage('boarded')

    def __building_boarded(self):
        elevator = self.buildingElevator
        now = globalClock.getFrameTime()
        if elevator is None or elevator.isDeleted():
            # The exterior elevator can disappear during the normal transfer to
            # the interior. enteredBuilding will replace this state shortly.
            if self.buildingInteriorId:
                return
            if not self.buildingTransitUntil:
                self.buildingTransitUntil = now + 15.0
            if now >= self.buildingTransitUntil:
                self.__leaveBuilding()
            else:
                self.__setBuildingStage('boarded', 0.5)
            return
        if (self.companionBuilding and self.companionPlayerId
                and getattr(elevator, 'accepting', 0)
                and elevator.findAvatar(self.companionPlayerId) is None):
            # The player hopped off before the doors closed.  A companion
            # should hop off too instead of launching a solo building run.
            try:
                if elevator.findAvatar(self.toon.doId) is not None:
                    elevator.acceptExiter(self.toon.doId)
            except Exception:
                pass
            self.__leaveBuilding()
            return
        if elevator.findAvatar(self.toon.doId) is None:
            # createSuitInterior snapshots the seats and then clears them. Give
            # that interior time to call enteredBuilding instead of ejecting
            # the AI during the handoff.
            if not self.buildingTransitUntil:
                self.buildingTransitUntil = now + 15.0
            if now >= self.buildingTransitUntil:
                self.__leaveBuilding()
            else:
                self.__setBuildingStage('boarded', 0.5)
            return
        self.buildingTransitUntil = 0.0
        self.__setBuildingStage('boarded', 1.0)

    def __building_inside(self, now):
        """Wait out the run, but never trust the interior to release us."""
        interior = self.manager.air.doId2do.get(self.buildingInteriorId)
        if interior is None:
            self.__leaveBuilding()
            return
        if self.toon.doId not in getattr(interior, 'toons', ()):
            # Dropped between floors (went sad, or missed the elevator).
            self.log.info('BLDG', '%s(%s) is no longer part of the building' %
                          (self.toon.getName(), self.toon.doId))
            self.__leaveBuilding()
            return
        if now > self.buildingDeadline:
            self.log.warning('BLDG', '%s(%s) has been inside a building far '
                                     'too long; leaving' %
                             (self.toon.getName(), self.toon.doId))
            self.__leaveBuilding()

    def enteredBuilding(self, interiorDoId, zoneId, numFloors):
        """Called by BotBuildings once the interior has taken this bot in."""
        self.state = 'building'
        self.buildingInteriorId = interiorDoId
        self.buildingElevator = None
        self.buildingTransitUntil = 0.0
        self.buildingDeadline = (globalClock.getFrameTime() +
                                 BUILDING_FLOOR_SECONDS * max(1, numFloors))
        self.__setBuildingStage('inside')
        self.log.info('BLDG', '%s(%s) is inside a %s-floor Cog building '
                              '(zone %s)' %
                      (self.toon.getName(), self.toon.doId, numFloors, zoneId))

    def leftBuilding(self, interiorDoId, teammates=()):
        """Called by BotBuildings when the interior is torn down."""
        if self.state != 'building':
            return
        try:
            self.buildingTeammates = tuple(
                int(avId) for avId in teammates
                if avId and int(avId) != self.toon.doId)
        except (TypeError, ValueError):
            self.buildingTeammates = ()
        self.log.info('BLDG', '%s(%s) is done with the Cog building' %
                      (self.toon.getName(), self.toon.doId))
        self.__leaveBuilding()

    def __leaveBuilding(self):
        # Free the exterior elevator immediately on every success/failure path.
        # A failed route or timed-out recruitment must not leave the building
        # reserved until the bot logs out.
        self.manager.releaseBuildingElevator(self)
        companionPlayerId = self.companionPlayerId
        wasCompanionBuilding = self.companionBuilding
        buildingDoId = self.buildingDoId
        buildingDoorZone = self.buildingDoorZone
        hadInterior = bool(self.buildingInteriorId)
        taskNpcPoi = (self.pois.get(self.pendingNpcVisitPoi, {})
                      if self.pendingNpcVisitPoi else {})
        building = self.manager.air.doId2do.get(buildingDoId)
        buildingState = ''
        try:
            buildingState = building.fsm.getCurrentState().getName().lower()
        except Exception:
            pass
        wonBuilding = bool(
            hadInterior and self.toon.getHp() > 0 and
            ('waitforvictors' in buildingState or
             'becomingtoon' in buildingState or buildingState == 'toon'))
        wonNpcBuilding = bool(
            wonBuilding and self.buildingTaskRun and taskNpcPoi)
        teammates = self.buildingTeammates
        self.buildingTeammates = ()
        if self.buildingGroupId:
            # Usually the elevator hook has already retired the listing.  On a
            # failed approach/board this releases its reserved helpers now.
            self.manager.cancelBotBuildingGroup(self)
        self.huntBuildingSpec = None
        self.buildingCoverage = None
        self.buildingStage = None
        self.buildingElevator = None
        self.buildingInteriorId = 0
        self.buildingDoId = 0
        self.buildingTarget = None
        self.buildingDoorZone = 0
        self.buildingGatherHeading = 0.0
        self.buildingApproachReplans = 0
        self.buildingSkipRecruit = False
        self.buildingRecruitStarted = 0.0
        self.buildingRecruitChatAt = 0.0
        self.buildingTaskRun = False
        self.buildingGroupId = 0
        self.buildingGroupHasHuman = False
        self.buildingTransitUntil = 0.0
        self.assistingBattle = False
        # The building run consumes the Group Finder reservation.  Clear it
        # here for victory, defeat, and failed interior creation so this bot is
        # eligible for another group after it returns to a playground.
        self.groupFinderLeaderId = 0
        self.groupFinderOriginZone = 0
        self.groupFinderStage = None
        self.groupFinderBattle = False
        self.groupFinderMissingSince = 0.0
        self.groupFinderActivity = ''
        self.groupFinderObjective = ''
        self.groupFinderGatherZone = 0
        self.groupFinderGatherPos = None
        self.groupFinderGatherHeading = 0.0
        self.groupFinderDetached = False
        self.groupFinderActivityUntil = 0.0
        self.activityBattle = False
        self.companionBuilding = False
        if wonNpcBuilding:
            # The suit interior is a dynamic zone and is being deleted beneath
            # the victors.  Put the task owner back on the landmark's real
            # exterior apron, then wait for enterToon to recreate the shop.
            outPos = tuple(taskNpcPoi.get('pos', ()))
            if len(outPos) == 3:
                doorHpr = taskNpcPoi.get('doorHpr', (0.0, 0.0, 0.0))
                outH = (float(doorHpr[0]) + 180.0
                        if doorHpr else self.toon.getH())
                if self.walker is not None:
                    self.walker.destroy()
                    self.walker = None
                self.__relocate(
                    taskNpcPoi.get('exteriorZone', buildingDoorZone),
                    outPos, outH)
                self.__rebuildWalkerForZone(recoverSpawn=True)
                self.__beginStreetTaskWait(restoring=True)
                self.log.info('TASK', '%s(%s) liberated NPC shop %s and is '
                              'waiting outside for its real Toon interior' %
                              (self.toon.getName(), self.toon.doId,
                               taskNpcPoi.get('npcId', '?')))
                return
        if wonBuilding and self.__beginBuildingExit(
                building, teammates, companionPlayerId, wasCompanionBuilding):
            return
        self.__afterBuilding(companionPlayerId, wasCompanionBuilding)

    def __afterBuilding(self, companionPlayerId, wasCompanionBuilding):
        """Pick up ordinary life again once the building run is fully over."""
        # Building rewards update real ToonTask counters in
        # DistributedBuildingAI.enterWaitForVictors.  Re-read the book now so
        # a completed BuildingQuest immediately gains its turn-in destination.
        self.__refreshTaskPoi()
        # The goodbye outside the building is long enough for the player to
        # dismiss this bot part-way through it, so the session is re-checked
        # here rather than trusted from when the run ended.
        if self.companionPlayerId != companionPlayerId:
            companionPlayerId = 0
        if companionPlayerId and wasCompanionBuilding:
            player = self.manager.air.doId2do.get(companionPlayerId)
            if player is not None and not player.isDeleted():
                self.state = 'companion'
                self.companionStage = ('paused' if self.companionPaused
                                       else 'waitingOutside')
                self.companionStageUntil = 0.0
                self.companionUntil = self.__companionDeadline(
                    globalClock.getFrameTime())
                return
            self.endCompanion(reason='buildingPlayerMissing', say=False)
            self.__returnToPlayground(restoreLaff=False)
            return
        self.__returnToPlayground(restoreLaff=False)

    # ------------------------------------------------------------------ #
    # Leaving a building the team just won ('exit' building stage)
    #
    # The suit interior is a dynamic zone that is deleted the moment the
    # building starts turning back into a Toon building, and a real client puts
    # its own Toon back on the street: the victory run lerps it out of the
    # elevator onto the door apron.  A bot has no client to do that, so it used
    # to be left standing in the deleted zone -- still alive on the AI, but
    # nowhere the player who just fought beside it could see.  It reappeared
    # only later, from a playground teleport or a companion catch-up.
    #
    # So the bot performs that exit itself: out onto the apron with everyone
    # else, facing the building for the victory sequence, then a goodbye before
    # the party breaks up.

    def __botExitIndex(self, teammates):
        """This bot's slot on the apron, so a party does not stack up.

        Ordering by doId gives every victor the same answer without any of them
        having to agree on one first.
        """
        victors = sorted({self.toon.doId} |
                         {avId for avId in teammates if avId})
        try:
            return victors.index(self.toon.doId), len(victors)
        except ValueError:
            return 0, max(1, len(victors))

    def __beginBuildingExit(self, building, teammates, companionPlayerId,
                            wasCompanionBuilding):
        """Step out of a defeated building onto its street.  False if we can't."""
        if building is None or building.isDeleted():
            return False
        index, count = self.__botExitIndex(teammates)
        spot = self.manager.buildingExitSpot(building, index=index, count=count)
        if spot is None:
            return False
        exteriorZone, pos, heading = spot

        if self.walker is not None:
            self.walker.destroy()
            self.walker = None
        self.walkerCollisionZone = None
        self.__clearRoute()
        self.__relocate(exteriorZone, pos, heading)
        if not self.__rebuildWalkerForZone(recoverSpawn=True):
            # No collision scene for this street: standing here would be a lie
            # the moment anything asked the bot to move.  Fall back to the old
            # behaviour rather than parking it on unverified ground.
            self.log.warning('BLDG', '%s(%s) has no walkable street outside '
                                     'building %s; skipping the victory exit' %
                             (self.toon.getName(), self.toon.doId,
                              getattr(building, 'doId', '?')))
            return False
        self.__adoptZoneConfig(exteriorZone)
        self.__resumeLocomotion()

        now = globalClock.getFrameTime()
        self.state = 'building'
        self.buildingExitBuildingId = getattr(building, 'doId', 0)
        self.buildingExitFacePos = None
        self.buildingExitPartners = tuple(teammates)
        self.buildingExitCompanionId = companionPlayerId
        self.buildingExitWasCompanion = wasCompanionBuilding
        self.buildingExitStage = 'watch'
        self.buildingExitUntil = 0.0
        self.buildingExitDeadline = now + BUILDING_EXIT_WATCH_LIMIT
        self.buildingDeadline = self.buildingExitDeadline + 30.0
        # Walking home from here is a street walk now, not a pop out of a dead
        # interior, so give __returnToPlayground the branch to route along.
        try:
            self.huntBranch = ZoneUtil.getBranchZone(exteriorZone)
        except Exception:
            self.huntBranch = None
        self.__setBuildingStage('exit')
        self.log.info('BLDG', '%s(%s) ran out of the defeated building into '
                              'zone %s and is watching it turn Toon' %
                      (self.toon.getName(), self.toon.doId, exteriorZone))
        return True

    def __building_exit(self, now):
        """Watch the facade come down, say goodbye, then go about the day."""
        if now < self.buildingExitUntil:
            return
        building = self.manager.air.doId2do.get(self.buildingExitBuildingId)
        stage = self.buildingExitStage

        if stage == 'watch':
            reverted = building is None or building.isDeleted()
            if not reverted:
                try:
                    state = building.fsm.getCurrentState().getName().lower()
                except Exception:
                    state = ''
                # Nobody can move during either half of the takeover: victors
                # are still being collected, or the facade is shrinking.  The
                # substring tests cover the parallel Cogdo-named states too.
                reverted = 'victor' not in state and 'becoming' not in state
            if not reverted and now < self.buildingExitDeadline:
                self.__faceBuilding(building)
                return
            self.buildingExitStage = 'cheer'
            self.buildingExitUntil = now + random.uniform(
                *BUILDING_EXIT_CHEER_DELAY)
            return

        if stage == 'cheer':
            self.__faceExitPartner()
            self.saySpeedChat(random.choice(BUILDING_EXIT_CHEER_IDS))
            self.buildingExitStage = 'bye'
            self.buildingExitUntil = now + random.uniform(
                *BUILDING_EXIT_BYE_DELAY)
            return

        if stage == 'bye':
            self.__faceExitPartner()
            self.saySpeedChat(random.choice(BUILDING_EXIT_BYE_IDS))
            self.buildingExitStage = 'part'
            self.buildingExitUntil = now + random.uniform(
                *BUILDING_EXIT_PART_DELAY)
            return

        self.__finishBuildingExit()

    def __exitPartnerToons(self):
        """The victors still standing outside with this bot."""
        partners = []
        for avId in self.buildingExitPartners:
            toon = self.manager.air.doId2do.get(avId)
            if toon is None or toon.isDeleted():
                continue
            if toon.zoneId != self.toon.zoneId:
                continue
            partners.append(toon)
        return partners

    def __faceBuilding(self, building):
        """Keep looking up at the building while it shrinks."""
        if self.buildingExitFacePos is None and building is not None:
            try:
                branch = ZoneUtil.getBranchZone(self.toon.zoneId)
                self.buildingExitFacePos = self.manager.buildingFrontDoorPoint(
                    branch, int(building.getBlock()[0]))
            except Exception:
                self.buildingExitFacePos = None
        if self.buildingExitFacePos is not None:
            self.__faceToward(self.buildingExitFacePos)

    def __faceExitPartner(self):
        """Turn to whoever is being spoken to, nearest first."""
        partners = self.__exitPartnerToons()
        if not partners:
            return
        here = self.toon.getPos()

        def distance(toon):
            pos = toon.getPos()
            return math.hypot(pos[0] - here[0], pos[1] - here[1])

        self.__faceToward(min(partners, key=distance).getPos())

    def __finishBuildingExit(self):
        companionPlayerId = self.buildingExitCompanionId
        wasCompanionBuilding = self.buildingExitWasCompanion
        self.buildingStage = None
        self.buildingExitStage = None
        self.buildingExitUntil = 0.0
        self.buildingExitDeadline = 0.0
        self.buildingExitBuildingId = 0
        self.buildingExitFacePos = None
        self.buildingExitPartners = ()
        self.buildingExitCompanionId = 0
        self.buildingExitWasCompanion = False
        self.__afterBuilding(companionPlayerId, wasCompanionBuilding)

    # ------------------------------------------------------------------ #
    # Playground healing ('heal' state)
    #
    # Mirrors what a player does when they get low: open the sticker book,
    # press the playground teleport button, then walk around the playground
    # picking up treats until healthy.  Treasure pickup goes through the real
    # TreasurePlannerAI grab path, so the heal amount, respawn timing, and the
    # pickup effect other players see are all the stock ones.

    def __nearestPlaygroundZone(self):
        """Playground zone to heal in: the hood the bot is standing in.

        A playground is only usable as a heal destination if the service has a
        waypoint graph for it -- without one the bot would land with no route
        to walk and no way to reach a treasure.  Fall back to its home
        playground, and finally to standing still, rather than stranding it.
        """
        try:
            hoodId = ZoneUtil.getHoodId(self.toon.zoneId)
        except Exception:
            hoodId = 0
        for candidate in (hoodId, self.homeZone):
            if candidate and self.manager.zoneConfigFor(candidate):
                return candidate
        return hoodId or self.homeZone or self.toon.zoneId

    def beginHeal(self, afterHeal=None, alreadyAtPlayground=False):
        """Heal through real treasures plus the stock safe-zone regen timer."""
        now = globalClock.getFrameTime()
        self.__clearRoute()
        self.manager.releaseHealTreasure(self.toon.doId)
        self.afterHeal = afterHeal
        self.state = 'heal'
        playgroundZone = (self.toon.zoneId if alreadyAtPlayground
                          else self.__nearestPlaygroundZone())
        self.healReturnZone = playgroundZone
        self.healZone = playgroundZone
        self.healAtEstate = False
        self.healEntryPos = None
        self.healEntryH = 0.0
        self.healDeadline = now + HEAL_DURATION_LIMIT
        self.healTreasureId = 0
        self.healTarget = None
        self.healTried = set()
        self.healNoTreasureSince = 0.0
        self.healFinishedHealthy = False
        self.healFinishedContinuation = None

        if alreadyAtPlayground:
            self.toon.b_setAnimState('Sad', 1.0)
            try:
                self.toon.startToonUp(30.0)
            except Exception:
                pass
            if self.walker is None and not self.__tryCreateWalker(recoverSpawn=True):
                self.state = 'waitingForWorld'
                self.worldRetryAt = now + WORLD_RETRY_PERIOD
                return
            self.__setHealStage('seek', HEAL_SETTLE_SECONDS)
            self.log.info('HEAL', '%s(%s) returned sad at %s/%s and is recovering '
                          'normally in playground %s' %
                          (self.toon.getName(), self.toon.doId, self.toon.getHp(),
                           self.toon.getMaxHp(), self.healZone))
            return

        # Do not send every injured bot to the same small fruit pool.  Once current
        # healers outnumber live playground treats, overflow uses an estate.
        if self.manager.playgroundHealingOverloaded(
                playgroundZone, self.toon.doId):
            self.__selectEstateHealDestination()

        BotTeleport.beginTeleportOut(self.toon)
        self.__setHealStage('arrive', BotTeleport.TELEPORT_OUT_SECONDS)
        destination = ('shared estate %s' % self.healZone if self.healAtEstate
                       else 'playground %s' % self.healZone)
        self.log.info('HEAL', '%s(%s) is low on laff (%s/%s) and heads to %s' %
                      (self.toon.getName(), self.toon.doId, self.toon.getHp(),
                       self.toon.getMaxHp(), destination))

    def __selectEstateHealDestination(self):
        info = self.manager.getBotRecoveryEstate(self.toon)
        if not info:
            return False
        self.healAtEstate = True
        self.healZone = info['zoneId']
        self.healEntryPos = tuple(info['entryPos'])
        self.healEntryH = float(info.get('entryH', 0.0))
        return True

    def __setHealStage(self, stage, delay=0.0):
        self.healStage = stage
        self.healUntil = globalClock.getFrameTime() + delay

    def __healed(self):
        maxHp = self.toon.getMaxHp()
        return maxHp <= 0 or self.toon.getHp() >= maxHp * HEAL_READY_RATIO

    def __thinkHeal(self, now):
        # Returning from an estate is a required visible teleport, even if the
        # collection deadline expired while the bot was healing.
        if now < self.healUntil:
            return
        if self.healStage == 'return':
            self.__heal_return()
            return
        if self.healStage == 'finishReturn':
            self.__finishHeal(self.healFinishedHealthy,
                              self.healFinishedContinuation)
            return
        if now > self.healDeadline:
            self.log.info('HEAL', '%s(%s) gave up healing at %s/%s' %
                          (self.toon.getName(), self.toon.doId,
                           self.toon.getHp(), self.toon.getMaxHp()))
            self.__endHeal()
            return

        stage = self.healStage
        if stage == 'arrive':
            self.__heal_arrive()
        elif stage == 'seek':
            self.__heal_seek(now)
        elif stage == 'grab':
            self.__heal_grab()
        else:
            self.__endHeal()

    def __heal_arrive(self):
        if self.walker is not None:
            self.walker.destroy()
            self.walker = None

        if self.healAtEstate:
            pos = self.healEntryPos or tuple(self.toon.getPos())
            BotTeleport.arriveAt(
                self.toon, self.healZone, pos, self.healEntryH)
            self.__setHealStage(
                'seek', max(HEAL_SETTLE_SECONDS,
                            BotTeleport.TELEPORT_IN_SECONDS))
            self.log.info('HEAL', '%s(%s) arrived at shared estate %s to '
                          'collect ice cream' %
                          (self.toon.getName(), self.toon.doId,
                           self.healZone))
            return

        zoneConfig = self.manager.zoneConfigFor(self.healZone)
        nodes = (zoneConfig or {}).get('nodes')
        if nodes:
            node = random.choice(nodes)
            pos = (node[0], node[1], node[2])
        else:
            pos = self.toon.getPos()
        BotTeleport.arriveAt(self.toon, self.healZone, pos)
        if zoneConfig:
            # The destination's graph and collision geometry differ from
            # wherever the bot came from; adopt both before walking, and treat
            # this playground as home from now on so a later return trip does
            # not place the bot at another zone's waypoint coordinates.
            self.__adoptZoneConfig(self.healZone)
            if not self.__tryCreateWalker(zoneConfig, recoverSpawn=True):
                self.log.warning('HEAL', '%s(%s) could not walk in playground '
                                 '%s; trying its estate instead' %
                                 (self.toon.getName(), self.toon.doId,
                                  self.healZone))
                if self.__switchHealToEstate():
                    return
                self.__endHeal()
                return
            self.homeZone = self.healZone
            self.__refreshTaskPoi()
        else:
            self.log.warning('HEAL', '%s(%s) has no waypoint config for '
                             'playground %s' %
                             (self.toon.getName(), self.toon.doId,
                              self.healZone))
            if self.__switchHealToEstate():
                return
            self.__endHeal()
            return
        try:
            self.toon.startToonUp(30.0)
        except Exception:
            pass
        if self.toon.getHp() <= 0:
            self.toon.b_setAnimState('Sad', 1.0)
        self.__setHealStage(
            'seek', max(HEAL_SETTLE_SECONDS,
                        BotTeleport.TELEPORT_IN_SECONDS))

    def __adoptZoneConfig(self, zoneId):
        """Switch this brain onto ``zoneId``'s waypoint graph and POIs."""
        zoneConfig = self.manager.zoneConfigFor(zoneId)
        if not zoneConfig:
            return
        self.zoneConfig = zoneConfig
        self.nodes = [tuple(p) for p in zoneConfig.get('nodes', [])]
        self.neighbors = zoneConfig.get('neighbors', {})
        self.pois = dict(zoneConfig.get('pois', {}))
        self.undirected = {}
        for key, links in self.neighbors.items():
            try:
                i = int(key)
            except (TypeError, ValueError):
                continue
            if not 0 <= i < len(self.nodes):
                continue
            for j in links:
                if isinstance(j, int) and 0 <= j < len(self.nodes) and j != i:
                    self.undirected.setdefault(i, set()).add(j)
                    self.undirected.setdefault(j, set()).add(i)
        self.currentNode = 0
        self.__refreshTaskPoi()

    def __heal_seek(self, now):
        if self.__healed():
            self.__endHeal()
            return
        if self.toon.getHp() <= 0:
            if self.walker is not None:
                self.walker.setInputs()
            if getattr(self.toon, 'animName', None) != 'Sad':
                self.toon.b_setAnimState('Sad', 1.0)
            self.__setHealStage('seek', 1.0)
            return

        # A treasure that was grabbed is removed from planner.treasures
        # immediately, although its distributed object remains for five
        # seconds.  Check the planner-backed live list, not merely doId2do.
        if self.healTreasureId:
            liveIds = set(doId for doId, unusedPos in
                          self.manager.findTreasures(self.toon.zoneId))
            if self.healTreasureId not in liveIds:
                self.manager.releaseHealTreasure(
                    self.toon.doId, self.healTreasureId)
                self.healTarget = None
                self.healTreasureId = 0

        if self.healTarget is None or now >= self.healSeekUntil:
            if self.healTreasureId:
                self.manager.releaseHealTreasure(
                    self.toon.doId, self.healTreasureId)
                self.healTried.add(self.healTreasureId)
                self.healTreasureId = 0
                self.healTarget = None
            if not self.__pickHealTreasure():
                if not self.healNoTreasureSince:
                    self.healNoTreasureSince = now
                if (not self.healAtEstate
                        and now - self.healNoTreasureSince >=
                        HEAL_EMPTY_PLAYGROUND_SECONDS
                        and self.__switchHealToEstate()):
                    return
                # Nothing is currently free.  Wait for a real planner respawn
                # rather than targeting another bot's reserved fruit.
                self.__setHealStage('seek', 2.0)
                return
            self.healNoTreasureSince = 0.0

        self.__resumeLocomotion()
        dt = max(globalClock.getDt(), 0.0)
        if self.healAtEstate:
            arrived = self.__estateStep(dt, self.healTarget)
        else:
            walk = self.__walkerStep(
                dt, self.healTarget, HEAL_GRAB_DISTANCE, 'healTreasure')
            if walk == WALK_FAILED:
                if self.healTreasureId:
                    self.healTried.add(self.healTreasureId)
                    self.manager.releaseHealTreasure(
                        self.toon.doId, self.healTreasureId)
                self.healTreasureId = 0
                self.healTarget = None
                self.__setHealStage('seek', 0.5)
                return
            arrived = walk == WALK_ARRIVED
        if arrived:
            self.__setHealStage('grab')

    def __pickHealTreasure(self):
        """Reserve the closest live treasure not claimed by another bot."""
        choice = self.manager.chooseHealTreasure(
            self.toon, self.healTried)
        if choice is None:
            return False
        self.healTreasureId, target = choice
        self.healTarget = tuple(target)
        self.healSeekUntil = globalClock.getFrameTime() + HEAL_SEEK_SECONDS
        return True

    def __heal_grab(self):
        before = self.toon.getHp()
        treasureId = self.healTreasureId
        grabbed = self.manager.grabTreasure(self.toon, treasureId)
        if treasureId:
            self.healTried.add(treasureId)
        self.healTreasureId = 0
        self.healTarget = None
        if grabbed and self.toon.getHp() > before:
            self.log.debug('HEAL', '%s(%s) healed to %s/%s' %
                           (self.toon.getName(), self.toon.doId,
                            self.toon.getHp(), self.toon.getMaxHp()))
        if self.__healed():
            self.__endHeal()
            return
        self.__setHealStage('seek', random.uniform(0.4, 1.0))

    def __switchHealToEstate(self):
        if self.healAtEstate or not self.__selectEstateHealDestination():
            return False
        self.manager.releaseHealTreasure(self.toon.doId,
                                         self.healTreasureId)
        self.healTreasureId = 0
        self.healTarget = None
        self.healTried = set()
        self.healNoTreasureSince = 0.0
        self.healDeadline = globalClock.getFrameTime() + HEAL_DURATION_LIMIT
        if self.walker is not None:
            self.walker.destroy()
            self.walker = None
        BotTeleport.beginTeleportOut(self.toon)
        self.__setHealStage('arrive', BotTeleport.TELEPORT_OUT_SECONDS)
        self.log.info('HEAL', '%s(%s) found the playground fruit pool busy '
                      'and is going home to estate %s for ice cream' %
                      (self.toon.getName(), self.toon.doId, self.healZone))
        return True

    def __endHeal(self):
        healed = self.__healed()
        self.manager.releaseHealTreasure(self.toon.doId,
                                         self.healTreasureId)
        self.healTarget = None
        self.healTreasureId = 0
        self.healTried = set()

        # An estate is a private zone.  A healthy bot must visibly teleport
        # back to its public playground before resuming a task or idle route.
        if self.healAtEstate and self.toon.zoneId == self.healZone:
            self.healFinishedHealthy = healed
            self.healFinishedContinuation = self.afterHeal
            self.afterHeal = None
            BotTeleport.beginTeleportOut(self.toon)
            self.__setHealStage('return', BotTeleport.TELEPORT_OUT_SECONDS)
            return
        self.__finishHeal(healed, self.afterHeal)

    def __heal_return(self):
        destination = self.healReturnZone or self.homeZone
        zoneConfig = self.manager.zoneConfigFor(destination)
        nodes = (zoneConfig or {}).get('nodes', ())
        if nodes:
            pos = self.manager.chooseSpreadPosition(self.toon, nodes)
            if pos is None:
                pos = random.choice(nodes)
            pos = tuple(pos)
        else:
            pos = tuple(self.toon.getPos())
        BotTeleport.arriveAt(self.toon, destination, pos)
        self.healAtEstate = False
        self.healZone = destination
        if zoneConfig:
            self.__adoptZoneConfig(destination)
            self.homeZone = destination
            if not self.__tryCreateWalker(zoneConfig, recoverSpawn=True):
                self.walker = None
        self.__setHealStage('finishReturn', BotTeleport.TELEPORT_IN_SECONDS)

    def __finishHeal(self, healed, continuation=None):
        try:
            self.toon.stopToonUp()
        except Exception:
            pass
        self.healStage = None
        self.healTarget = None
        self.healTreasureId = 0
        self.healTried = set()
        self.healAtEstate = False
        self.healEntryPos = None
        self.healNoTreasureSince = 0.0
        self.healFinishedContinuation = None
        self.afterHeal = None
        if healed:
            self.log.info('HEAL', '%s(%s) finished healing at %s/%s' %
                          (self.toon.getName(), self.toon.doId,
                           self.toon.getHp(), self.toon.getMaxHp()))
        else:
            # Start the retry cooldown when the attempt actually ends.  The
            # old code started it before a 120-second attempt, so it had already
            # expired by the time a failed heal returned to idle and the bot
            # immediately teleported to the same spot again.
            self.healCooldownUntil = (globalClock.getFrameTime() +
                                      HEAL_RETRY_COOLDOWN)
            self.log.info('HEAL', '%s(%s) ended healing at %s/%s; retry '
                          'cooldown started' %
                          (self.toon.getName(), self.toon.doId,
                           self.toon.getHp(), self.toon.getMaxHp()))
        if continuation is not None:
            try:
                continuation()
                # Continuations normally replace the heal state.  If their
                # destination vanished (for example, a player disconnected),
                # fall through to ordinary idle recovery rather than leaving
                # a bot in a heal state with no stage.
                if self.state != 'heal':
                    return
            except Exception as e:
                self.log.warning('HEAL', '%s(%s) could not resume after '
                                         'healing: %s' %
                                 (self.toon.getName(), self.toon.doId, e))
        self.__resumeLocomotion()
        if self.walker is not None or self.__tryCreateWalker(recoverSpawn=True):
            self.__enterIdle(visiting=True)
        else:
            self.state = 'waitingForWorld'
            self.worldRetryAt = globalClock.getFrameTime() + WORLD_RETRY_PERIOD

    def __maybeGreetNearbyPlayer(self, now):
        """Acknowledge one nearby real player without following or spawning."""
        if not getattr(self.manager, 'wantBotChat', False):
            return False
        if now < self.nextPlayerGreetingAt:
            return False
        if random.random() > self.personality['greetingChance']:
            return False

        # Remove expired per-player memories lazily; the cast can run for days.
        for playerId, expiresAt in list(self.playerGreetingUntil.items()):
            if expiresAt <= now:
                self.playerGreetingUntil.pop(playerId, None)
        player = self.manager.findNearbyRealPlayerForSocial(
            self, radius=PLAYER_GREETING_RADIUS,
            excludeIds=self.playerGreetingUntil)
        if player is None:
            return False

        playerId = int(getattr(player, 'doId', 0) or 0)
        if not playerId:
            return False
        self.playerGreetingUntil[playerId] = now + PLAYER_REPEAT_GREETING_SECONDS
        self.nextPlayerGreetingAt = now + random.uniform(
            *PLAYER_GREETING_COOLDOWN)
        try:
            self.__faceToward(player.getPos())
        except Exception:
            pass
        self.saySpeedChat(random.choice((100, 101, 102, 103, 104)))
        if random.random() < 0.65:
            self.__sendEmote(0)  # stock Wave
            self.idleEmoteAt = now
            self.idleUntil = max(self.idleUntil, now + IDLE_EMOTE_HOLD_SECONDS[0])
            self.idleEmoteUntil = max(
                self.idleEmoteUntil, now + IDLE_EMOTE_HOLD_SECONDS[0])
        else:
            self.idleUntil = max(self.idleUntil, now + 2.0)
        self.log.debug('CHAT', '%s(%s) greeted nearby player %s' %
                       (self.toon.getName(), self.toon.doId, playerId))
        return True

    def smallTalkContext(self):
        """Compact snapshot of what this bot is up to, for topic selection.

        Kept small and Panda-value-only so ``BotChat.conversationThread`` stays
        importable without a district; it only reads the returned dict.
        """
        maxLaff = float(self.toon.getMaxHp() or 0)
        laff = float(self.toon.getHp() or 0)
        gagCount = sum(count for _, count in self.__describeGags())
        try:
            hoodId = ZoneUtil.getCanonicalHoodId(
                self.homeZone or self.toon.zoneId)
        except Exception:
            hoodId = None
        return {
            'state': self.state,
            'laffRatio': (laff / maxLaff) if maxLaff > 0 else 1.0,
            'hasTask': bool(getattr(self.toon, 'quests', None)),
            'lowGags': gagCount <= 4,
            'confidence': float(self.mood.get('confidence', 0.0)),
            'hoodId': hoodId,
        }

    def maybeSmallTalk(self):
        """Occasionally strike up a short back-and-forth with a nearby bot.

        Instead of a single opener/reply, the pair now runs a short topical
        conversation (2-5 stock SpeedChat lines) chosen from what this bot is
        actually doing, so a playground reads like Toons chatting rather than
        reciting the same two lines.
        """
        manager = self.manager
        if not getattr(manager, 'wantBotSmallTalk', False):
            return False
        now = globalClock.getFrameTime()
        if now < self.smallTalkUntil:
            return False
        if random.random() > getattr(manager, 'smallTalkChance', 0.0):
            return False
        other = manager.findNearbyBot(self)
        if other is None:
            return False

        thread = BotChat.conversationThread(self.smallTalkContext())
        if not thread or len(thread) < 2:
            return False

        botId = self.toon.doId
        otherId = other.toon.doId

        # Face each other and open the exchange right away.
        self.__faceToward(other.toon.getPos())
        other.__faceToward(self.toon.getPos())
        self.saySpeedChat(thread[0])

        # Schedule the remaining lines, alternating speakers (initiator on the
        # even indices, partner on the odd ones).  Each line re-checks that
        # both bots are still present, idle, and together before it lands, so a
        # conversation quietly trails off if either walks into a battle, an AFK
        # break, or another zone mid-sentence -- the same defensive pattern the
        # old single reply used, generalized to a chain.
        elapsed = 0.0
        for index in range(1, len(thread)):
            elapsed += random.uniform(1.4, 2.4)
            speakerId = botId if index % 2 == 0 else otherId
            listenerId = otherId if index % 2 == 0 else botId
            msgId = thread[index]

            def speak(task, speakerId=speakerId, listenerId=listenerId,
                      msgId=msgId):
                speaker = manager.activeBots.get(speakerId)
                listener = manager.activeBots.get(listenerId)
                if (speaker is None or listener is None
                        or speaker.state != 'idle' or listener.state != 'idle'
                        or speaker.toon.zoneId != listener.toon.zoneId):
                    return Task.done
                speaker.__faceToward(listener.toon.getPos())
                speaker.saySpeedChat(msgId)
                return Task.done

            taskMgr.doMethodLater(
                elapsed, speak, 'botConvo-%s-%s-%s' % (botId, otherId, index))

        # Hold both bots in place and off the small-talk market for the whole
        # exchange plus a short beat, so neither wanders off and no third bot
        # opens a competing conversation with either of them.
        holdUntil = now + elapsed + 1.5
        self.idleUntil = max(self.idleUntil, holdUntil)
        other.idleUntil = max(other.idleUntil, holdUntil)
        cooldownUntil = max(holdUntil, now + SMALL_TALK_COOLDOWN)
        self.smallTalkUntil = cooldownUntil
        other.smallTalkUntil = cooldownUntil

        self.log.debug('CHAT', '%s(%s) chatting with %s(%s): %s' %
                       (self.toon.getName(), botId,
                        other.toon.getName(), otherId, list(thread)))
        return True

    def __faceToward(self, pos):
        """Turn to look at ``pos`` so an exchange reads as a conversation."""
        try:
            here = self.toon.getPos()
            self.toon.setH(math.degrees(math.atan2(-(pos[0] - here[0]),
                                                   pos[1] - here[1])))
        except Exception:
            pass

    def reserveForHelp(self, requesterBrain):
        """Pause an otherwise free bot so it can answer a help request.

        A bot already out on this street counts: it is the most believable
        helper there is, and since helpers now run to the battle rather than
        being teleported into it, an unstarted Cog approach is exactly the kind
        of plan a Toon abandons when a friend nearby shouts for backup.
        """
        if (not self.started or self is requesterBrain
                or self.state not in ('idle', 'move', 'hunt')
                or not self.isInterruptible() or self.isAfk()
                or self.toon.getBattleId() != 0 or self.toon.getHp() <= 0):
            return False
        self.tripLegs = []
        self.tripPoiName = None
        self.onFinalTripLeg = False
        self.huntPending = None
        self.targetPos = None
        self.targetNode = None
        self.recoveryStage = None
        if self.walker is not None:
            self.walker.setInputs()
        self.helpRequester = requesterBrain
        self.state = 'helpReserved'
        return True

    def releaseHelpReservation(self, requesterBrain=None):
        if (requesterBrain is not None
                and self.helpRequester is not requesterBrain):
            return
        self.helpRequester = None
        if self.state == 'helpRun':
            # Already on its way; the run is its own activity from here.
            self.__endHelpRun('reservation released')
        elif self.state == 'helpReserved':
            # A reserved helper never left where it was standing, so there is
            # nothing to undo: it simply goes back to what it was doing.
            self.__enterIdle()

    def runToHelpBattle(self, requesterBrain, suit, battle):
        """Set a reserved helper running to a battle; True when under way.

        This is the whole point of the change: an AI Toon that agrees to help
        with a Cog gets there on its feet, along the same street graph a player
        would run, and joins the fight when it arrives.  It does not appear in
        the battle circle out of nowhere.
        """
        if (self.state != 'helpReserved'
                or self.helpRequester is not requesterBrain
                or suit is None or suit.isDeleted() or battle is None):
            return False
        branch = self.manager.canonicalStreetBranch(self.toon.zoneId)
        if branch is None:
            return False
        target = (requesterBrain.huntTarget
                  or self.manager.streetBattlePos(suit))
        if target is None:
            target = suitWorldPos(suit)
        if target is None:
            return False
        route = self.manager.streetRoute(branch, self.toon.getPos(), target,
                                         getattr(suit, 'zoneId', None))
        if not route:
            return False

        self.helpRequester = None
        self.helpRunRoute = self.__offsetStreetRoute(
            route, fromPos=tuple(self.toon.getPos()))
        self.helpRunLeg = 0
        self.helpRunBattleId = getattr(battle, 'doId', 0)
        self.helpRunDeadline = globalClock.getFrameTime() + HELP_RUN_LIMIT
        self.huntBranch = requesterBrain.huntBranch or branch
        self.huntSpec = None
        self.huntSuit = suit
        self.huntTarget = target
        self.state = 'helpRun'
        self.__resetLocalNavigation()
        self.__resumeLocomotion()
        self.saySpeedChat(random.choice((1, 1000)))
        self.log.info('HELP', '%s(%s) is running to help %s(%s) fight Cog %s '
                      '(%s legs)' %
                      (self.toon.getName(), self.toon.doId,
                       requesterBrain.toon.getName(), requesterBrain.toon.doId,
                       getattr(suit, 'doId', '?'), len(self.helpRunRoute)))
        return True

    def __endHelpRun(self, reason):
        """Give up on a help run and go back to ordinary street behaviour."""
        self.helpRunRoute = None
        self.helpRunLeg = 0
        self.helpRunBattleId = 0
        self.helpRunDeadline = 0.0
        self.helpRequester = None
        if self.state != 'helpRun':
            return
        self.log.info('HELP', '%s(%s) abandoned its help run (%s)' %
                      (self.toon.getName(), self.toon.doId, reason))
        self.state = 'hunt'
        self.__reacquireOrLeave(globalClock.getFrameTime())

    def __maybeJoinStreetBattle(self, now):
        """Spot a nearby street battle worth joining and run over to it.

        This is the "be a good neighbour" path: a bot already out running the
        streets notices a fight -- a real player's or another bot's -- that has
        an open Toon seat, and either someone in it needs the help or the bot is
        just feeling friendly, and heads over on foot to pitch in.  It reuses
        the same run-and-join machinery a reserved helper uses ('helpRun').
        Returns True when the bot has committed to a join.
        """
        if not getattr(self.manager, 'wantBotBattleJoins', False):
            return False
        # Never abandon a fight, a summons, or a run already under way for this.
        if (self.assistingBattle or self.helpRunBattleId
                or self.companionPlayerId or self.helpRequester is not None):
            return False
        if self.toon.getBattleId() != 0 or self.toon.getHp() <= 0:
            return False
        try:
            if self.needsHealing():
                return False
        except Exception:
            pass
        if now < self.battleJoinScanAt:
            return False
        self.battleJoinScanAt = now + BATTLE_JOIN_SCAN_PERIOD
        # A bot already closing on its own Cog keeps that fight; only one with no
        # imminent target of its own goes looking to help.
        if self.huntSuit is not None:
            try:
                if self.__distanceToSuit(self.huntSuit) < HELP_LEAD_MIN_DISTANCE:
                    return False
            except Exception:
                pass
        try:
            battle, needsHelp = self.manager.findJoinableStreetBattle(self)
        except Exception:
            return False
        if battle is None:
            return False
        if not needsHelp:
            # Nobody in that fight is in trouble, so it is only a friendly
            # detour.  A bot on its way to a Cog it needs for its own toontask
            # does not drop that errand to watch someone else's easy fight --
            # only one with no target of its own wanders over, and then only in
            # a helpful mood, so most walk on by.  (A fight that genuinely needs
            # the backup pulls a bot in regardless, being the neighbourly thing
            # to do.)
            if self.huntSuit is not None:
                return False
            chance = getattr(self.manager, 'botBattleJoinFriendlyChance', 0.0)
            chance *= max(0.4, min(1.6, self.personality.get('sociability',
                                                             1.0)))
            if random.random() >= chance:
                return False
        return self.__beginFriendlyJoin(battle, needsHelp, now)

    def __beginFriendlyJoin(self, battle, needsHelp, now):
        """Set the bot running along the street to join ``battle``; True if it
        can.  Rides the existing 'helpRun' state, which walks the route and
        signs the bot in as a late arrival on arrival."""
        branch = self.manager.canonicalStreetBranch(self.toon.zoneId)
        if branch is None:
            return False
        try:
            target = (float(battle.pos[0]), float(battle.pos[1]),
                      float(battle.pos[2]))
        except Exception:
            return False
        route = self.manager.streetRoute(
            branch, self.toon.getPos(), target,
            getattr(battle, 'zoneId', None))
        if not route:
            return False
        # Do not cross the whole hood for a fight the bot was not invited to.
        pos = self.toon.getPos()
        distance = 0.0
        prev = (pos[0], pos[1])
        for _zone, legPos in route:
            distance += math.hypot(legPos[0] - prev[0], legPos[1] - prev[1])
            prev = (legPos[0], legPos[1])
        if distance > MAX_ROAM_CHASE_DISTANCE:
            return False

        # Leaving whatever it was doing to go help: drop any stale hunt target
        # so avoidance and the deadline both size to this run.
        self.helpRunRoute = self.__offsetStreetRoute(
            route, fromPos=tuple(self.toon.getPos()))
        self.helpRunLeg = 0
        self.helpRunBattleId = int(getattr(battle, 'doId', 0))
        self.helpRunDeadline = now + HELP_RUN_LIMIT
        self.huntBranch = branch
        self.huntSpec = None
        self.huntSuit = None
        self.huntRoute = None
        self.huntTarget = None
        self.helpRequester = None
        self.state = 'helpRun'
        self.__resetLocalNavigation()
        self.__resumeLocomotion()
        self.saySpeedChat(BotChat.helpSpeedChat(
            'onMyWay' if needsHelp else 'ready'))
        self.log.info('HELP', '%s(%s) spotted battle %s (%s) and is running '
                      'over to join it (%s legs)' %
                      (self.toon.getName(), self.toon.doId,
                       self.helpRunBattleId,
                       'needs help' if needsHelp else 'friendly',
                       len(self.helpRunRoute)))
        return True

    def __thinkHelpRun(self, now):
        """Run to another bot's battle, then join it like any late arrival."""
        battle = self.manager.air.doId2do.get(self.helpRunBattleId)
        if battle is None:
            self.__endHelpRun('battle ended')
            return
        if self.toon.getBattleId() != 0:
            # Something else signed this Toon in (a Cog walked into it on the
            # way).  Follow the battle it is actually in.
            self.helpRunRoute = None
            self.assistingBattle = True
            self.state = 'battle'
            self.sawBattle = False
            self.battleGraceUntil = now + 8.0
            return
        if now >= self.helpRunDeadline:
            self.__endHelpRun('took too long')
            return
        try:
            if not battle.toonCanJoin():
                self.__endHelpRun('battle is full')
                return
        except Exception:
            self.__endHelpRun('battle is unusable')
            return

        route = self.helpRunRoute or []
        arrived = self.helpRunLeg >= len(route)
        if not arrived:
            zoneId, target = route[self.helpRunLeg]
            if zoneId is not None and self.toon.zoneId != zoneId:
                # Location only, so the Toon stays inside the street collision
                # scene it is running through.
                self.toon.b_setLocation(self.toon.parentId, zoneId)
                try:
                    self.toon.sendCurrentPosition()
                except Exception:
                    pass
            if not self.__rebuildWalkerForZone():
                self.__endHelpRun('no collision scene')
                return
            walk = self.__streetStep(max(globalClock.getDt(), 0.0), target,
                                     navKey='helpRun',
                                     arriveDistance=HUNT_LEG_PASS_DISTANCE,
                                     passThrough=True)
            if walk in (WALK_ARRIVED, WALK_FAILED):
                # A blocked waypoint corners to the next leg rather than
                # abandoning the whole run over one Cog standing in the way; the
                # deadline above still bounds a route that is genuinely hopeless.
                self.helpRunLeg += 1
                arrived = self.helpRunLeg >= len(route)
            if not arrived:
                return

        # Standing at the battle: join it exactly as a late player would.
        # Location only -- the helper ran here along this same street branch,
        # so reparenting would drop it out of the collision world it is
        # standing in (see __startHuntBattle for the full reasoning).
        if self.toon.zoneId != getattr(battle, 'zoneId', self.toon.zoneId):
            self.toon.b_setLocation(self.toon.parentId, battle.zoneId)
            try:
                self.toon.sendCurrentPosition()
            except Exception:
                pass
        if not self.manager.joinPlayerBattle(self, battle):
            self.__endHelpRun('battle would not take it')
            return
        self.helpRunRoute = None
        self.helpRunLeg = 0
        self.helpRunBattleId = 0
        self.assistingBattle = True
        self.state = 'battle'
        self.sawBattle = False
        self.battleGraceUntil = now + 8.0
        self.log.info('HELP', '%s(%s) arrived on foot and joined battle %s' %
                      (self.toon.getName(), self.toon.doId,
                       getattr(battle, 'doId', '?')))

    def handlePlayerHelpResponse(self, playerId, accepted, source):
        """Receive one scoped typed-chat or SpeedChat answer from the manager."""
        if (self.state != 'askHelp' or self.helpStage != 'player'
                or self.helpPlayerId != playerId):
            return
        now = globalClock.getFrameTime()
        if accepted:
            self.saySpeedChat(random.choice((500, 508, 1416)))
            self.log.info('HELP', '%s(%s) got a %s Yes from player %s' %
                          (self.toon.getName(), self.toon.doId, source,
                           playerId))
            if self.__beginLeadingPlayer(now, playerId):
                return
            self.helpPlayerId = None
            self.helpStage = 'playerAccepted'
            # Standing at the Cog already: give the player enough time to run
            # into the battle circle instead of lunging at it immediately.
            self.helpUntil = now + random.uniform(2.0, 3.5)
            return

        self.helpPlayerId = None
        self.saySpeedChat(random.choice((501, 504)))
        self.log.info('HELP', '%s(%s) got a %s No from player %s; asking a bot'
                      % (self.toon.getName(), self.toon.doId, source, playerId))
        helper = self.manager.reserveBotHelper(self)
        if helper is not None:
            self.__beginBotHelp(helper)
        else:
            self.helpStage = 'startSolo'
            self.helpUntil = now + random.uniform(0.5, 1.0)

    def __beginBotHelp(self, helper):
        self.state = 'askHelp'
        self.helpStage = 'bot'
        self.helpPlayerId = None
        self.helpUntil = (globalClock.getFrameTime() +
                          random.uniform(*BOT_HELP_REPLY_SECONDS))
        self.saySpeedChat(random.choice((514, 508)))
        self.log.info('HELP', '%s(%s) asked bot %s(%s) for battle help' %
                      (self.toon.getName(), self.toon.doId,
                       helper.toon.getName(), helper.toon.doId))

    def __tryBeginHelpRequest(self):
        """Ask a nearby player for backup; True when a request was sent.

        Whether this bot wants help is decided once per Cog, but *who* it asks
        is looked for repeatedly as the bot runs up the block -- asking is only
        worth anything while there is still a walk to share, and the player it
        should ask is whoever happens to be out here at the time.  Consuming
        the attempt on the first empty street (which is what a single early
        call used to do) is what left bots fighting alone.
        """
        if self.helpAttempted:
            return False
        if not self.helpRolled:
            self.helpRolled = True
            self.helpWanted = (
                getattr(self.manager, 'wantHelpRequests', True)
                and random.random() <= getattr(
                    self.manager, 'helpRequestChance', 1.0))
        if not self.helpWanted:
            self.helpAttempted = True
            return False

        now = globalClock.getFrameTime()
        if now < self.helpScanAt:
            return False
        self.helpScanAt = now + HELP_SCAN_PERIOD

        player = self.manager.findNearbyRealPlayer(self)
        if player is None:
            # Nobody to ask yet.  Keep the attempt open so the bot can still
            # invite someone it passes further up the street.
            return False

        self.helpAttempted = True
        self.helpSuit = self.huntSuit
        replySeconds = getattr(
            self.manager, 'helpResponseTimeout', HELP_REPLY_SECONDS)
        if self.manager.registerPlayerHelpRequest(
                self, player.doId, timeout=replySeconds):
            self.state = 'askHelp'
            self.helpStage = 'player'
            self.helpPlayerId = player.doId
            self.helpUntil = globalClock.getFrameTime() + replySeconds
            playerPos = player.getPos()
            toonPos = self.toon.getPos()
            self.helpReturnH = self.toon.getH()
            self.toon.setH(math.degrees(math.atan2(
                -(playerPos[0] - toonPos[0]), playerPos[1] - toonPos[1])))
            # Asking is a pause in the run, not a slide: release the movement
            # inputs so the Toon is stood still facing whoever it is addressing.
            if self.walker is not None:
                self.walker.setInputs()
            self.__resetLocalNavigation()
            self.__resumeLocomotion()
            self.saySpeedChat(random.choice((513, 514)))
            self.log.info('HELP', '%s(%s) asked player %s(%s) for battle help'
                          % (self.toon.getName(), self.toon.doId,
                             player.getName(), player.doId))
            return True

        # The player became ineligible between the scan and the registration
        # (already answering another bot, on cooldown, walked off).  That is
        # not a refusal, so the AI-helper fallback stays reserved for an
        # explicit human No.
        self.helpSuit = None
        return False

    def __distanceToSuit(self, suit):
        """Planar distance from the bot to the spot it means to fight at."""
        target = self.huntTarget
        if target is None:
            target = self.manager.streetBattlePos(suit)
        if target is None:
            target = suitWorldPos(suit)
        if target is None:
            return 0.0
        return self.__distanceTo(target)

    def __beginLeadingPlayer(self, now, playerId):
        """Walk the player who said yes over to the Cog; True when leading.

        False means there is nothing to lead: the Cog is already right here, so
        the caller just pauses briefly and opens the battle where both Toons
        are standing.
        """
        suit = self.helpSuit or self.huntSuit
        if suit is None or suit.isDeleted():
            return False
        if self.__distanceToSuit(suit) < HELP_LEAD_MIN_DISTANCE:
            return False
        player = self.manager.air.doId2do.get(playerId)
        if player is None or player.isDeleted() or player.getHp() <= 0:
            return False
        self.helpPlayerId = playerId
        self.helpStage = 'lead'
        self.helpUntil = 0.0
        self.helpLeadUntil = now + HELP_LEAD_LIMIT
        self.helpLeadNudgeAt = now + random.uniform(*HELP_LEAD_NUDGE_SECONDS)
        self.helpLeadWaiting = False
        self.helpReturnH = None
        self.__resumeLocomotion()
        self.saySpeedChat(BotChat.helpSpeedChat('followMe'))
        self.log.info('HELP', '%s(%s) is leading player %s to Cog %s on foot '
                      '(%.0f units away)' %
                      (self.toon.getName(), self.toon.doId, playerId,
                       getattr(suit, 'doId', '?'),
                       self.__distanceToSuit(suit)))
        return True

    def __thinkLeadPlayer(self, now, suit):
        """Run the hunt route at a pace the following player can keep up with."""
        player = self.manager.air.doId2do.get(self.helpPlayerId)
        if (player is None or player.isDeleted() or player.getHp() <= 0
                or not self.manager.sameLocalArea(self.toon, player)):
            # They logged off, went sad, or left the block.  The invitation is
            # over, but the Cog is still the reason the bot came out here.
            self.__finishLeading(now, 'lost')
            return
        if now >= self.helpLeadUntil:
            self.__finishLeading(now, 'timeout')
            return
        if not self.__rebuildWalkerForZone():
            self.__finishLeading(now, 'noWalker')
            return

        playerPos = player.getPos()
        gap = self.__distanceTo(playerPos)
        if self.helpLeadWaiting:
            if gap > HELP_LEAD_RESUME_DISTANCE:
                # Hold here facing them, and say so now and then, exactly like
                # a player waiting at a corner for a friend to catch up.
                if self.walker is not None:
                    self.walker.setInputs()
                self.__faceToward(playerPos)
                if now >= self.helpLeadNudgeAt:
                    self.helpLeadNudgeAt = now + random.uniform(
                        *HELP_LEAD_NUDGE_SECONDS)
                    self.saySpeedChat(BotChat.helpSpeedChat('waitingForYou'))
                return
            self.helpLeadWaiting = False
            self.__resumeLocomotion()
            self.saySpeedChat(BotChat.helpSpeedChat('thisWay'))
        elif gap > HELP_LEAD_WAIT_DISTANCE:
            self.helpLeadWaiting = True
            self.helpLeadNudgeAt = now + random.uniform(*HELP_LEAD_NUDGE_SECONDS)
            if self.walker is not None:
                self.walker.setInputs()
            self.__faceToward(playerPos)
            self.saySpeedChat(BotChat.helpSpeedChat('waitingForYou'))
            return

        # Same retarget rule the ordinary hunt uses: the Cog is walking its own
        # patrol while these two run at it, so meet it where it actually is.
        if now >= self.huntRetargetAt:
            self.huntRetargetAt = now + HUNT_RETARGET_PERIOD
            if suit.zoneId != self.huntZone:
                battlePos = self.manager.streetBattlePos(suit)
                if battlePos is not None:
                    route = self.__routeTo(
                        self.huntBranch, battlePos, suit.zoneId)
                    if route is None:
                        self.__finishLeading(now, 'lost')
                        return
                    self.__setHuntRoute(
                        route, battlePos, resetDeadline=False)

        dt = max(globalClock.getDt(), 0.0)
        # Same close-in as the ordinary hunt: lead the player all the way to the
        # Cog, not to the battle cell the Cog has already walked away from.
        arrived, gap = self.__closeOnSuit(dt, suit, navKey='lead-close')
        if not arrived and (gap is None or gap > HUNT_FINAL_APPROACH_DISTANCE):
            routeComplete = self.__followHuntRoute(dt)
            if routeComplete:
                # The route ends on a fixed zone battle cell, not on the Cog,
                # which keeps walking.  From the end of the sidewalk route,
                # run at its live position and do not call that arrival until
                # the two collision solids are touching.
                arrived, gap = self.__closeOnSuit(
                    dt, suit, navKey='lead-close', forceDirect=True)
        if arrived:
            self.__finishLeading(now, 'arrived')

    def __finishLeading(self, now, reason):
        """Stop leading and open the battle the walk was heading for."""
        self.helpLeadWaiting = False
        self.helpLeadUntil = 0.0
        if reason == 'arrived':
            self.saySpeedChat(BotChat.helpSpeedChat('almostThere'))
        self.log.info('HELP', '%s(%s) finished leading player %s (%s)' %
                      (self.toon.getName(), self.toon.doId,
                       self.helpPlayerId, reason))
        self.helpPlayerId = None
        if reason == 'arrived':
            # Both Toons are at the Cog; let the player take the last step in.
            self.helpStage = 'playerAccepted'
            self.helpUntil = now + random.uniform(1.5, 2.5)
            return
        # The walk fell apart.  Hand back to the ordinary hunt, which will
        # either engage the Cog or find another reason to be on this street.
        self.__clearHelpConversation()
        self.state = 'hunt'

    def __clearHelpConversation(self, releaseHelper=True, cooldown=True):
        try:
            self.manager.cancelPlayerHelpRequest(
                self, self.helpPlayerId, cooldown=cooldown)
            if releaseHelper:
                self.manager.releaseBotHelper(self)
        except Exception:
            pass
        self.helpStage = None
        self.helpUntil = 0.0
        self.helpPlayerId = None
        self.helpSuit = None
        self.helpReturnH = None

    def __thinkAskHelp(self, now):
        suit = self.helpSuit or self.huntSuit
        if suit is None or suit.isDeleted():
            self.__clearHelpConversation()
            self.state = 'hunt'
            self.__reacquireOrLeave(now)
            return
        if self.helpStage == 'lead':
            # Leading is the one stage that moves, so it runs every frame
            # rather than waiting on a reply timer.
            self.__thinkLeadPlayer(now, suit)
            return
        if now < self.helpUntil:
            return

        stage = self.helpStage
        useBotHelper = stage == 'bot'
        if stage == 'player':
            # Silence is not a refusal.  Release only this prompt and let the
            # player decide whether to walk into the normally joinable battle.
            self.manager.cancelPlayerHelpRequest(
                self, self.helpPlayerId, cooldown=True)
            self.helpPlayerId = None
        if stage not in ('player', 'playerAccepted', 'bot', 'startSolo'):
            self.__clearHelpConversation()
            self.state = 'hunt'
            self.__reacquireOrLeave(now)
            return

        if not self.__startHuntBattle(useReservedHelper=useBotHelper):
            self.__clearHelpConversation()
            self.state = 'hunt'
            self.__reacquireOrLeave(now)

    # ------------------------------------------------------------------ #
    # Street cog hunt ('hunt' state) and battle ('battle' state)
    #
    # The bot steps out of the playground onto a street near a Cog it needs,
    # collision-walks the sidewalk and closes on the live Cog, then asks the
    # real battle (the same server path a client's requestBattle triggers).
    # From there the battle drives the bot's gag choices (see
    # DistributedBattleBaseAI + BotBattleAI); the brain just waits for the
    # fight to end, then hunts again, turns the task in, or goes home sad.

    def __setHuntRoute(self, route, target, resetDeadline=True):
        """Adopt a street route; refuse an unplanned straight-line shortcut.

        The only intentional off-graph movement is ``__closeOnSuit``'s final
        run at a live Cog.  A missing graph route here may otherwise send the
        Toon diagonally through a building or across an unseen street zone.
        """
        if not route:
            return False
        self.huntTarget = target
        self.huntLeg = 0
        self.huntLegSkips = 0
        self.huntRoute = self.__offsetStreetRoute(
            route, fromPos=tuple(self.toon.getPos()))
        suit = self.huntSuit
        self.huntZone = suit.zoneId if suit is not None else None
        self.huntRetargetAt = globalClock.getFrameTime() + HUNT_RETARGET_PERIOD
        if not resetDeadline:
            return True
        # Sized off the actual walk: a Cog three blocks away is a long run, and
        # the old flat 12s deadline would abandon it halfway.
        distance = 0.0
        pos = self.toon.getPos()
        prev = (pos[0], pos[1])
        for _zone, legPos in (route or [(None, target)]):
            distance += math.hypot(legPos[0] - prev[0], legPos[1] - prev[1])
            prev = (legPos[0], legPos[1])
        travel = distance / max(OTPGlobals.ToonForwardSpeed *
                                self.runSpeedScale, 1.0)
        self.huntUntil = globalClock.getFrameTime() + travel * 2.0 + 8.0
        self.huntCloseExtended = False
        return True

    def __sameStreetBranch(self, suit):
        """Whether the bot and ``suit`` are walking the same street branch."""
        try:
            return (ZoneUtil.getBranchZone(self.toon.zoneId) ==
                    ZoneUtil.getBranchZone(suit.zoneId))
        except Exception:
            return False

    def __closeOnSuit(self, dt, suit, navKey='hunt-close', forceDirect=False):
        """Walk the last stretch at the Cog itself.  ``(arrived, gap)``.

        The street route ends on the zone's fixed battle cell, but a Cog is
        walking its own patrol and is somewhere else by the time the bot gets
        there.  Once the two are in the same zone and close enough to see each
        other, the route stops mattering: the bot runs straight at the Cog's
        live position and engages only when it is touching it, which is what a
        player does and what stops the fight assembling around a Toon that
        stopped half a block away.

        ``gap`` is None when the Cog is on another street or has no resolvable
        position (in a building, in a battle, being removed), in which case the
        caller should keep following its route.
        """
        # Branch, not visgroup zone.  Every visgroup of one street shares a
        # coordinate space and a collision world, so a Cog two visgroups up the
        # block is walkable-to and its distance is meaningful.  Demanding an
        # exact zone match meant a bot standing a few feet from its Cog could
        # be told the Cog was unreachable, purely because an invisible
        # visibility boundary ran between them -- so it kept plodding to a
        # battle cell the Cog had long since left.
        if not self.__sameStreetBranch(suit):
            return False, None
        # Never suit.getPos(): the AI leaves a Cog's NodePath at the origin for
        # its whole life, so that reads (0, 0, 0) for every Cog on the street.
        suitPos = suitWorldPos(suit)
        if suitPos is None:
            return False, None
        pos = self.toon.getPos()
        gap = math.hypot(suitPos[0] - pos[0], suitPos[1] - pos[1])
        if gap <= HUNT_ENGAGE_DISTANCE:
            return True, gap
        if gap > HUNT_FINAL_APPROACH_DISTANCE and not forceDirect:
            return False, gap
        if self.huntRoute is not None:
            self.huntRoute = None
            self.huntLeg = 0
        self.huntTarget = suitPos
        arrived = self.__streetStep(
            dt, suitPos, navKey=navKey,
            arriveDistance=HUNT_ENGAGE_DISTANCE) == WALK_ARRIVED
        return arrived, gap

    def __routeTo(self, branch, target, targetZone):
        return self.manager.streetRoute(
            branch, tuple(self.toon.getPos()), target, toZone=targetZone)

    def __followHuntRoute(self, dt):
        """Walk the current street route; True once the last leg is reached.

        Crossing into the next street zone is a plain location change while the
        bot keeps running, the same way the suit planner hands a walking Cog
        over between zones -- no teleport, no break in stride.
        """
        route = self.huntRoute
        if not route:
            return self.__streetStep(dt, self.huntTarget,
                                     navKey='hunt') == WALK_ARRIVED
        if self.huntLeg >= len(route):
            return True
        zone, legPos = route[self.huntLeg]
        if zone is not None and self.toon.zoneId != zone:
            # Exactly what DistributedSuitAI.__enterZone does for a Cog walking
            # off the end of a block: change zone and keep going.  No re-parent
            # and no clearSmoothing -- both are for relocations, and either one
            # here would put a hitch in the middle of the run.  Deliberately no
            # b_setParent either: that would pull the Toon out of the branch
            # collision scene it is walking in and into the new visgroup zone's
            # empty render, where nothing would stop it any more.
            self.toon.b_setLocation(self.toon.parentId, zone)
            try:
                self.toon.sendCurrentPosition()
            except Exception:
                pass
        # A route leg is a point to run *through*.  Treat it as reached within a
        # generous band (past the standoff a Cog would stop the walker at), and
        # if something blocks the last few feet fail fast (passThrough) so the
        # bot corners to the next leg rather than shuffling in place at it.
        walk = self.__streetStep(
            dt, legPos, navKey='hunt-%s' % self.huntLeg,
            arriveDistance=HUNT_LEG_PASS_DISTANCE, passThrough=True)
        if walk == WALK_ARRIVED:
            self.huntLeg += 1
        elif walk == WALK_FAILED:
            # Retrying the same unreachable waypoint is what left bots reversing
            # and turning on the spot next to a Cog for the whole hunt: the leg
            # never advanced, so nothing else could ever happen.  Corner into
            # the next leg instead.
            self.huntLegSkips += 1
            self.log.debug('HUNT', '%s(%s) could not reach hunt leg %s; '
                           'moving on to the next one' %
                           (self.toon.getName(), self.toon.doId, self.huntLeg))
            self.huntLeg += 1
            self.__resetLocalNavigation()
            if self.huntLegSkips > HUNT_MAX_LEG_SKIPS:
                # Too much of this route is blocked to still be following it.
                # Report completion so the caller finishes with a direct close
                # on the Cog's live position.
                self.huntRoute = None
                self.huntLeg = 0
                return True
        return self.huntLeg >= len(route)

    def __enterStreet(self, branch, spec):
        """Cross into ``branch`` on foot, through the tunnel, if we can.

        A player is never simply moved from a playground onto a street: they
        run into the tunnel, the client plays the walk-in, and they walk out of
        the matching tunnel on the far side.  When the bot is stood at the
        mouth this does the same thing, in two steps separated by the length of
        the movie.  Everything that cannot be done that way -- a bot that never
        reached the tunnel, a street with no mapped tunnel -- still falls
        through to the immediate crossing below, because a bot stranded in the
        playground is worse than one that stepped across without ceremony.
        """
        origin = self.__playgroundTunnelOrigin(branch)
        if origin is not None and self.__atTunnelMouth(origin):
            duration, entryX = BotTunnels.sendTunnelOut(self.toon, origin)
            self.toon.b_setAnimState('run', 1.0)
            if self.walker is not None:
                # The clients own this Toon's transform for the length of the
                # movie.  Stop driving it, or the AI and the movie fight and
                # the Toon snaps back when smoothing resumes.
                self.walker.setInputs()
            now = globalClock.getFrameTime()
            self.tunnelPlan = (branch, spec)
            self.tunnelEntryX = entryX
            self.tunnelUntil = now + duration
            self.movieHoldUntil = self.tunnelUntil
            # Claim the branch now, not when the crossing completes: the
            # population director reads assignedStreetBranch every pass and
            # would otherwise send a second wave to this street while this bot
            # is still inside the tunnel.
            self.huntBranch = branch
            self.state = 'tunnelOut'
            self.log.info('HUNT', '%s(%s) is running into the tunnel to '
                          'street %s' %
                          (self.toon.getName(), self.toon.doId, branch))
            return True
        return self.__crossToStreet(branch, spec)

    def __playgroundTunnelOrigin(self, branch):
        """tunnel_origin of the playground tunnel leading to ``branch``."""
        _name, tunnelPoi = self.__tunnelDataForBranch(branch)
        origin = tunnelPoi.get('origin') if tunnelPoi else None
        if origin is None or len(origin) != 4:
            return None
        return tuple(origin)

    def __atTunnelMouth(self, origin, limit=TUNNEL_MOUTH_DISTANCE):
        """Whether the bot actually walked to this tunnel rather than near it."""
        pos = self.toon.getPos()
        return math.hypot(origin[0] - pos[0], origin[1] - pos[1]) <= limit

    def __thinkTunnelOut(self, now):
        """The walk-in movie has played; step out on the far side."""
        if now < self.tunnelUntil:
            return
        plan = self.tunnelPlan
        self.tunnelPlan = None
        if plan is None:
            self.__returnToPlayground()
            return
        branch, spec = plan
        if not self.__crossToStreet(branch, spec, emerge=True):
            # The street would not take the bot after all.  It is standing
            # inside a tunnel it cannot leave forwards, so put it back in the
            # playground rather than leave it invisible.
            self.__returnToPlayground()

    def __emergeFromTunnel(self):
        """Walk out of the street-side tunnel, if this street has one mapped.

        Called once the bot is already located on the street.  The street's own
        DNA names the tunnel back to this hood's playground, which is exactly
        the tunnel a player emerges from (Place.enterTunnelIn resolves the same
        node through HoodMgr.makeLinkTunnelName).
        """
        zoneConfig = self.manager.zoneConfigFor(self.toon.zoneId)
        if zoneConfig is None:
            zoneConfig = self.zoneConfig
        world = self.manager.getCollisionWorld(self.toon, zoneConfig)
        if world is None:
            return
        try:
            homeZone = ZoneUtil.getCanonicalHoodId(self.homeZone or
                                                   self.toon.zoneId)
            origin = world.tunnelOrigins().get(homeZone)
        except Exception:
            origin = None
        if origin is None:
            return

        # Where the emergence movie leaves the Toon.  Move there first and
        # confirm it is standable: if this street's exit point is somewhere the
        # walker cannot stand, staying at the entry the route was built from is
        # far better than emerging into thin air.
        endPos = BotTunnels.tunnelToWorld(origin, self.tunnelEntryX *
                                          BotTunnels.TUNNEL_IN_X_SCALE,
                                          BotTunnels.TUNNEL_IN_END_Y)
        previous = tuple(self.toon.getPos())
        previousH = self.toon.getH()
        self.toon.setPosHpr(endPos[0], endPos[1], endPos[2],
                            BotTunnels.facingOutOf(origin), 0, 0)
        if self.walker is not None:
            self.walker.setInputs()
            if not self.walker.placeOnFloor():
                self.toon.setPosHpr(previous[0], previous[1], previous[2],
                                    previousH, 0, 0)
                self.walker.placeOnFloor()
                self.log.info('HUNT', '%s(%s) found no floor at street %s\'s '
                              'tunnel exit; stepping out at the entry instead'
                              % (self.toon.getName(), self.toon.doId,
                                 self.toon.zoneId))
                return

        duration, _endPos = BotTunnels.sendTunnelIn(self.toon, origin,
                                                    self.tunnelEntryX)
        self.toon.b_setAnimState('run', 1.0)
        self.movieHoldUntil = globalClock.getFrameTime() + duration
        try:
            self.toon.b_clearSmoothing()
            self.toon.sendCurrentPosition()
        except Exception:
            pass

    def __crossToStreet(self, branch, spec, emerge=False):
        buildingSpec = self.huntBuildingSpec
        taskPoiName = (spec.get('_taskVisitPoi')
                       if isinstance(spec, dict) else None)
        taskPoi = self.pois.get(taskPoiName, {}) if taskPoiName else {}
        # A BuildingQuest is its own street activity.  Do not select a random
        # Cog first merely because BuildingQuest inherits CogQuest upstream.
        suit = (None if (buildingSpec or taskPoiName) else
                self.manager.findHuntableSuit(branch, spec))
        self.homeZone = self.homeZone or self.toon.zoneId
        _tunnelName, tunnelPoi = self.__tunnelDataForBranch(branch)
        preferredZone = tunnelPoi.get('targetZone')

        battlePos = (self.manager.streetBattlePos(suit)
                     if suit is not None else None)
        # Always enter at the tunnel side of the assigned branch.  Some generated
        # graphs do not expose the exact preferred target zone, so retry without
        # that filter before declaring the whole street unusable.
        approach = self.manager.streetPatrolEntry(
            branch, preferredZone=preferredZone)
        if approach is None:
            approach = self.manager.streetPatrolEntry(
                branch, preferredZone=None)
        if approach is None:
            self.log.info('HUNT', '%s(%s) could not find a walkable street '
                          'entry for branch %s' %
                          (self.toon.getName(), self.toon.doId, branch))
            return False

        spawnZone, spawn, entryRoute = approach
        if taskPoiName:
            target = tuple(taskPoi.get('pos', ()))
            if len(target) != 3:
                return False
            route = self.manager.streetBuildingRoute(
                branch, taskPoi.get('block'), spawn, target,
                toZone=taskPoi.get('exteriorZone'))
            if route is None:
                self.log.info('TASK', '%s(%s) had no sidewalk route from the '
                              'street entrance to NPC shop %s' %
                              (self.toon.getName(), self.toon.doId,
                               taskPoi.get('npcId', '?')))
                return False
        elif battlePos is not None:
            route = self.manager.streetRoute(
                branch, spawn, battlePos, toZone=suit.zoneId)
            if route is None:
                self.log.info('HUNT', '%s(%s) had no walkable route from the '
                              'street entrance to Cog %s' %
                              (self.toon.getName(), self.toon.doId,
                               getattr(suit, 'doId', '?')))
                return False
            target = battlePos
        else:
            route = entryRoute
            target = route[-1][1] if route else spawn

        if self.walker is not None:
            self.walker.destroy()
            self.walker = None
        self.walkerCollisionZone = None
        firstTarget = route[0][1] if route else target
        h = math.degrees(math.atan2(-(firstTarget[0] - spawn[0]),
                                    firstTarget[1] - spawn[1]))
        previousZone = self.toon.zoneId
        previousPos = tuple(self.toon.getPos())
        previousH = self.toon.getH()
        self.toon.setPosHpr(spawn[0], spawn[1], spawn[2], h, 0, 0)
        self.toon.b_setLocation(self.toon.parentId, spawnZone)
        self.toon.b_setParent(OTPGlobals.SPRender)

        # The street has to be walkable before the bot commits to standing on
        # it.  A Toon that cannot be stopped by a wall is not walking the
        # street the way a player does, so a street whose collision scene will
        # not load is simply not a street this bot goes to -- it returns to the
        # playground and the director gives it somewhere else to be.
        if not self.__rebuildWalkerForZone():
            self.toon.b_setLocation(self.toon.parentId, previousZone)
            self.toon.b_setParent(OTPGlobals.SPRender)
            self.toon.setPosHpr(previousPos[0], previousPos[1], previousPos[2],
                                previousH, 0, 0)
            try:
                self.toon.b_clearSmoothing()
                self.toon.sendCurrentPosition()
            except Exception:
                pass
            self.log.info('HUNT', '%s(%s) skipped street %s: no collision '
                          'scene, so it cannot walk it like a player' %
                          (self.toon.getName(), self.toon.doId, spawnZone))
            return False

        try:
            self.toon.b_clearSmoothing()
            self.toon.sendCurrentPosition()
        except Exception:
            pass
        if emerge:
            # The bot walked into the playground tunnel a moment ago; walk it
            # out of the matching one here.  This also moves the Toon onto the
            # tunnel's own exit point, which is a legal standing spot and is
            # within a few feet of the street entry node the route starts from.
            self.__emergeFromTunnel()
        self.huntBranch = branch
        self.huntSpec = spec
        self.huntSuit = suit
        self.__setHuntRoute(route, target)
        self.helpAttempted = False
        self.helpRolled = False
        self.assistingBattle = False
        self.state = 'hunt'

        if taskPoiName:
            self.pendingNpcVisitPoi = taskPoiName
            self.patrolUntil = 0.0
            self.patrolArrived = False
            self.patrolEmoteSent = False
            self.log.info('TASK', '%s(%s) stepped onto street %s and is '
                          'following the sidewalk to NPC shop %s (%s legs)' %
                          (self.toon.getName(), self.toon.doId, spawnZone,
                           taskPoi.get('npcId', '?'), len(route)))
            return True

        if buildingSpec:
            # The Toon has now visibly emerged from the playground tunnel.  From
            # here it follows the real street graph to a matching building door.
            if self.__tryEnterBuilding(force=True, spec=buildingSpec):
                self.log.info('BLDG', '%s(%s) entered street %s for its '
                              'Cog-building toontask' %
                              (self.toon.getName(), self.toon.doId, spawnZone))
                return True
            # No matching elevator may be open this exact frame.  Stay on the
            # street and retry after a short patrol instead of disappearing.
            self.patrolUntil = self.huntUntil
            self.patrolArrived = False
            self.patrolEmoteAt = globalClock.getFrameTime() + random.uniform(3.0, 7.0)
            self.patrolEmoteSent = False
            self.log.info('BLDG', '%s(%s) found no boardable task building yet; '
                          'patrolling street %s before retrying' %
                          (self.toon.getName(), self.toon.doId, spawnZone))
            return True

        if suit is None:
            self.patrolUntil = self.huntUntil
            self.patrolArrived = False
            self.patrolEmoteAt = globalClock.getFrameTime() + random.uniform(3.0, 7.0)
            self.patrolEmoteSent = False
            self.log.info('HUNT', '%s(%s) stepped onto quiet street %s and '
                          'started patrolling (%s legs)' %
                          (self.toon.getName(), self.toon.doId, spawnZone,
                           len(route) if route else 0))
        else:
            self.patrolUntil = 0.0
            self.patrolArrived = False
            self.patrolEmoteSent = False
            self.log.info('HUNT', '%s(%s) stepped onto street %s and is '
                          'running to a Cog in %s (%s legs)' %
                          (self.toon.getName(), self.toon.doId, spawnZone,
                           suit.zoneId, len(route) if route else 0))
        return True

    def __refreshPendingNpcPoi(self):
        """Refresh one synthetic shop POI without losing its task metadata."""
        name = self.pendingNpcVisitPoi
        oldPoi = self.pois.get(name, {})
        npcId = oldPoi.get('npcId')
        if npcId is None:
            return None
        fresh = self.manager.npcVisitPoi(
            npcId, referenceZone=self.homeZone or self.toon.zoneId)
        if fresh is None:
            return None
        fresh = dict(fresh)
        for key in ('taskObjectiveComplete', 'taskQuestId'):
            if key in oldPoi:
                fresh[key] = oldPoi[key]
        self.pois[name] = fresh
        return fresh

    def __beginStreetTaskWait(self, restoring=False):
        """Wait outside a landmark while its real building FSM changes state."""
        self.__resumeLocomotion()
        if self.walker is not None:
            self.walker.setInputs()
        self.state = 'streetTaskWait'
        self.streetTaskWaitingForRestore = bool(restoring)
        self.streetTaskRetryAt = globalClock.getFrameTime()
        self.streetTaskWaitUntil = (globalClock.getFrameTime() +
                                    STREET_TASK_RESTORE_SECONDS)

    def __beginNpcCogBuilding(self, poi, live):
        """Start a public, task-owned run for the Cog-held NPC landmark."""
        if (not getattr(self.manager, 'wantBuildings', False)
                or not self.readyForBuilding()):
            return False
        building = live.get('building')
        elevator = live.get('elevator')
        if building is None or elevator is None:
            return False
        try:
            if elevator.isDeleted() or not elevator.avIsOKToBoard(self.toon):
                return False
        except Exception:
            return False
        branch = poi.get('branch') or self.huntBranch
        target = self.manager.buildingFrontDoorPoint(
            branch, poi.get('block')) or tuple(poi.get('pos', ()))
        if len(target) != 3:
            return False
        route = self.manager.streetBuildingRoute(
            branch, poi.get('block'), tuple(self.toon.getPos()), target,
            toZone=live.get('exteriorZone') or poi.get('exteriorZone'))
        if route is None:
            return False

        self.__clearRoute()
        self.state = 'building'
        self.huntBranch = branch
        self.huntSuit = None
        self.buildingElevator = elevator
        self.buildingDoId = getattr(building, 'doId', 0)
        self.buildingInteriorId = 0
        self.buildingTarget = tuple(target)
        self.buildingDoorZone = (live.get('exteriorZone') or
                                 poi.get('exteriorZone') or self.toon.zoneId)
        self.buildingSkipRecruit = False
        self.buildingTaskRun = True
        self.buildingGroupId = 0
        self.buildingGroupHasHuman = False
        self.__setHuntRoute(route, self.buildingTarget)
        self.buildingDeadline = (globalClock.getFrameTime() +
                                 BUILDING_APPROACH_SECONDS)
        self.__setBuildingStage('approach')
        self.saySpeedChat(random.choice((1103, 1104)))
        self.log.info('BLDG', '%s(%s) found NPC shop %s under Cog control and '
                      'is walking to its real elevator' %
                      (self.toon.getName(), self.toon.doId,
                       poi.get('npcId', '?')))
        return True

    def __thinkStreetTaskVisit(self, now):
        """Finish a sidewalk trip, then enter the shop or liberate it first."""
        dt = max(globalClock.getDt(), 0.0)
        if self.huntTarget is not None and not self.__followHuntRoute(dt):
            if now >= self.huntUntil:
                self.__leaveStreet()
            return
        self.huntTarget = None
        self.huntRoute = None
        self.huntLeg = 0
        poi = self.__refreshPendingNpcPoi()
        if poi is None:
            if now >= self.huntUntil:
                self.__leaveStreet()
            return
        live = self.manager.resolveNpcBuilding(poi)
        if live is None:
            self.__beginStreetTaskWait(restoring=False)
            return
        if live.get('toonOwned'):
            if self.__beginVisit(self.pendingNpcVisitPoi):
                return
            self.__beginStreetTaskWait(restoring=True)
            return
        if live.get('cogOwned'):
            if self.__beginNpcCogBuilding(poi, live):
                return
            self.__beginStreetTaskWait(restoring=False)
            return
        self.__beginStreetTaskWait(restoring=True)

    def __thinkStreetTaskWait(self, now):
        if now < self.streetTaskRetryAt:
            return
        self.streetTaskRetryAt = now + STREET_TASK_RETRY_SECONDS
        if now >= self.streetTaskWaitUntil:
            self.log.info('TASK', '%s(%s) stopped waiting for NPC shop %s to '
                          'finish changing ownership' %
                          (self.toon.getName(), self.toon.doId,
                           self.pendingNpcVisitPoi))
            self.__leaveStreet()
            return
        if not self.__rebuildWalkerForZone():
            return
        poi = self.__refreshPendingNpcPoi()
        if poi is None:
            return
        live = self.manager.resolveNpcBuilding(poi)
        if live is None:
            return
        if live.get('toonOwned'):
            if self.__beginVisit(self.pendingNpcVisitPoi):
                return
            return
        if (live.get('cogOwned') and
                not self.streetTaskWaitingForRestore and
                self.__beginNpcCogBuilding(poi, live)):
            return
        # A settled Cog building after our own interior ended means the team
        # lost.  Keep the task for another try, but do not advertise a second
        # group from the same failed run.
        if live.get('cogOwned') and self.streetTaskWaitingForRestore:
            self.__leaveStreet()

    def __thinkHunt(self, now):
        if not self.__rebuildWalkerForZone():
            # The collision scene went away underneath the bot -- its world was
            # swept while it stood still, or the DNA failed to reload.  Walking
            # on without one would mean walking through the scenery, so the bot
            # goes back to the playground instead.
            self.log.info('HUNT', '%s(%s) lost the collision scene for street '
                          'zone %s and is heading back' %
                          (self.toon.getName(), self.toon.doId,
                           self.toon.zoneId))
            self.__leaveStreet()
            return
        if getattr(self, 'pendingNpcVisitPoi', None):
            self.__thinkStreetTaskVisit(now)
            return
        # While out on the street, keep half an eye out for a fight to help
        # with.  A friendly Toon that passes a battle with an open seat runs
        # over and pitches in; this hands off to the 'helpRun' state and
        # returns so the rest of the hunt logic does not also run this frame.
        if self.__maybeJoinStreetBattle(now):
            return
        suit = self.huntSuit
        if suit is None and self.patrolUntil > now:
            # Walk to the waiting spot once, then remain there until the patrol
            # timer expires.  This creates the same short task/menu break a real
            # player takes between fights instead of instant Cog reacquisition.
            dt = max(globalClock.getDt(), 0.0)
            if not self.patrolArrived and self.huntTarget is not None:
                if self.__followHuntRoute(dt):
                    self.patrolArrived = True
                    self.huntTarget = None
                    self.huntRoute = None
                    self.huntLeg = 0
                    self.__resumeLocomotion()
            elif (self.patrolArrived and not self.patrolEmoteSent
                  and now >= self.patrolEmoteAt):
                self.patrolEmoteSent = True
                if random.random() < 0.45:
                    emote = random.choice((5, 7, 11))
                    self.__sendEmote(emote)
                    # Do not resume running while the one-shot emote is still
                    # visible.  Bored is intentionally omitted here because it
                    # loops and can leave a remote Toon sliding down the street.
                    self.patrolUntil = max(
                        self.patrolUntil,
                        now + IDLE_EMOTE_HOLD_SECONDS.get(emote, 2.5))
            return
        if suit is None or suit.isDeleted():
            self.__reacquireOrLeave(now)
            return
        dt = max(globalClock.getDt(), 0.0)
        # The Cog is walking its own patrol while the bot runs at it.  Meet it
        # wherever it actually is: catching up to a stale battle cell and then
        # relocating into the Cog's new zone would put the teleport straight
        # back in.
        if now >= self.huntRetargetAt:
            self.huntRetargetAt = now + HUNT_RETARGET_PERIOD
            if suit.zoneId != self.huntZone:
                battlePos = self.manager.streetBattlePos(suit)
                if battlePos is not None:
                    route = self.__routeTo(
                        self.huntBranch, battlePos, suit.zoneId)
                    if route is None:
                        self.__reacquireOrLeave(now)
                        return
                    # Keep the original deadline: re-routing must not let a bot
                    # chase a Cog around the block indefinitely.
                    self.__setHuntRoute(
                        route,
                        battlePos, resetDeadline=False)
        # Ask for backup while there is still a walk to share.  A Toon that
        # only asks once it is stood on top of the Cog has nothing to offer
        # but a fight already starting; asking from up the block means the
        # player gets invited along and the two of them arrive together.
        if (not self.helpAttempted
                and self.__distanceToSuit(suit) >= HELP_LEAD_MIN_DISTANCE
                and self.__tryBeginHelpRequest()):
            return

        arrived, gap = self.__closeOnSuit(dt, suit)
        if not arrived and (gap is None or gap > HUNT_FINAL_APPROACH_DISTANCE):
            routeComplete = self.__followHuntRoute(dt)
            if routeComplete:
                # Reaching the fixed battle cell only completes the sidewalk
                # portion.  The Cog may have patrolled far from that cell, so
                # finish with a direct, collision-resolved run to its live
                # position instead of treating the cell as battle contact.
                arrived, gap = self.__closeOnSuit(
                    dt, suit, forceDirect=True)

        if not arrived and now >= self.huntUntil:
            # A Toon that is only a few steps short gets one small direct-close
            # extension.  It still has to touch the Cog: expiring nearby is not
            # permission to open the battle from a distance.
            if (gap is not None and gap <= HUNT_CLOSE_EXTENSION_DISTANCE
                    and not getattr(self, 'huntCloseExtended', False)):
                self.huntCloseExtended = True
                self.huntUntil = now + HUNT_CLOSE_EXTENSION_SECONDS
                return
            self.__reacquireOrLeave(now)
            return
        if arrived:
            if self.__tryBeginHelpRequest():
                return
            if not self.__startHuntBattle():
                self.__reacquireOrLeave(now)

    def __startHuntBattle(self, useReservedHelper=False):
        suit = self.huntSuit
        if suit is None or suit.isDeleted():
            return False
        # This manager-side request does not pass through the client collision
        # trigger, so enforce its physical precondition here.  Route completion,
        # a help-dialogue delay, or a moving Cog must never be able to turn a
        # remote confrontation into a battle.  The precondition is *contact*,
        # measured below -- not a matching visgroup zone.  Requiring the zone to
        # match here also made the cross-zone handover a few lines down dead
        # code, so a bot that closed on a Cog across a visibility boundary was
        # refused the battle it had just run the length of the block for.
        if not self.__sameStreetBranch(suit):
            return False
        suitPos = suitWorldPos(suit)
        if suitPos is None:
            return False
        toonPos = self.toon.getPos()
        if math.hypot(suitPos[0] - toonPos[0],
                      suitPos[1] - toonPos[1]) > HUNT_ENGAGE_DISTANCE:
            return False
        if self.helpReturnH is not None:
            # The bot turned toward the addressed player while speaking; face
            # the Cog again before handing the confrontation transform to the
            # suit planner.
            self.toon.setH(self.helpReturnH)
        # Share the Cog's current zone so the battle (created in that zone)
        # contains the bot and nearby clients can see it, even if the Cog
        # walked into a new street zone during the approach.
        if self.toon.zoneId != suit.zoneId:
            # Location ONLY.  The Cog is on this same street branch, so the
            # Toon is already inside the right collision world and must stay
            # there: b_setParent(SPRender) would reparent it into the zone's
            # AIZoneData render, away from the geometry its colliders are
            # registered against.  Panda then resolves nothing while
            # isOnGround() keeps answering True, so the bot silently starts
            # walking through walls -- and the reparent plus clearSmoothing is
            # what players saw as a Toon teleporting across the street the
            # instant they answered its request for help.
            # __rebuildWalkerForZone already keeps the branch walker across
            # visgroup crossings, so nothing else is needed here.
            self.toon.b_setLocation(self.toon.parentId, suit.zoneId)
            try:
                self.toon.sendCurrentPosition()
            except Exception:
                pass
        pos = self.toon.getPos()
        if self.manager.startSuitBattle(suit, self.toon.doId,
                                        (pos[0], pos[1], pos[2]),
                                        self.toon.getH()):
            self.state = 'battle'
            self.sawBattle = False
            self.battleGraceUntil = globalClock.getFrameTime() + 8.0
            if useReservedHelper:
                # The helper answers and then runs the street to get here; it
                # joins the battle in progress when it arrives.
                if self.manager.sendReservedHelperToSuitBattle(self, suit) is None:
                    # sendReservedHelperToSuitBattle normally releases its own
                    # failures; this also covers a reservation disappearing
                    # mid-start.
                    self.manager.releaseBotHelper(self)
            # The battle now owns every participating Toon.  Keep no stale
            # directed-chat request or reservation tied to this approach.
            self.__clearHelpConversation(releaseHelper=False)
            self.log.info('HUNT', '%s(%s) started a street battle with Cog %s' %
                          (self.toon.getName(), self.toon.doId, suit.doId))
            return True
        return False

    def __reacquireOrLeave(self, now):
        # A coverage trip is intentionally task-independent. Keep its exact
        # live-building target while the elevator is briefly full or changing
        # state instead of replacing it with the resident's pinned ToonTask.
        buildingSpec = self.huntBuildingSpec
        if not (isinstance(buildingSpec, dict) and
                buildingSpec.get('_groupFinderCoverage')):
            try:
                buildingSpec = BotQuests.buildingTaskSpec(self.toon)
            except Exception:
                buildingSpec = None
        if buildingSpec and not buildingSpec.get('complete'):
            self.huntBuildingSpec = buildingSpec
            if self.__tryEnterBuilding(force=True, spec=buildingSpec):
                return
            # A matching building can be temporarily full, closed, or absent
            # after a takeover.  Remain visibly active on this same street and
            # retry rather than switching to unrelated Cogs or popping home.
            if self.__beginPatrol(now):
                return
        elif self.huntBuildingSpec is not None:
            self.huntBuildingSpec = None
            self.buildingCoverage = None

        suit = self.manager.findHuntableSuit(self.huntBranch, self.huntSpec)
        if suit is not None and now < self.huntUntil:
            battlePos = self.manager.streetBattlePos(suit)
            if battlePos is not None:
                route = self.__routeTo(
                    self.huntBranch, battlePos, suit.zoneId)
                if route is not None:
                    self.huntSuit = suit
                    self.helpAttempted = False
                    self.helpRolled = False
                    self.__setHuntRoute(route, battlePos)
                    return
        # On street duty the bot stays out: it looks for any Cog on this street
        # (then anywhere in the hood) rather than walking home the moment its
        # first target got away.
        if self.isOnStreetDuty() and self.__tryStayOnStreet(now):
            return
        self.__leaveStreet()

    def __tryStayOnStreet(self, now):
        """Find another Cog for a bot on street duty, or patrol until one walks
        by.  True when the bot remains on the street."""
        if self.toon.getHp() <= 0 or self.needsHealing():
            return False
        # The street the bot is already standing on always comes first: moving
        # to another branch relocates the bot across zones, which players see as
        # a pop, so it is a last resort before giving up and going home.
        if self.huntBranch:
            # Keep task-directed bots honest: when the requested Cog is not on
            # this block, patrol for it instead of filling time with a fight
            # that cannot advance the toontask.  Population-duty bots carry no
            # spec and are still free to engage any Cog they encounter.
            suit = self.manager.findHuntableSuit(self.huntBranch, self.huntSpec)
            if suit is not None and self.__runToSuit(
                    suit, maxRouteLength=MAX_ROAM_CHASE_DISTANCE):
                return True
        # No Cog on this street this instant.  Waiting here for one to walk up
        # beats commuting home for a few seconds, so patrol the branch the bot
        # is physically standing on.
        if self.__beginPatrol(now):
            return True
        # Never hop directly to another branch.  A player would return through
        # this tunnel and choose a different one from the playground; the
        # population director can make that assignment after the bot is home.
        return False

    def __runToSuit(self, suit, maxRouteLength=None):
        """Set the bot running along the street to ``suit``.  True if it can.

        This is the path that used to relocate the bot onto the Cog's battle
        cell.  It now walks there, so the only thing a player sees is a Toon
        running up the block -- which is the whole point.
        """
        battlePos = self.manager.streetBattlePos(suit)
        if battlePos is None:
            return False
        branch = self.huntBranch or ZoneUtil.getBranchZone(suit.zoneId)
        route = self.__routeTo(branch, battlePos, suit.zoneId)
        if route is None:
            # A missing route is not permission to cut straight across a block,
            # even when both objects currently share a visibility zone.
            return False
        if route is not None and maxRouteLength is not None:
            pos = self.toon.getPos()
            distance = 0.0
            prev = (pos[0], pos[1])
            for _zone, legPos in route:
                distance += math.hypot(legPos[0] - prev[0], legPos[1] - prev[1])
                prev = (legPos[0], legPos[1])
            if distance > maxRouteLength:
                return False
        self.huntBranch = branch
        self.huntSuit = suit
        self.__setHuntRoute(route, battlePos)
        self.helpAttempted = False
        self.helpRolled = False
        self.patrolUntil = 0.0
        self.patrolArrived = False
        self.patrolEmoteSent = False
        self.state = 'hunt'
        return True

    def __beginPatrol(self, now, rest=False):
        """Walk to a street-side waiting spot, then genuinely linger there.

        Earlier patrols immediately reacquired a Cog as soon as the walk ended,
        making a busy AI look relentlessly scripted.  The arrival is now a real
        pause where the Toon can look around or use a stock emote before choosing
        the next activity.
        """
        anchor = self.manager.streetPatrolAnchor(self.huntBranch,
                                                 self.toon.zoneId)
        if anchor is None:
            return False
        angle = random.uniform(0, 2 * math.pi)
        dist = random.uniform(7.0, 19.0)
        self.huntSuit = None
        self.huntRoute = None
        self.huntLeg = 0
        self.huntTarget = (anchor[0] + math.cos(angle) * dist,
                           anchor[1] + math.sin(angle) * dist,
                           anchor[2])
        if rest:
            low, high = PATROL_REST_SECONDS
        else:
            low, high = (6.0, 14.0)
        duration = random.uniform(low, high)
        duration *= max(0.75, min(1.25, self.personality['patience']))
        self.patrolUntil = now + duration
        self.huntUntil = max(self.huntUntil, self.patrolUntil + 4.0)
        self.patrolArrived = False
        self.patrolEmoteAt = now + random.uniform(2.5, max(3.0, duration * 0.7))
        self.patrolEmoteSent = False
        self.state = 'hunt'
        return True

    def __thinkBattle(self, now):
        battleId = self.toon.getBattleId()
        if battleId != 0:
            self.sawBattle = True
            self.lastBattleId = battleId
            # Fighting again (or still): drop any pending end-of-battle timers so
            # a transient zero followed by a real battle id does not leak into
            # the next fight.
            self.battleEndPendingSince = 0.0
            self.battleCelebrateUntil = 0.0
            return
        if not self.sawBattle:
            if now < self.battleGraceUntil:
                return
            self.log.info('HUNT', '%s(%s) street battle never started; leaving'
                          % (self.toon.getName(), self.toon.doId))
            self.__leaveStreet()
            return
        # The battle id just read zero after we were fighting.  Do not walk off
        # yet: an adjust when another Toon joins can clear it for a frame, and
        # being pulled out of a fight the bot is still in is exactly the
        # "teleported out mid-battle" bug.  Hold while the battle object still
        # exists and we are alive; only when it is genuinely gone do we move on.
        battle = self.manager.air.doId2do.get(self.lastBattleId)
        battleLive = battle is not None
        if battleLive:
            try:
                battleLive = not battle.isDeleted()
            except Exception:
                battleLive = False
        alive = True
        try:
            alive = self.toon.getHp() > 0
        except Exception:
            pass
        if battleLive and alive:
            if not self.battleEndPendingSince:
                self.battleEndPendingSince = now
            if now - self.battleEndPendingSince < BATTLE_END_GRACE_SECONDS:
                return
        self.battleEndPendingSince = 0.0
        # Won it and lived: linger a few seconds so the bot is visibly standing
        # with the party through the victory dance and reward tally the server
        # left running, rather than blinking away the instant it is freed.  The
        # authoritative 'victory' animState is kept for the linger (we do not
        # resume Happy yet), so the bot dances it out.
        if alive:
            if not self.battleCelebrateUntil:
                self.battleCelebrateUntil = now + BATTLE_CELEBRATE_SECONDS
                return
            if now < self.battleCelebrateUntil:
                return
            self.battleCelebrateUntil = 0.0
        self.__afterBattle()

    def __maybeBattleReaction(self):
        now = globalClock.getFrameTime()
        if now < self.battleReactionUntil or not self.lastBattleId:
            return False
        if random.random() > self.personality['battleReactionChance']:
            self.lastBattleId = 0
            return False
        if not self.manager.claimBattleReaction(
                self.lastBattleId, self.toon.doId):
            self.lastBattleId = 0
            return False
        try:
            hpRatio = float(self.toon.getHp()) / max(
                1.0, float(self.toon.getMaxHp()))
        except Exception:
            hpRatio = 1.0
        if self.companionPlayerId:
            kind = 'companion'
        elif self.groupFinderLeaderId or self.groupFinderDetached:
            kind = 'group'
        elif self.assistingBattle or self.helpRequester is not None:
            kind = 'helper'
        else:
            kind = 'normal'
        phrase = BotChat.battleReactionSpeedChat(
            kind=kind, lowLaff=hpRatio < 0.35)
        self.saySpeedChat(phrase)
        self.battleReactionUntil = now + BATTLE_REACTION_COOLDOWN
        self.lastBattleId = 0
        return True

    def __afterBattle(self):
        now = globalClock.getFrameTime()
        if self.toon.getHp() <= 0:
            # Going sad is the heaviest thing that happens to a Toon; it should
            # visibly put one off picking fights for a while.
            BotDecisions.applyOutcome(self.mood, 'defeat', now)
            if self.companionPlayerId:
                self.endCompanion(reason='defeated', say=True)
            self.log.info('HUNT', '%s(%s) was defeated and plays the full sad '
                          'movie before returning home' %
                          (self.toon.getName(), self.toon.doId))
            self.__clearHelpConversation()
            if self.walker is not None:
                self.walker.destroy()
                self.walker = None
            # AI avatars have no local Toon FSM to request this movie. Sending the
            # same distributed state a real client uses plays ENC_Lose.ogg and the
            # complete shrink/fall animation for every observing client.
            self.toon.b_setAnimState('Died', 1.0)
            self.state = 'sadReturn'
            self.sadReturnUntil = globalClock.getFrameTime() + DEFEAT_MOVIE_SECONDS
            self.lastBattleId = 0
            return
        # Survived it.  Winning while still healthy builds more confidence than
        # scraping through on a sliver of laff, which is what makes a run of
        # narrow escapes read as a bad patch rather than a string of wins.
        try:
            healthy = self.toon.getHp() >= self.toon.getMaxHp() * 0.5
        except Exception:
            healthy = True
        BotDecisions.applyOutcome(self.mood, 'bigWin' if healthy else 'win', now)
        self.__maybeBattleReaction()
        self.streetBattlesThisTour += 1
        if self.companionBattle and self.companionPlayerId:
            self.companionBattle = False
            self.assistingBattle = False
            self.sawBattle = False
            self.__resumeLocomotion()
            self.state = 'companion'
            self.companionStage = ('paused' if self.companionPaused
                                   else 'following')
            self.companionStageUntil = globalClock.getFrameTime() + 0.75
            self.companionUntil = self.__companionDeadline(
                globalClock.getFrameTime())
            return
        if self.activityBattle:
            self.activityBattle = False
            self.assistingBattle = False
            self.sawBattle = False
            self.state = 'activityWait'
            self.groupFinderActivityUntil = globalClock.getFrameTime() + (
                FACTORY_ACTIVITY_WAIT_SECONDS
                if self.factoryRunId
                else GROUP_FINDER_ACTIVITY_WAIT_SECONDS)
            return
        if self.groupFinderBattle:
            self.groupFinderBattle = False
            self.assistingBattle = False
            self.sawBattle = False
            self.state = 'groupFinder'
            self.groupFinderStage = 'waiting'
            self.groupFinderUntil = globalClock.getFrameTime() + 1.0
            return
        if self.assistingBattle:
            self.log.info('HELP', '%s(%s) finished helping and heads home' %
                          (self.toon.getName(), self.toon.doId))
            self.assistingBattle = False
            self.__returnToPlayground(restoreLaff=False)
            return
        # assignRewards leaves the authoritative animation in victory. A bot that
        # chains straight into another Cog never visits the playground reset path.
        self.__resumeLocomotion()
        self.__refreshTaskPoi()
        try:
            spec = BotQuests.cogHuntSpec(self.toon)
        except Exception:
            spec = None
        try:
            buildingSpec = BotQuests.buildingTaskSpec(self.toon)
        except Exception:
            buildingSpec = None
        now = globalClock.getFrameTime()
        try:
            taskComplete = BotQuests.taskReadyToTurnIn(self.toon)
        except Exception:
            taskComplete = ((spec and spec.get('complete')) or
                            (buildingSpec and buildingSpec.get('complete')))
        if taskComplete and self.taskPoiName:
            self.streetTourUntil = 0.0
            self.nextTripAt = now + random.uniform(1.0, 3.0)
            self.__leaveStreet()
            return

        if buildingSpec and not buildingSpec.get('complete'):
            self.huntBuildingSpec = buildingSpec
            if self.__tryEnterBuilding(force=True, spec=buildingSpec):
                return
        elif self.__tryEnterBuilding():
            return

        if (self.isOnStreetDuty()
                and self.streetBattlesThisTour >= self.streetBattleBreakAt):
            self.streetBattleBreakAt += random.choice((2, 3, 3, 4))
            if self.__beginPatrol(now, rest=True):
                self.log.info('HUNT', '%s(%s) takes a short street break after '
                              '%s battle(s)' %
                              (self.toon.getName(), self.toon.doId,
                               self.streetBattlesThisTour))
                return

        if (spec and not spec.get('complete')
                and getattr(self.manager, 'wantBattles', False)
                and random.random() <
                getattr(self.manager, 'battleChainChance', 0.95)):
            suit = self.manager.findHuntableSuit(self.huntBranch, spec)
            if suit is not None:
                self.huntSpec = spec
                if self.__runToSuit(suit, maxRouteLength=MAX_CHASE_DISTANCE):
                    self.log.info('HUNT', '%s(%s) heads up the street after '
                                  'another task-matching Cog' %
                                  (self.toon.getName(), self.toon.doId))
                    return
        if self.isOnStreetDuty():
            self.huntSpec = spec if (spec and not spec.get('complete')) else None
            if self.__tryStayOnStreet(now):
                return
        self.__leaveStreet()

    def __leaveStreet(self):
        self.__returnToPlayground(restoreLaff=False)

    def __returnToPlayground(self, restoreLaff):
        """Leave the street through its tunnel, never by an invisible pop.

        A defeated Toon uses the ordinary playground teleport animation, just
        like a player returning after losing.  A healthy Toon walks the suit
        graph to the street endpoint first; only once it reaches the tunnel is
        its interest moved back to the playground entrance.
        """
        branch = self.huntBranch
        if self.factoryGroupId:
            try:
                self.manager.cancelBotFactoryGroup(self)
            except Exception:
                pass
        self.factoryStage = None
        self.factoryUntil = 0.0
        self.factoryDeadline = 0.0
        self.factoryElevator = None
        self.factoryGroupId = 0
        self.factoryRunId = 0
        self.factoryRoute = ''
        self.factoryNewbieLaff = 0
        self.factoryActivity = ''
        self.factoryFacilityId = 0
        self.__clearHelpConversation()
        self.helpRequester = None
        self.helpAttempted = False
        self.helpRolled = False
        self.assistingBattle = False
        self.groupFinderLeaderId = 0
        self.groupFinderStage = None
        self.groupFinderBattle = False
        self.groupFinderMissingSince = 0.0
        self.groupFinderActivity = ''
        self.groupFinderObjective = ''
        self.groupFinderGatherZone = 0
        self.groupFinderGatherPos = None
        self.groupFinderGatherHeading = 0.0
        self.groupFinderDetached = False
        self.groupFinderActivityUntil = 0.0
        self.activityBattle = False
        self.huntSuit = None
        self.huntSpec = None
        self.huntBuildingSpec = None
        self.buildingCoverage = None
        self.huntRoute = None
        self.huntLeg = 0
        self.huntTarget = None
        self.pendingNpcVisitPoi = None
        self.streetTaskWaitUntil = 0.0
        self.streetTaskRetryAt = 0.0
        self.streetTaskWaitingForRestore = False
        self.streetTourUntil = 0.0
        self.streetBattlesThisTour = 0
        self.streetBattleBreakAt = self.personality['battleBreakEvery']
        self.patrolUntil = 0.0
        self.patrolArrived = False
        self.patrolEmoteSent = False

        self.returnBranch = branch
        self.returnRoute = None
        self.returnLeg = 0
        self.returnRestoreLaff = restoreLaff
        self.returnStage = None
        self.returnUntil = 0.0
        if restoreLaff:
            self.toon.b_setAnimState('Sad', 1.0)
        else:
            self.__resumeLocomotion()
        if self.walker is not None:
            self.walker.destroy()
            self.walker = None

        _name, tunnelPoi = self.__tunnelDataForBranch(branch)
        preferredZone = tunnelPoi.get('targetZone')
        onStreet = False
        try:
            onStreet = ZoneUtil.getWhereName(self.toon.zoneId, 1) == 'street'
        except Exception:
            pass

        if branch is not None and onStreet and not restoreLaff:
            exitInfo = self.manager.streetExitRoute(
                branch, tuple(self.toon.getPos()), preferredZone=preferredZone)
            if exitInfo is not None:
                self.returnRoute = self.__offsetStreetRoute(
                    exitInfo[0], fromPos=tuple(self.toon.getPos()))
                self.returnStage = 'walk'
                self.state = 'streetReturn'
                self.log.info('HUNT', "%s(%s) is running back to street %s's "
                              'tunnel (%s legs)' %
                              (self.toon.getName(), self.toon.doId, branch,
                               len(self.returnRoute)))
                return

        # Missing street DNA, a destroyed interior, or defeat still has a
        # player-legal escape hatch: the same visible playground teleport a
        # player can use, never a silent setLocation/despawn.
        BotTeleport.beginTeleportOut(self.toon)
        self.returnStage = 'teleportOut'
        self.returnUntil = (globalClock.getFrameTime() +
                            BotTeleport.TELEPORT_OUT_SECONDS)
        self.state = 'streetReturn'
        self.log.info('HUNT', '%s(%s) is using a normal playground teleport '
                      'to return home' %
                      (self.toon.getName(), self.toon.doId))

    def __thinkStreetReturn(self, now):
        if self.returnStage == 'teleportOut':
            if now >= self.returnUntil:
                self.__finishStreetReturn()
            return
        if self.returnStage == 'teleportIn':
            if now >= self.returnUntil:
                self.__settleStreetReturn()
            return
        if self.returnStage != 'walk':
            self.__finishStreetReturn()
            return
        route = self.returnRoute or []
        if self.returnLeg >= len(route):
            self.__finishStreetReturn()
            return
        zone, target = route[self.returnLeg]
        if zone is not None and self.toon.zoneId != zone:
            # Location only, so the Toon stays inside the street collision
            # scene it is running through.
            self.toon.b_setLocation(self.toon.parentId, zone)
            try:
                self.toon.sendCurrentPosition()
            except Exception:
                pass
        if not self.__rebuildWalkerForZone():
            # Cannot walk this leg honestly; take the normal playground
            # teleport home instead of running through the scenery.
            self.__finishStreetReturn()
            return
        # The homeward route runs the same suit-graph waypoints the hunt does,
        # so a Cog on one used to stall the walk home the same way.  Pass
        # through: a reached or blocked leg both advance, so the bot flows home
        # instead of grinding on a waypoint a Cog is standing on.
        walk = self.__streetStep(max(globalClock.getDt(), 0.0), target,
                                 navKey='returnLeg',
                                 arriveDistance=HUNT_LEG_PASS_DISTANCE,
                                 passThrough=True)
        if walk in (WALK_ARRIVED, WALK_FAILED):
            self.returnLeg += 1
            if self.returnLeg >= len(route):
                self.__finishStreetReturn()

    def __playgroundTunnelArrival(self, branch):
        """Where a Toon stepping out of ``branch``'s tunnel stands, and facing.

        Emerging just inside the playground and facing the nearest legal graph
        node prevents everyone arriving at once from stacking on the exact
        tunnel trigger, while preserving the familiar walk-out direction.
        """
        _name, tunnelPoi = self.__tunnelDataForBranch(branch)
        tunnelPos = tuple(tunnelPoi.get('pos', ()))
        if len(tunnelPos) != 3:
            tunnelPos = tuple(self.nodes[0]) if self.nodes else tuple(self.toon.getPos())

        arrival = tunnelPos
        heading = random.uniform(-180.0, 180.0)
        if self.nodes:
            nearest = min(self.nodes, key=lambda node: math.hypot(
                node[0] - tunnelPos[0], node[1] - tunnelPos[1]))
            dx = nearest[0] - tunnelPos[0]
            dy = nearest[1] - tunnelPos[1]
            distance = math.hypot(dx, dy)
            if distance > 0.01:
                depth = min(6.0, distance * 0.5)
                # Five narrow lanes across the tunnel apron stop simultaneous
                # arrivals from occupying one exact transform.  The offset is
                # deterministic per avatar, so a bot does not jitter between
                # lanes on repeated crossings.
                lateral = ((self.toon.doId % 5) - 2) * 0.85
                arrival = (tunnelPos[0] + dx / distance * depth
                           - dy / distance * lateral,
                           tunnelPos[1] + dy / distance * depth
                           + dx / distance * lateral,
                           nearest[2])
                heading = math.degrees(math.atan2(-dx, dy))
        return arrival, heading

    def __finishStreetReturn(self):
        zone = self.homeZone or self.toon.zoneId
        branch = self.returnBranch
        zoneConfig = self.manager.zoneConfigFor(zone)
        if zoneConfig:
            self.__adoptZoneConfig(zone)

        arrival, heading = self.__playgroundTunnelArrival(branch)
        wasTeleport = self.returnStage == 'teleportOut'
        self.toon.setPosHpr(arrival[0], arrival[1], arrival[2],
                            heading, 0.0, 0.0)
        self.toon.b_setLocation(self.toon.parentId, zone)
        self.toon.b_setParent(OTPGlobals.SPRender)
        try:
            self.toon.b_clearSmoothing()
            self.toon.sendCurrentPosition()
        except Exception:
            pass
        if wasTeleport:
            BotTeleport.finishTeleportIn(self.toon)
        else:
            self.__resumeLocomotion()

        if wasTeleport:
            # Let observers see the complete hole/jump arrival before Happy
            # locomotion resumes.  Immediately entering idle used to erase the
            # TeleportIn state in the same server tick.
            self.returnStage = 'teleportIn'
            self.returnUntil = (globalClock.getFrameTime() +
                                BotTeleport.TELEPORT_IN_SECONDS)
            return

        self.__settleStreetReturn()

    def __settleStreetReturn(self):
        zone = self.homeZone or self.toon.zoneId
        zoneConfig = self.manager.zoneConfigFor(zone)
        wasSadReturn = self.returnRestoreLaff
        if wasSadReturn:
            self.toon.b_setAnimState('Sad', 1.0)
        else:
            self.__resumeLocomotion()

        self.huntBranch = None
        self.returnBranch = None
        self.returnRoute = None
        self.returnLeg = 0
        self.returnStage = None
        self.returnUntil = 0.0
        self.returnRestoreLaff = False
        self.__reanchorToNearestNode()
        if self.__tryCreateWalker(zoneConfig, recoverSpawn=True):
            if wasSadReturn:
                self.beginHeal(alreadyAtPlayground=True)
            else:
                self.__enterIdle(visiting=True)
        else:
            self.state = 'waitingForWorld'
            self.worldRetryAt = globalClock.getFrameTime() + WORLD_RETRY_PERIOD
        self.log.info('HUNT', '%s(%s) is back in the playground through the '
                      'street entrance (zone %s)' %
                      (self.toon.getName(), self.toon.doId, zone))

    def __think(self, task):
        try:
            self.__thinkOnce()
        except Exception as e:
            self.log.warning('BRAIN', '%s(%s) brain error: %s' %
                             (self.toon.getName(), self.toon.doId, e))
            if self.state == 'visit':
                # Never strand a bot inside a building without a walker.
                try:
                    self.__abortVisit()
                except Exception:
                    self.__endVisit()
            elif self.state == 'fishing':
                try:
                    self.__abortFishing()
                except Exception:
                    self.__releaseFishingActivity()
                    self.__resumeLocomotion()
                    self.state = 'waitingForWorld'
                    self.worldRetryAt = (globalClock.getFrameTime() +
                                         WORLD_RETRY_PERIOD)
            elif self.state in ('hunt', 'streetTaskWait', 'askHelp'):
                try:
                    self.__clearHelpConversation()
                    self.__leaveStreet()
                except Exception:
                    self.__enterIdle()
            elif self.state == 'companion':
                try:
                    self.endCompanion(reason='brainError', say=False)
                except Exception:
                    self.__returnToPlayground(restoreLaff=False)
            elif self.state == 'activityWait':
                self.groupFinderDetached = False
                self.groupFinderActivity = ''
                self.groupFinderObjective = ''
                self.__returnToPlayground(restoreLaff=False)
            elif self.state == 'factory':
                try:
                    self.__abortFactory('brain error')
                except Exception:
                    self.__returnToPlayground(restoreLaff=False)
            elif self.state == 'building':
                # Building cleanup also preserves or releases an attached
                # companion session correctly, depending on who is still
                # available after the failure.
                try:
                    self.__leaveBuilding()
                except Exception:
                    if self.companionPlayerId:
                        self.endCompanion(reason='buildingError', say=False)
                    self.__returnToPlayground(restoreLaff=False)
            elif self.state == 'heal':
                try:
                    self.__endHeal()
                except Exception:
                    self.manager.releaseHealTreasure(self.toon.doId)
                    self.afterHeal = None
                    self.healFinishedContinuation = None
                    if self.companionPlayerId:
                        self.endCompanion(reason='healError', say=False)
                    self.__enterIdle()
            elif self.state == 'streetReturn':
                # A malformed street edge must not strand the Toon off-world;
                # finish with the visible, player-legal teleport fallback.
                try:
                    BotTeleport.beginTeleportOut(self.toon)
                    self.returnStage = 'teleportOut'
                    self.returnUntil = (globalClock.getFrameTime() +
                                        BotTeleport.TELEPORT_OUT_SECONDS)
                except Exception:
                    self.__finishStreetReturn()
            elif self.state == 'progressTeleport':
                self.progressTeleportStage = None
                self.state = 'waitingForWorld'
                self.worldRetryAt = (globalClock.getFrameTime() +
                                     WORLD_RETRY_PERIOD)
            elif self.state == 'battle':
                # Let the battle finish; __thinkBattle will bring the bot home.
                pass
            else:
                self.__enterIdle()
        return Task.cont

    def __thinkOnce(self):
        now = globalClock.getFrameTime()
        if self.state == 'progressTeleport':
            self.__thinkProgressTeleport(now)
            return
        if (self.pendingProgressHomeZone
                and self.state in ('idle', 'waitingForWorld')):
            if self.__beginProgressTeleport(now):
                return
        if self.state == 'waitingForWorld':
            if now >= self.worldRetryAt:
                self.worldRetryAt = now + WORLD_RETRY_PERIOD
                if self.__tryCreateWalker(recoverSpawn=True):
                    self.__enterIdle(firstTime=True)
                    self.log.info('BRAIN', '%s(%s): collision movement is now '
                                  'available; wandering started' %
                                  (self.toon.getName(), self.toon.doId))
            return
        if self.state == 'tunnelOut':
            self.__thinkTunnelOut(now)
            return
        if now < self.movieHoldUntil:
            # A tunnel movie is running on the watching clients and owns this
            # Toon's transform.  Anything the brain did now would be discarded
            # and then snapped back the moment smoothing resumed.
            return
        if self.state == 'idle':
            dt = max(globalClock.getDt(), 0.0)
            if self.idleSitStage == 'waiting' and now >= self.idleSitAt:
                if self.walker is not None:
                    self.walker.setInputs()
                self.toon.b_setAnimState('SitStart', 1.0)
                self.idleSitStage = 'sitStart'
                self.idleSitStageUntil = now + IDLE_SIT_START_SECONDS
            elif (self.idleSitStage == 'sitStart'
                  and now >= self.idleSitStageUntil):
                self.toon.b_setAnimState('Sit', 1.0)
                self.idleSitStage = 'sitting'

            if self.walker is not None and self.idleSitStage not in (
                    'sitStart', 'sitting'):
                if self.idleTurnAt <= now < self.idleTurnUntil:
                    self.walker.setInputs(
                        turnLeft=self.idleTurnLeft,
                        turnRight=not self.idleTurnLeft,
                        turnScale=self.turnSpeedScale * 0.65)
                    self.walker.step(dt)
                else:
                    self.walker.setInputs()
                    self.walker.step(dt)
            if (self.idleSitStage is None and not self.idleEmoteSent
                    and now >= self.idleEmoteAt
                    and self.idleEmoteIndex is not None):
                self.idleEmoteSent = True
                self.__sendEmote(self.idleEmoteIndex)
            if now >= self.idleUntil:
                if self.idleSitStage is not None:
                    self.idleSitStage = None
                    self.__resumeLocomotion()
                # Back at the keyboard: free the AFK slot before picking the
                # next errand, so the next bot to want a break can have one.
                self.__endAfk()
                escape = None
                if now >= self.crowdEscapeCooldown:
                    escape = self.manager.chooseCrowdEscapePosition(self.toon)
                if escape is not None:
                    self.crowdEscapeCooldown = now + 2.5
                    self.__startLegTo(escape, purposeful=False)
                    self.legArriveDistance = 0.9
                else:
                    self.__pickNextLeg()
            return
        if self.state == 'visit':
            self.__thinkVisit(now)
            return
        if self.state == 'fishing':
            self.__thinkFishing(now)
            return
        if self.state == 'trolley':
            self.__thinkTrolley(now)
            return
        if self.state == 'hunt':
            self.__thinkHunt(now)
            return
        if self.state == 'streetTaskWait':
            self.__thinkStreetTaskWait(now)
            return
        if self.state == 'streetReturn':
            self.__thinkStreetReturn(now)
            return
        if self.state == 'sadReturn':
            if now >= self.sadReturnUntil:
                self.__returnToPlayground(restoreLaff=True)
            return
        if self.state == 'socialGroup':
            self.__thinkSocialGroup(now)
            return
        if self.state == 'askHelp':
            self.__thinkAskHelp(now)
            return
        if self.state == 'helpTravel':
            self.__thinkHelpTravel(now)
            return
        if self.state == 'companion':
            self.__thinkCompanion(now)
            return
        if self.state == 'groupFinder':
            self.__thinkGroupFinder(now)
            return
        if self.state == 'activityWait':
            self.__thinkActivityWait(now)
            return
        if self.state == 'factory':
            self.__thinkFactory(now)
            return
        if self.state == 'heal':
            self.__thinkHeal(now)
            return
        if self.state == 'building':
            self.__thinkBuilding(now)
            return
        if self.state == 'helpRun':
            self.__thinkHelpRun(now)
            return
        if self.state == 'helpReserved':
            # A reserved helper stands still waiting to be sent.  BattleId is
            # authoritative, so a Cog that started a fight with it in the
            # meantime wins: follow that battle rather than the reservation.
            if self.toon.getBattleId() != 0:
                self.helpRequester = None
                self.assistingBattle = True
                self.state = 'battle'
                self.sawBattle = False
                self.battleGraceUntil = now + 8.0
            return
        if self.state == 'battle':
            self.__thinkBattle(now)
            return
        if self.state != 'move':
            return

        dt = max(globalClock.getDt(), 0.0)
        self.__restoreJumpAnimIfLanded()
        pos = self.toon.getPos()
        dx = self.targetPos[0] - pos[0]
        dy = self.targetPos[1] - pos[1]
        dist = math.sqrt(dx * dx + dy * dy)

        if dist <= self.legArriveDistance:
            self.__finishLeg(arrived=True)
            return
        if now >= self.legDeadline:
            # A real toon releases the movement keys; it does not teleport to
            # the destination when an obstacle makes a route take too long.
            #
            # This is by far the most common way a leg ends badly, and it used
            # to be the only silent one: the live log showed ~9,500 obstructed
            # legs against 67 that reached the recovery-exhausted branch below,
            # so the failure everyone could see on screen was the one failure
            # that left no trace at all.  Log it.
            self.log.info('NAV', '%s(%s) ran out of time on a route leg '
                          '(%.1f of %.1f units still to go)' %
                          (self.toon.getName(), self.toon.doId, dist,
                           self.legLength))
            self.__finishLeg(arrived=False)
            return

        if self.recoveryStage is not None:
            if self.__driveRecovery(now, dt):
                return

        previousBest = self.legBestDistance
        if dist + NAV_PROGRESS_EPSILON < previousBest:
            self.legBestDistance = dist
            self.legLastProgressAt = now
            if self.legRecoveryCount and dist < previousBest - 4.0:
                self.legRecoveryCount = 0
        elif now - self.legLastProgressAt >= NAV_NO_PROGRESS_SECONDS:
            if self.legRecoveryCount >= NAV_MAX_RECOVERIES:
                self.log.info('NAV', '%s(%s) failed a route leg after %s '
                              'recoveries (%.1f units remain)' %
                              (self.toon.getName(), self.toon.doId,
                               self.legRecoveryCount, dist))
                self.__finishLeg(arrived=False)
                return
            self.__beginRecovery(now, owner='leg')
            self.__driveRecovery(now, dt)
            return

        # Ordinary roaming is the movement players see most, so it carries the
        # same texture as a street run: an occasional stop to get one's
        # bearings.  This leg driver keeps three separate stuck detectors, and
        # every one of them has to be told, or a deliberate pause is read as a
        # Toon jammed against geometry.
        if self.__wantsRoutePause(now, dist):
            self.legLastProgressAt = now
            self.legDeadline += dt
            self.progressPos = (pos[0], pos[1])
            self.progressCheckAt = now + STUCK_CHECK_PERIOD
            self.walker.setInputs()
            self.walker.step(dt)
            return

        # Convert target steering into the same four held inputs used by a
        # player.  Forward+left/right creates a natural arc; a large heading
        # error uses left/right alone to turn in place.
        desiredH = math.degrees(math.atan2(-dx, dy))
        currentH = self.toon.getH()
        desiredH = fitDestAngle2Src(currentH, desiredH)
        deltaH = desiredH - currentH
        # __steeringInputs settles the final inputs below, but the stuck check
        # has to know first whether the Toon is driving forward or pivoting on
        # the spot -- a pivot covers no ground and must not read as jammed.
        forward = abs(deltaH) <= self.turnInPlaceAngle

        if forward and now >= self.progressCheckAt:
            moved = math.hypot(pos[0] - self.progressPos[0],
                               pos[1] - self.progressPos[1])
            if moved < STUCK_DISTANCE:
                if self.legRecoveryCount >= NAV_MAX_RECOVERIES:
                    self.__finishLeg(arrived=False)
                    return
                self.__beginRecovery(now, owner='leg')
                self.__driveRecovery(now, dt)
                return
            self.progressPos = (pos[0], pos[1])
            self.progressCheckAt = now + STUCK_CHECK_PERIOD
        elif not forward:
            self.progressPos = (pos[0], pos[1])
            self.progressCheckAt = now + STUCK_CHECK_PERIOD

        acceleration = min(
            1.0, max(0.2, (now - self.legStartedAt) / self.legAccelSeconds))
        arrivalBrake = (1.0 if not self.legBrakeForArrival or dist >= 4.0
                        else max(0.45, dist / 4.0))
        speedScale = self.legSpeedScale * acceleration * arrivalBrake
        speedScale = self.__movementSpeedScale(
            speedScale, dist, allowSprint=self.legSpeedScale >= 0.72)
        forward, turnLeft, turnRight, speedScale, turnScale = \
            self.__steeringInputs(dt, deltaH, dist, speedScale)
        self.walker.setInputs(forward=forward, turnLeft=turnLeft,
                              turnRight=turnRight, speedScale=speedScale,
                              turnScale=turnScale)
        self.__maybeJump(now, dist, abs(deltaH), None)
        self.walker.step(dt)
