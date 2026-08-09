# Window Settings
window-title Toontown
icon-filename phase_3/models/gui/toontown.ico
cursor-filename phase_3/models/gui/toonmono.cur

# Audio/Video
audio-library-name p3openal_audio
load-display pandagl
aux-display pandagl
aux-display pandadx9
aux-display tinydisplay
depth-bits 24
audio-sfx-active #t
audio-music-active #t
aspect-ratio 1.333333
# Frame rate: the in-game "Max Frame Rate" option (Shticker Book > Options)
# drives a software clock limiter (30/60/75/120/244/Uncapped, saved per player).
# VSync is left off so that limiter is authoritative and can exceed the monitor
# refresh; set want-vsync #t to cap to the refresh rate with no tearing instead.
want-vsync #f
# Interpolate between sparse Actor animation keyframes so classic 12-15 fps
# animation data renders smoothly at the game's actual frame rate.
interpolate-frames #t
smooth-actor-frame-blend 1
# Older cog rigs need Panda's plain linear matrix blend to avoid stepped motion.
smooth-cog-frame-blend 1
model-cache-dir
model-cache-models #f
model-cache-textures #f
model-cache-compressed-textures #f
# Models/Resources
model-path resources
default-model-extension .bam
vfs-case-sensitive 0

# Server Settings
server-version sv1.0.47.38
server-failover 80 443
tt-specific-login 1
connect-method net
# If true, individual TCP packets are not sent immediately, but rather they are collected together and accumulated to be sent periodically as one larger TCP packet.  This cuts down on overhead from the TCP/IP protocol, especially if many small packets need to be sent on the same connection, but it introduces additional latency (since packets must be held before they can be sent).
collect-tcp 1

# Developer Options
want-dev 0
schellgames-dev 0

# DC Files
dc-file etc/toon.dc
dc-file etc/otp.dc

# HTTP/Downloading
verify-ssl 0
downloader-timeout-retries 4
downloader-byte-rate 125000
downloader-frequency 0.1
http-connect-timeout 20
http-timeout 30
extra-ssl-handshake-time 20.0
# Compute the SSL random seed early on.
early-random-seed 1

# Notify Settings
notify-level-collide warning
notify-level-chan warning
notify-level-gobj warning
notify-level-loader warning
notify-timestamp #t
notify-integrate #f
default-directnotify-level info
console-output 1

# Panda3D/DirectX
# Configure this true if you have a buggy graphics driver that doesn't correctly implement the third parameter, NumVertices, of DrawIndexedPrimitive().  In particular, the NVIDIA Quadro driver version 6.14.10.7184 seems to treat this as a maximum vertex index, rather than a delta between the maximum and minimum vertex index.  Turn this on if you are seeing stray triangles, or you are not seeing all of your triangles.  Enabling this should work around this bug, at the cost of some additional rendering overhead on the GPU. 
dx-broken-max-index 1
# Set this true to show ime texts on the chat panel and hide the IME default windows. This is a mechanism to work around DX8/9 interface.
ime-aware 1
# Set this true to hide ime windows.
ime-hide 1
# Use DirectX management of video memory
dx-management 1
# If this is true, more accurate but more expensive fog computations are performed.
dx-use-rangebased-fog #t
# Set this true to have all CollisionTraversers in the world respect the previous frame's transform (position) for a given object when determining motion for collision tests.
respect-prev-transform 1
# Specifies the maximum amount of time that should be consumed by a single call to Decompressor::run().
decompressor-step-time 0.5
# Specifies the maximum amount of time that should be consumed by a single call to Extractor::step().
extractor-step-time 0.5
# Fix for Panda3D 1.0.0
temp-hpr-fix 1
# Set this true to allow the use of vertex buffers (or buffer objects, as OpenGL dubs them) for rendering vertex data.
vertex-buffers 0

# GUI Settings
direct-wtext 0
on-screen-debug-font ImpressBT.ttf

# Misc Settings
sleep-timeout 300
afk-timeout 1800
inactivity-timeout 180
# If require-window is true, it means that we should raise an exception if the window fails to open correctly.
require-window 0
# Limits the size of the buffer used.
patcher-buffer-size 512000
# required-login: auto, green, blue, playToken, DISLToken, gameServer.
required-login gameServer
console-login 0
accountdb-local-file astron/databases/accounts.json
# Access level granted to a play token that is NOT already in the account
# database. AstronLoginManagerUD.__lookupLegacyToken accepts any unknown token
# and auto-creates an account for it, so this is what a brand-new player gets.
# It defaults to SYSTEM_ADMIN in code, which would hand full Magic Word and
# admin powers to anyone who can reach the ClientAgent -- unacceptable once a
# client is distributed. Existing accounts are unaffected: tokens already in
# astron/databases/accounts.json (dev, player, landonthebest, ...) keep the
# accessLevel stored on their account object.
# Valid names: RESTRICTED, NO_ACCESS, MODERATOR, DEVELOPER, ADMIN, SYSTEM_ADMIN.
default-access-level NO_ACCESS

# Signup keys and machine locks (otp/login/AccessKeyGateUD.py). The download is
# open; these gate who can make an ACCOUNT and where they can use it.
#
# A key is an invitation, spent once on the game's Create Account screen. The
# account records which key made it, so revoking the key locks that account
# out -- which is how you remove one person without touching anyone else.
want-access-key-gate #t
# Set #f to let anyone sign up with no key at all.
allow-account-creation #t
access-key-single-use #t
access-key-revoke-locks-account #t
# Pin each account to the machine it was created on. Accounts that predate this
# have no machine recorded and are not pinned; set hwid-lock-legacy-accounts #t
# to have them adopt the next machine that logs in, which pins YOUR accounts to
# whichever computer you happen to use next -- prefer tools/manage_accounts.py.
want-hwid-lock #t
hwid-lock-legacy-accounts #f
# The passwordless LOGIN_TOKEN=<name> login that win32/start_game.bat uses, so
# a dev client goes straight in as an admin account with nothing to type.
#
# Safe to leave on only because of the two rules around it: it never creates an
# account (an unknown name is refused, where it used to be handed a fresh admin
# account), and it only accepts an account already pinned to a machine. So a
# player who edits PlayToontown.bat and guesses "dev" is refused -- their
# machine is not the pinned one. Pin the dev accounts with:
#     python tools/manage_accounts.py pin dev
allow-legacy-playtoken-login #t
# Where the key list and the claim log live. The key file is the same one
# manage_keys.bat maintains, and it is re-read whenever it changes, so issuing
# and revoking take effect without restarting the UberDOG.
access-key-file tools/client_dist/access_keys.json
access-key-claims-file data/key_claims.json
# Minimum lengths enforced on the server when an account is created.
account-min-name-length 3
account-min-password-length 3
# Do we merge or isolate LOD's?
merge-lod-bundles 0
early-event-sphere 1
# This controls the default value of SmoothMover::get_accept_clock_skew().
accept-clock-skew 1
text-minfilter linear_mipmap_linear
gc-save-all 0
# Seconds between sweeps of Panda's interned TransformState/RenderState caches
# on the AI/UberDOG (see AIBase.__stateCacheSweep).  A windowless renderFrame()
# reclaims RenderStates but never TransformStates, so without this a district
# leaks roughly 2,000 transforms per collision scene the bot service builds and
# drops -- growth that tracks uptime rather than population.  0 disables it.
state-cache-sweep-interval 10.0
# Per-district memory diagnostics -> logs/memory/<district>.log.  Off by
# default; it pauses to run a full gc on each sample.
want-memory-probe #f
# 300s rather than the probe's 120s default: each sample runs a full gc, and on
# a live district that is a visible hitch.  Leak hunting needs hours of trend,
# not a fine-grained trace, so the slower tick costs nothing.  Set
# memory-probe-collect #f to drop the gc entirely at the price of counting
# cycle garbage as growth.
memory-probe-interval 300.0
server-data-folder data

# Cog Buildings and Sellbot Field Offices persist. Street building state is
# saved to server-data-folder on every takeover/victory and restored when a
# district starts -- and when a lazy district wakes an empty hood back up,
# which is the same code path. Set this #t to begin every run (and every hood
# wake) with the whole street back in its Toon state instead.
reset-buildings-on-startup #f
# Client-side, and shipped in the player build. How long the login screen
# keeps polling for a district before giving up and offering "no districts
# available", and how often it looks. It polls from the moment it starts
# waiting, so a district that never announced itself over the wire is still
# found the moment its object arrives.
district-list-startup-timeout 30.0
district-list-retry-delay 0.5
# Also client-side. Population counts for the district picker are fetched
# separately, and are decoration -- a player who never receives them goes on to
# the toon picker after this long rather than waiting on the grey screen.
district-stats-timeout 10.0
district-lazy-zones #t
district-sleep-delay 60.0
# Put new sessions together in this order. Each district fills to the target
# before automatic login placement starts using the next district.
district-fill-order Blinky Bluffs,Nutty River,Nutty Summit
district-fill-target 100
# Welcome Valley remains available internally for the Toontorial, but is not
# exposed as a fourth player-selectable district.
show-welcome-valley-district #f

# Toon Bots socialize in playgrounds, pursue real ToonTasks, and remain
# recruitable as persistent helpers for real players.
# Read by the AI district server only. Full event log: logs/bots/bots.log
# Each travelling bot belongs to one playground for good and restarts that
# playground's storyline whenever it finishes it, so the split below is what
# players see at any hour rather than a starting condition that drains away.
# The shares live in config/bot_waypoints.json (each zone's "population"):
# currently 20% Toontown Central, 20% Donald's Dock, 10% Minnie's Melodyland,
# 50% Daisy Gardens. A zone weighted 0 keeps its residents but gets no
# travelling cast. Laff, gags, and toontask match the hood they live in.
want-bots #t
# How many bot toons exist in the database roster (per district).
bot-roster-size 105
# How many bots stay logged in at once (service drifts between min and max).
bot-population-min 72
bot-population-max 105
# Fallback playground zone when no waypoint zones are configured.
bot-zone 2000
# Seconds after AI startup before the first bot logs in.
bot-start-delay 15
# Seconds between random bot login/logout events.
bot-churn-interval 45
# Chance (0..1) that a bot accepts a friend request.
bot-friend-accept-chance 1.0
# Accepting a bot's friend request also recruits it as that player's follower.
want-bot-friend-recruitment #t
# HQ and fishing visits are visible, committed animations. Keep a new friend's
# recruitment request alive long enough for either activity to finish.
bot-friend-recruit-retry-seconds 180
# Allow task-driven trips into Toon HQ, gag shops, and streets. Forced street
# population remains disabled below; bots leave primarily for actual tasks.
bot-playground-only #f
# Let bots occupy real fishing spots, cast, catch rewards, and take full
# buckets to the playground fisherman.
want-bot-fishing #t
# Chance (0..1) that an ordinary playground errand becomes a fishing trip.
# Full buckets are always taken to the fisherman regardless of this chance.
bot-fishing-chance 0.12
# Let bots queue for the trolley and play the minigame at the other end. This
# is the other place a playground crowd can earn jellybeans, so the fishing
# dock is no longer the only draw.
want-bot-trolley #t
# Most bots allowed in one trolley car (1..4). Leave at least one seat so a
# player walking up to the platform never watches a full car leave.
bot-trolley-max 3
# Let bots hunt the street Cogs required by their real ToonTasks.
want-bot-battles #t
# Sellbot HQ arc. A Daisy Gardens bot that is this far through its task line
# (0..1 of the tier's required rewards) breaks off to build a Sellbot disguise
# in the Factory, grinds merits there once the suit is complete, and cashes
# them in on the VP -- the way a real player finishes that playground. Its
# task tier is held until the arc is done, so it cannot wander into the next
# playground's storyline mid-disguise.
want-bot-sellbot-arc #t
bot-sellbot-arc-task-threshold 0.70
# VP runs one Daisy Gardens bot makes before restarting the task line.
bot-sellbot-vp-runs 3
# Share of the travelling cast that LIVES at Sellbot HQ: no storyline at all,
# just Factory for parts, Factory for merits, VP, repeat. Carved out of the
# Daisy Gardens share below, not added on top of it.
bot-sbhq-grinder-share 0.15
# Do not post task-free bots to streets as background population. They remain
# in playgrounds unless questing or following a recruited player.
want-bot-street-duty #f
# Chance (0..1) a bot on an unfinished cog task heads out to a street to fight
# instead of running an ordinary errand.
bot-hunt-chance 0.95
# Population director: keep a small social crowd in each playground.
bot-playground-target-min 3
bot-playground-target-max 4
# Do not post idle bots out merely to decorate streets. A zero target leaves
# street travel to ToonTasks and recruited-player assistance.
bot-street-target-min 0
bot-street-target-max 0
# Useful-goal cadence.  Short pauses remain for natural movement, but bots no
# longer wander passively for several minutes before pursuing progress.
bot-idle-min-seconds 0.5
bot-idle-max-seconds 3
bot-activity-min-seconds 20
bot-activity-max-seconds 50
bot-task-poi-chance 0.95
bot-battle-chain-chance 0.95
# How long a posted bot works the streets before heading home (seconds).  It
# chains Cog fights and patrols for a Cog to walk by for the whole tour.
bot-street-tour-min-seconds 600
bot-street-tour-max-seconds 1500
# Seconds between playground/street population checks.
bot-deploy-interval 8
# Let a bot ask a nearby real player for help before a street battle.
want-bot-help-requests #t
# Chance (0..1) that an eligible street battle gets a help request.
bot-help-request-chance 0.45
# Maximum planar distance to the real player the bot addresses.
bot-help-player-radius 55
# Seconds an exact typed/SpeedChat Yes or No remains tied to the request.
bot-help-response-timeout 10
# Minimum seconds before the same real player may be asked again.
bot-help-player-cooldown 90
# After an explicit No, let the bot reserve and recruit another available bot.
want-bot-ai-help #t
# Let standard open SpeedChat help phrases call one ready AI Toon to the player.
# Supported examples include "Can you help me?", "Help!", "Let's work
# together!", and "I need help with the Cogs!".
want-bot-player-summons #t
bot-player-summon-cooldown 20
# Followers remain recruited until dismissed or their player leaves. Set a
# positive duration here to restore time-limited companion sessions.
want-bot-companions #t
bot-companion-session-seconds 0
# How many AI Toons one player may gather at once. Three plus the player fills
# a Cog-building elevator, so a solo player can run a building without waiting
# for other humans. Set to 1 for the old single-sidekick behavior.
bot-companion-max 3
# Bots can clear Cog buildings as a natural continuation after street wins.
want-bot-buildings #t
bot-building-chance 0.45
bot-building-max-bots 3
# Keep this many public groups open for every Cog department that currently
# owns a real, boardable building in each story playground. Residents walk to
# the live elevator and create ordinary Group Finder listings; no synthetic
# building, floor count, department, or zone is advertised. Set to 0 to turn
# this coverage director off.
bot-group-building-type-target 1
# Bots run Cog HQ facilities and bosses (Sellbot Factory, VP) as public
# Group Finder listings, the same way they run Cog buildings.
want-bot-factories #t
want-bot-bosses #t
# How long a bot-led listing keeps its last seat reserved for a real player.
# This is what decides how MANY public groups exist at once: a listing is only
# visible while its leader is still assembling, so longer windows mean more
# simultaneous groups (and more bots tied up waiting in them).
bot-group-building-player-wait 600
bot-group-cog-hq-player-wait 300
# AI teammates a bot-led listing takes on immediately, out of the three seats
# beside the leader. Lower this to spread the same population over more
# simultaneous listings and leave more open seats for real players.
bot-group-initial-helpers 2
# Who is allowed to answer a listing, and in what order. A real player always
# gets the reserved seat first (the waits above). After that, a listing takes
# Toons that are ALREADY in its area -- a storyline Toon standing in that
# neighborhood, or a Cog HQ crew Toon for its own HQ -- and only falls back to
# playground residents when nobody nearby is available. This is how many of one
# playground's residents may be away in groups at once, so filling a Cog HQ run
# can never empty the hood they exist to populate. 0 removes the cap.
bot-group-resident-away-max 2

# Cog HQ crews: a permanent cast that lives at each of the four Cog HQs and
# does nothing but run its facilities (and, where an AI Toon can run it, that
# department's boss). Without them a district only ever advertises Sellbot
# Factory groups, because an ordinary storyline Toon can never reach a Mint,
# D.A. Office, or Country Club: the merits that justify a run only start
# counting once that disguise is complete, and the disguise only completes by
# running that facility.
#
# Like playground residents these Toons are ALWAYS online and sit on top of
# bot-population-max rather than inside it.
#
# Sizing: one crew Toon leads a listing for bot-group-cog-hq-player-wait
# seconds and is then away inside the facility for the length of a run, so one
# HQ shows roughly  crew * wait / (wait + runSeconds)  listings at a time, and
# each listing also pulls up to three more Toons out of the recruit pool.
# Holding two listings open on all eleven facility objectives at once needs
# crews in the low hundreds. The defaults here are deliberately modest -- they
# make every department appear rather than only Sellbot. Raise them (and
# bot-population-max) to approach a fully staffed world.
want-bot-cog-hq-crews #t
bot-cog-hq-crew-sellbot 6
bot-cog-hq-crew-cashbot 6
bot-cog-hq-crew-lawbot 6
bot-cog-hq-crew-bossbot 6
# How many groups the director tries to keep on EACH facility objective (Coin
# Mint, Dollar Mint, Bullion Mint, Office A..D, and so on). It spreads the crew
# toward this number instead of letting every Toon at one HQ queue for the same
# shortest facility.
bot-cog-hq-listing-target 2
# Conversation and background social behavior remain enabled.
want-bot-chat #t
want-bot-small-talk #t
bot-small-talk-chance 0.10
want-bot-healing #t

# Playground residents: a permanent cast that belongs to one playground and
# never leaves it. They never migrate through the story, never keep a task
# reward, and repeat one real ToonTask forever -- laff, gags, jellybeans, and
# task/reward history snap back to a fixed per-Toon loadout every time they
# hand the task in. Their laff and gags match the playground they live in.
# These Toons are ALWAYS online, so they sit on top of bot-population-max
# rather than inside it: with the band below, expect roughly
# 105 + (residents) Toons at peak. Lower bot-population-max if that is more
# district load than you want.
want-bot-residents #t
# How many residents live in each of the six story playgrounds. The exact
# number per playground is picked once from this band and stays put.
bot-residents-min 10
bot-residents-max 16
# Each resident repeats one pinned task forever. Turn this off to let it take
# a fresh task from its own playground's HQ officer after every reset instead.
bot-resident-repeat-task #t
# Seconds after a turn-in before a resident is rewound, so the officer's
# completion movie finishes first.
bot-resident-reset-delay 9

# TEMPORARY
skip-friend-quest false
skip-phone-quest false
