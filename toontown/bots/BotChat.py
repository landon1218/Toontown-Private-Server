"""Conversation intent and stock-SpeedChat selection for Toon Bots.

Players can whisper typed chat or SpeedChat to a bot.  This module classifies
that input, then gives BotBrain an existing static SpeedChat phrase id to use
for the reply.  Nearby bot-to-bot exchanges use the same menu phrases, so live
AI dialogue never invents wording a player could not send.

Every reply a bot sends is a static SpeedChat id, chosen by
``responseSpeedChat()``, ``helpSpeedChat()``, ``smallTalkSpeedChat()``, or
``battleReactionSpeedChat()``.  There is deliberately no free-text path: open
chat and whispers to a non-true-friend cannot carry typed text for a real
player, so a bot must not be able to produce wording a player could not send.
(The unreachable free-text/persona line tables that predated the SpeedChat
migration were removed; a persona now only picks between stock phrases.)

This module deliberately has no Panda/AI imports, which keeps intent and phrase
selection testable without starting a district.
"""

import random
import re


class Intent:
    GREETING = 'greeting'
    HELP = 'help'
    COMPANION_FOLLOW = 'companionFollow'
    COMPANION_WAIT = 'companionWait'
    COMPANION_RESUME = 'companionResume'
    COMPANION_LEAVE = 'companionLeave'
    THANKS = 'thanks'
    FAREWELL = 'farewell'
    AFFIRM = 'affirm'
    DENY = 'deny'
    STATUS_LAFF = 'statusLaff'
    STATUS_GAGS = 'statusGags'
    STATUS_LOCATION = 'statusLocation'
    STATUS_ACTIVITY = 'statusActivity'
    STATUS_TASK = 'statusTask'
    WHO = 'who'
    FRIEND = 'friend'
    COMPLIMENT = 'compliment'
    JOKE = 'joke'
    # Light social reactions.  A bot that answers "lol", "yay", "sorry", "good
    # luck", or a mild jab with a fitting stock phrase reads as paying attention
    # far more than one that only knows hello/help/bye.
    LAUGH = 'laugh'
    CHEER = 'cheer'
    APOLOGY = 'apology'
    WELLWISH = 'wellwish'
    DISMAY = 'dismay'
    INSULT = 'insult'
    UNKNOWN = 'unknown'


# Ordered (intent, pattern) rules.  Patterns are matched against normalized
# text (lowercase, punctuation collapsed to single spaces) so authors do not
# have to think about apostrophes or trailing '!!!'.
#
# Narrow-before-broad is load bearing.  "can you help me with my task" must
# read as HELP, not STATUS_TASK, so HELP precedes the task rules; and the bare
# affirm/deny rules are anchored (^...$) so "no problem" stays THANKS-adjacent
# rather than becoming a refusal.
_RULES = (
    # --- persistent companion commands ----------------------------------
    (Intent.COMPANION_LEAVE,
     r'^(you can go( now)?|go home( now)?|stop following( me)?|leave me( alone)?|'
     r'dismiss(ed)?|that s all|thats all|we re done|were done|we re good|'
     r'were good|you can leave|head home|return home|go on without me)$'),
    (Intent.COMPANION_WAIT,
     r'^(wait here|stay here|hold here|hold position|don t move|dont move|'
     r'stay put|hold up here|wait right here|stay there|hold on a sec)$'),
    (Intent.COMPANION_RESUME,
     r'^(follow me again|come with me again|keep following( me)?|'
     r'resume following|come back|lets keep going|let s keep going|'
     r'keep up|start following again|on me)$'),
    (Intent.COMPANION_FOLLOW,
     r'^(follow me|come with me|stick with me|stay with me|let s go together|'
     r'lets go together|come along|tag along|join me|be my (buddy|partner|'
     r'companion|friend)|lets team up|let s team up|team up|party up|'
     r'roll with me|come adventure with me)$'),

    # --- battle help ------------------------------------------------------
    (Intent.HELP, r'\bs ?o ?s\b'),
    (Intent.HELP, r'\b(mayday|help me|help please|need help|need backup|'
                  r'need a hand|gimme a hand|give me a hand)\b'),
    (Intent.HELP, r'\bhelp\b'),
    (Intent.HELP, r'\b(come|get|come on) (here|over|quick|fast)\b'),
    (Intent.HELP, r'\b(assist|backup|back up|rescue|save|cover|defend)'
                  r' ?(me|us)?\b'),
    (Intent.HELP, r'\bneed (you|a toon|someone|somebody|another|help|backup)\b'),
    (Intent.HELP, r'\b(fight|battle|beat|take on|take down|clobber|bonk)\b'
                  r'.*\bcogs?\b'),
    (Intent.HELP, r'\bcogs?\b.*\b(fight|battle|help|hard|tough|strong)\b'),
    # Quantity complaints read as a call for backup in either word order
    # ("too many cogs" / "cogs are too tough").
    (Intent.HELP, r'\b(too many|so many|lots of|tons of|bunch of|swarm of|'
                  r'buncha)\b.*\bcogs?\b'),
    (Intent.HELP, r'\bcogs?\b.*\b(too many|too tough|too hard|too strong)\b'),
    (Intent.HELP, r'\b(fight|battle|team up|work together)\b.*\bwith me\b'),
    (Intent.HELP, r'\blets (fight|battle|go fight|take on)\b'),
    (Intent.HELP, r'\b(join|get in|hop in|jump in|come to)\b'
                  r'.*\b(battle|fight|me)\b'),
    (Intent.HELP, r'\b(teleport|tp|warp|port)\b.*\b(to )?(me|here|us)\b'),
    (Intent.HELP, r'\bcan you (come|fight|battle|help)\b'),
    (Intent.HELP, r'\b(im|i m|we re|were) (in trouble|getting creamed|'
                  r'losing|dying|about to go sad)\b'),
    (Intent.HELP, r'\b(you|u) coming\b'),

    # --- direct yes / no --------------------------------------------------
    (Intent.AFFIRM, r'^(yes|yeah|yea|ya|yep|yup|yup yup|mhm|mhmm|sure|'
                    r'sure thing|ok|okay|kk|k|affirmative|roger|aye|aye aye|'
                    r'please|pls|plz|definitely|absolutely|for sure|fasho|'
                    r'totally|of course|ofc|do it|go ahead|go for it|'
                    r'yes please|sounds good|sounds great|im in|i m in|'
                    r'count me in|lets do it|let s do it|lets go|let s go|'
                    r'ill help|i ll help|on my way)$'),
    (Intent.DENY, r'^(no|nope|nah|naw|negative|no thanks|no thank you|no ty|'
                  r'never mind|nevermind|nvm|cancel|cancel that|stop|'
                  r'forget it|im good|i m good|all good|not now|no way|'
                  r'maybe later|pass|ill pass|i ll pass)$'),

    # --- status questions -------------------------------------------------
    (Intent.STATUS_LAFF, r'\b(laff|health|hp|hurt|injured|damaged|'
                         r'low on laff|need heal|need a heal)\b'),
    (Intent.STATUS_LAFF, r'\bhow (are|r|s) (you|u|it going|ur laff)\b'),
    (Intent.STATUS_GAGS, r'\bgags?\b'),
    (Intent.STATUS_GAGS, r'\b(throw|squirt|trap|lure|sound|drop|'
                         r'toon ?up)\b.*\b(level|got|have|any)\b'),
    (Intent.STATUS_LOCATION, r'\bwhere (are|r|you|u|ya|we|are we|are you)\b'),
    (Intent.STATUS_LOCATION, r'\bwhere (to|you headed|u headed|you going|'
                             r'u going|are you going|are you off to)\b'),
    (Intent.STATUS_LOCATION, r'\bwhat (street|playground|zone|hood|part of town)\b'),
    (Intent.STATUS_LOCATION, r'\b(your|ur) location\b'),
    (Intent.STATUS_TASK, r'\b(task|toontask|toon task|quest|mission)\b'),
    (Intent.STATUS_ACTIVITY, r'\bwhat (are|r) (you|u|ya) (doing|up to|'
                             r'working on|on)\b'),
    (Intent.STATUS_ACTIVITY, r'\bwhat (you|u|cha|chu) (doing|up to|doin)\b'),
    (Intent.STATUS_ACTIVITY, r'\b(whatcha|watcha|whatchu|wyd)\b'),
    (Intent.STATUS_ACTIVITY, r'\b((are|r) )?(you|u) (busy|free|available|'
                             r'around)\b'),

    # --- social reactions -------------------------------------------------
    # Laughter and celebration come before greetings so "haha"/"woohoo" are not
    # swallowed by a broader rule; each has a distinct, fitting reply.
    (Intent.LAUGH, r'\b(lol+|lmao+|lmfao|rofl|roflmao|lmaoo+|ha(ha)+|hah|'
                   r'he(he)+|heh|teehee|hehe|bahaha|hahah)\b'),
    (Intent.CHEER, r'\b(yay+|woohoo+|woo hoo|wohoo+|hooray|hurray|yippee|'
                   r'yeehaw|yee haw|whee+|pog+|poggers|lets goo+|let s goo+|'
                   r'wooo+|yesss+|epic win|we did it|you did it|nailed it|'
                   r'gg|good game|ggs|wp|well played|victory)\b'),
    (Intent.WELLWISH, r'\b(good luck|gl|glhf|gl hf|have fun|have a good one|'
                      r'take care|safe travels|best of luck)\b'),
    (Intent.APOLOGY, r'\b(sorry|my bad|oops|oopsie|whoops|apologies|'
                     r'apologize|didn t mean|didnt mean)\b'),

    # --- social -----------------------------------------------------------
    (Intent.THANKS, r'\b(thanks|thank you|thank u|thanku|thnx|thx|ty|tysm|'
                    r'tyty|appreciate( it)?|much appreciated|cheers|'
                    r'lifesaver|youre the best|you re the best|'
                    r'youre a lifesaver|you re a lifesaver)\b'),
    (Intent.FAREWELL, r'\b(bye+|goodbye|byebye|bye bye|cya|cyah|see ya|'
                      r'see you|see u|later|laterz|gtg|g2g|got to go|'
                      r'got 2 go|good night|goodnight|night|nite|gnight|gn|'
                      r'ttyl|talk later|farewell|peace out|im out|i m out|'
                      r'toodles|adios|ciao)\b'),
    (Intent.GREETING, r'\b(hi|hii+|hello+|hey+|heya|heyo|heyy+|hi there|'
                      r'hey there|yo|yoo+|howdy|sup|whats up|what s up|'
                      r'wassup|wazzup|wsup|greetings|hiya|hai|helo|hallo|'
                      r'hola|ello|gday|g day|morning|good morning|'
                      r'afternoon|good afternoon|evening|good evening)\b'),
    (Intent.WHO, r'\b(who (are|r) (you|u)|who r u|are (you|u) (a )?(bot|real|'
                 r'human|ai|npc)|u a bot|you a bot|bot or not|are you real|'
                 r'u real|you human|whats your name|what s your name|'
                 r'whats ur name|what s ur name|(your|ur) name)\b'),
    (Intent.FRIEND, r'\b(friend|buddy|add me|add you|add u|be friends|'
                    r'friend me|wanna be friends|want to be friends)\b'),
    (Intent.COMPLIMENT, r'\b(nice|cool|awesome|great|sweet|epic|love|'
                        r'like) (toon|outfit|shirt|name|color|colour|'
                        r'you|your|ur|look|looks|style)\b'),
    (Intent.COMPLIMENT, r'\b(youre|you re|ur|u re) (cool|awesome|great|nice|'
                        r'the best|amazing|sweet|funny|kind|helpful)\b'),
    (Intent.COMPLIMENT, r'\b(good|nice|great) (job|work|one|shot|going)\b'),
    (Intent.COMPLIMENT, r'\b(well done|gj|wd)\b'),
    (Intent.COMPLIMENT, r'^(nice|cool|awesome|sweet|epic|neat|rad|dope|'
                        r'amazing|wonderful|fantastic|excellent|wow|'
                        r'incredible)!*$'),
    (Intent.INSULT, r'\b(you|u) (stink|suck|re dumb|re stupid|re lame|'
                    r're trash|re bad)\b'),
    (Intent.INSULT, r'\b(noob|n00b|loser|dumb bot|bad bot|stupid bot|'
                    r'trash|lame|get lost|shut up)\b'),
    (Intent.JOKE, r'\b(joke|knock knock|funny|make me laugh|tell me something '
                  r'funny|got any jokes|say something funny)\b'),
)

_COMPILED = tuple((intent, re.compile(pattern)) for intent, pattern in _RULES)


def normalize(text):
    """Lowercase ``text`` and reduce punctuation to word boundaries.

    Mirrors BotManagerAI's typed-answer normalization so an exact "Yes!!!"
    and a conversational "yes please" are both recognisable, while keeping
    words separated so ``\\b`` anchors behave.
    """
    try:
        text = str(text).casefold()
    except Exception:
        return ''
    return ' '.join(re.sub(r'[^\w]+', ' ', text, flags=re.UNICODE).split())


def classify(text):
    """Return the first ``Intent`` whose pattern matches ``text``."""
    normalized = normalize(text)
    if not normalized:
        return Intent.UNKNOWN
    for intent, pattern in _COMPILED:
        if pattern.search(normalized):
            return intent
    return Intent.UNKNOWN


# --------------------------------------------------------------------- #
# Acting out an emote a player names in chat ("wave", "shrug", ...).
#
# Restricted to the emotes every Toon starts with -- the same set the idle
# behaviour already plays for bots (Wave/Shrug/Think/Bored/Confused).  A locked
# emote index simply does nothing on the client, which a player reads as the
# bot ignoring the word, so the earned emotes (dance, laugh, applause, cry)
# deliberately are NOT here -- those words fall through to a *spoken* reaction
# (LAUGH/CHEER) instead, which always plays.
_EMOTE_RULES = (
    (0, r'\b(wave|waves|waving|wave (back|at me|to me)|hi wave)\b'),   # Wave
    (5, r'\b(shrug|shrugs|shrugging|i dunno|dunno|no idea|who knows)\b'),  # Shrug
    (7, r'\b(think|thinking|hmm+|let me think|deep in thought)\b'),    # Think
    (8, r'\b(look bored|act bored|so bored|yawn|yawns)\b'),            # Bored
    (11, r'\b(confused|confusing|so confused|act confused)\b'),        # Confused
)
_EMOTE_COMPILED = tuple((idx, re.compile(pat)) for idx, pat in _EMOTE_RULES)


def emoteRequest(text):
    """Return a safe emote index a player asked a bot to act out, or None.

    Only the always-available emotes are returned, so a bot never appears to
    ignore a request by trying to play an emote it has not unlocked.
    """
    normalized = normalize(text)
    if not normalized:
        return None
    for index, pattern in _EMOTE_COMPILED:
        if pattern.search(normalized):
            return index
    return None


# --------------------------------------------------------------------- #
# SpeedChat
#
# Ids come from OTPLocalizerEnglish (SpeedChatStaticTextCommon /
# SpeedChatStaticTextToontown).  Only phrases with an unambiguous conversational
# meaning are mapped; anything else falls through to UNKNOWN so a bot answers
# generically rather than guessing.

def _span(first, last, intent):
    return {msgId: intent for msgId in range(first, last + 1)}


SPEEDCHAT_INTENTS = {}
# Common Yes / No / OK, plus the Pirates-range duplicates the client can send.
SPEEDCHAT_INTENTS.update({1: Intent.AFFIRM, 3: Intent.AFFIRM,
                          50003: Intent.AFFIRM,
                          2: Intent.DENY, 50004: Intent.DENY})
SPEEDCHAT_INTENTS.update(_span(100, 109, Intent.GREETING))     # Hi! .. Hello?
SPEEDCHAT_INTENTS[900] = Intent.GREETING                       # Hey!
SPEEDCHAT_INTENTS.update(_span(200, 204, Intent.FAREWELL))     # Bye! .. Have fun!
SPEEDCHAT_INTENTS[205] = Intent.WELLWISH                       # Good luck!
SPEEDCHAT_INTENTS.update(_span(206, 209, Intent.FAREWELL))     # right back .. minutes
# Feelings row.  The upbeat ones are cheers/laughs a bot can echo; the dismayed
# ones ("Oh no!", "Yikes!") get a reassuring reply rather than a blank stare.
SPEEDCHAT_INTENTS.update({300: Intent.CHEER, 301: Intent.CHEER,
                          302: Intent.CHEER, 303: Intent.COMPLIMENT,
                          304: Intent.CHEER, 305: Intent.CHEER,
                          306: Intent.LAUGH, 307: Intent.LAUGH,
                          308: Intent.CHEER, 309: Intent.CHEER,
                          310: Intent.CHEER, 311: Intent.CHEER,
                          312: Intent.CHEER, 313: Intent.CHEER,
                          314: Intent.CHEER, 315: Intent.CHEER})
SPEEDCHAT_INTENTS.update({401: Intent.DISMAY, 402: Intent.DISMAY,
                          403: Intent.DISMAY, 404: Intent.DISMAY,
                          405: Intent.DISMAY, 406: Intent.DISMAY,
                          408: Intent.DISMAY})
SPEEDCHAT_INTENTS.update({500: Intent.THANKS, 502: Intent.THANKS,
                          503: Intent.THANKS, 505: Intent.THANKS,
                          506: Intent.CHEER})                  # That was fun!
SPEEDCHAT_INTENTS[507] = Intent.FRIEND        # Please be my friend!
SPEEDCHAT_INTENTS[509] = Intent.COMPLIMENT    # You guys are great!
SPEEDCHAT_INTENTS.update(_span(600, 603, Intent.COMPLIMENT))   # You look nice..
SPEEDCHAT_INTENTS.update(_span(700, 705, Intent.COMPLIMENT))   # I like your ..
SPEEDCHAT_INTENTS.update({800: Intent.APOLOGY, 801: Intent.APOLOGY})  # Sorry!/Oops!
SPEEDCHAT_INTENTS.update({903: Intent.INSULT, 904: Intent.INSULT,
                          905: Intent.INSULT})                 # not nice / mean / stink
SPEEDCHAT_INTENTS.update({1401: Intent.COMPLIMENT,             # Nice shot!
                          1402: Intent.COMPLIMENT,             # Nice gag!
                          1404: Intent.CHEER,                  # You did it!
                          1405: Intent.CHEER,                  # We did it!
                          1406: Intent.CHEER,                  # Bring it on!
                          1407: Intent.CHEER,                  # Piece of cake!
                          1408: Intent.CHEER,                  # That was easy!
                          1416: Intent.CHEER})                 # We can do this!
# Calls for help.  508 ("Let's work together!") is included deliberately: in
# practice players use it to ask a bystander into a fight.
SPEEDCHAT_INTENTS.update({514: Intent.HELP,     # Can you help me?
                          508: Intent.HELP,     # Let's work together!
                          513: Intent.HELP,     # Would you like some help?
                          1102: Intent.HELP,    # Let's go fight the Cogs!
                          1103: Intent.HELP,    # Let's take over a Cog building!
                          1400: Intent.HELP,    # Hurry!
                          1410: Intent.HELP,    # Help!
                          1412: Intent.HELP,    # We are in trouble.
                          2202: Intent.HELP,    # I need help with the scale!
                          2205: Intent.HELP,    # I need help with the Cogs!
                          30158: Intent.HELP,   # Will you help me fight the VP?
                          51303: Intent.HELP})  # I be needing help!
SPEEDCHAT_INTENTS.update({17600: Intent.COMPANION_FOLLOW,
                          17601: Intent.COMPANION_WAIT,
                          17602: Intent.COMPANION_RESUME,
                          17603: Intent.COMPANION_LEAVE})
# The ordinary navigation phrases double as companion cues.
SPEEDCHAT_INTENTS[1006] = Intent.COMPANION_FOLLOW  # Follow me.
SPEEDCHAT_INTENTS[1010] = Intent.COMPANION_WAIT    # Wait here.
# Status questions a player can actually ask from the SpeedChat menu.  Without
# these a bot only understood a *typed* "what task are you on?", which players
# with SpeedChat-only chat cannot send at all -- the menu question fell through
# to UNKNOWN and the bot answered with a shrug.
SPEEDCHAT_INTENTS[1200] = Intent.STATUS_TASK   # What ToonTask are you working on?
SPEEDCHAT_INTENTS[1003] = Intent.STATUS_LOCATION  # Where should we go?
SPEEDCHAT_INTENTS[1004] = Intent.STATUS_LOCATION  # Which way?
SPEEDCHAT_INTENTS[1001] = Intent.HELP          # Can you teleport to me?


def classifySpeedChat(msgId):
    """Map one SpeedChat phrase id onto an ``Intent``."""
    try:
        return SPEEDCHAT_INTENTS.get(int(msgId), Intent.UNKNOWN)
    except (TypeError, ValueError):
        return Intent.UNKNOWN


# --------------------------------------------------------------------- #
# Stock SpeedChat replies
#
# Bot dialogue should look like dialogue a real player could send from the
# SpeedChat menu.  These ids all come from the existing static SpeedChat table;
# no generated or bot-only sentence is used by the live conversation paths.

_STOCK_REPLY_IDS = {
    Intent.GREETING: (100, 101, 102, 103, 104, 105, 900),
    Intent.THANKS: (501, 502, 503, 505),
    Intent.FAREWELL: (200, 201, 202, 203, 204, 205, 208),
    Intent.AFFIRM: (1, 3, 305, 1000),
    Intent.DENY: (2, 504, 807),
    Intent.WHO: (100, 102, 103, 108),
    Intent.FRIEND: (507,),
    Intent.COMPLIMENT: (500, 502, 509, 601),
    Intent.JOKE: (306, 307, 315),
    # A call for help must never fall through to the UNKNOWN shrug ("Huh?").
    # These are what a bot says when it heard the request but is not the one
    # taking it -- the bot that *is* coming answers through _HELP_REPLY_IDS.
    Intent.HELP: (508, 1416, 1000),
    # Light social reactions.
    Intent.LAUGH: (306, 307, 300),          # Ha ha! / Hee hee! / :-)
    Intent.CHEER: (301, 302, 304, 305, 309, 313, 315, 1416),
    Intent.APOLOGY: (501, 300, 303),        # No problem. / :-) / Cool!
    Intent.WELLWISH: (205, 500, 204, 203),  # Good luck! / Thanks! / Have fun!
    Intent.DISMAY: (1416, 401, 1411),       # We can do this! / Oh no! / Phew!
    Intent.INSULT: (300, 501, 203),         # :-) / No problem. / Have a nice day!
    Intent.UNKNOWN: (409, 809),
}

_HELP_REPLY_IDS = {
    'notFriends': (507,),
    # Befriending a bot is how a player recruits it, so "Please be my friend!"
    # is a promise of help.  A player who has already gathered their maximum
    # party must hear a plain no instead, or the friend request they send next
    # gets declined and the Toon looks like it lied.
    'partyFull': (807, 1009),       # Sorry, I can't. / Let's find other Toons.
    'busyBattle': (802,),
    'busyBuilding': (812,),
    'busy': (813, 804),
    'onMyWay': (206, 1000),
    'needHeal': (410, 1414),
    'needGags': (1413,),
    'healingThenComing': (410, 206),
    'restockingThenComing': (1413, 206),
    'ready': (1000, 1416),
    'cannotReach': (807,),
    'noAnswer': (109, 809),
    'arrived': (508, 1416),
    'gaveUp': (807, 200),
    # Leading a Toon on foot to the thing that needs fighting.  These replace
    # the old "vanish and reappear at the Cog" behaviour, so the wording has to
    # actually invite the player along and then keep them oriented.
    #
    # Every phrase here is said by the Toon doing the *leading*, which is the
    # one that asked for help in the first place.  Getting that backwards reads
    # as nonsense to the player who agreed to come: 17601 "Wait here!" is an
    # order given to a companion, and 1004 "Which way?" is a question asked by
    # somebody following.  A bot that stops to let its helper catch up is not
    # asking for directions to its own Cog -- it is pointing at it.
    'followMe': (17600, 1005),      # Come with me! / This way.
    'thisWay': (1000, 1005),        # Let's go! / This way.
    'waitingForYou': (1005, 1006),  # This way. / Follow me.
    'almostThere': (1416, 1000),    # We can do this! / Let's go!
    'tooFarToLead': (807, 808),     # Sorry, I can't. / I couldn't wait ...
    # The mirror image: a bot *following* a player who has outrun it. Same
    # situation, opposite speaker, so it must not share a key with the ones
    # above -- it did, which is how a companion trailing its player ended up
    # ordering that player to "Wait here!".
    'waitForMe': (1007, 1015),      # Wait for me! / Wait!
}

# Two stock phrases that make a plausible nearby exchange.
_STOCK_SMALL_TALK = (
    (100, 108),            # Hi! / How are you doing?
    (107, 303),            # What's up? / Cool!
    (1200, 1201),          # What ToonTask...? / Let's work on that.
    (1102, 1416),          # Let's fight Cogs! / We can do this!
    (513, 1),              # Would you like help? / Yes.
    (1600, 1413),          # Enough gags / Need more gags.
    (508, 505),            # Let's work together / Good teamwork.
    (511, 305),            # Did you win? / Yeah!
    (106, 100),            # Welcome to Toontown! / Hi!
    (306, 303),            # Ha ha! / Cool!
    (301, 305),            # Yay! / Yeah!
    (108, 1000),           # How are you doing? / Let's go!
    (1102, 508),           # Let's fight Cogs! / Let's work together!
    (205, 500),            # Good luck! / Thanks!
)


def responseSpeedChat(intent, ctx, rng=random):
    """Choose an existing static SpeedChat id for a live bot reply."""
    if intent == Intent.STATUS_LAFF:
        laff = float(ctx.get('laff', 0) or 0)
        maxLaff = float(ctx.get('maxLaff', 0) or 0)
        ratio = laff / maxLaff if maxLaff > 0 else 0.0
        if ratio < 0.35:
            return 410      # I need more Laff points.
        if ratio < 0.65:
            return 1414     # I need a Toon-Up.
        return 1416         # We can do this!
    if intent == Intent.STATUS_GAGS:
        return 1600 if ctx.get('gags') else 1413
    if intent == Intent.STATUS_LOCATION:
        return 1005         # This way.
    if intent == Intent.STATUS_TASK:
        return 1203 if ctx.get('task') else 1299
    if intent == Intent.STATUS_ACTIVITY:
        activity = (ctx.get('activity') or '').lower()
        if 'battle' in activity or 'cog' in activity:
            return 802
        if 'fish' in activity:
            return 811
        if 'building' in activity:
            return 812
        if 'help' in activity or 'friend' in activity:
            return 813
        if 'task' in activity:
            return 804
        return 1000
    choices = _STOCK_REPLY_IDS.get(intent, _STOCK_REPLY_IDS[Intent.UNKNOWN])
    return rng.choice(choices)


def helpSpeedChat(key, rng=random):
    """Choose a stock SpeedChat response for a help/teleport state."""
    choices = _HELP_REPLY_IDS.get(key, _STOCK_REPLY_IDS[Intent.UNKNOWN])
    return rng.choice(choices)


def smallTalkSpeedChat(rng=random):
    """Return one stock ``(openerId, replyId)`` exchange."""
    return rng.choice(_STOCK_SMALL_TALK)


# --------------------------------------------------------------------- #
# Multi-turn ambient conversations
#
# A real playground is not two Toons trading a single "Hi!"/"Hello!" and
# walking off -- it is full of little back-and-forths about whatever is going
# on.  These conversation *threads* are short scripts of stock SpeedChat ids
# spoken by two bots taking turns: the initiator speaks the even-indexed lines
# (0, 2, ...) and the partner the odd-indexed ones (1, 3, ...).  Every line is
# a real SpeedChatStaticText id, so a watching player only ever sees phrases a
# real Toon could have chosen from the menu -- the same rule the rest of this
# module lives by.
#
# Threads are grouped by TOPIC.  BotBrain hands ``conversationThread`` a small
# snapshot of what the *initiator* is actually doing (out hunting Cogs, low on
# Laff, sitting on a task, just won a fight, ...) and the topic weights lean
# toward that, so bots chat about what is happening around them instead of
# reciting the same two lines forever.  There is always a healthy baseline of
# plain friendly chit-chat mixed in so it never feels scripted.

# hoodId (ToontownGlobals) -> the "Let's go to <playground>!" SpeedChat id, so a
# travelling pair can name where they actually are.  Kept here (not in BotBrain)
# to keep every emittable id inside this one testable module.
HOOD_TRAVEL_PHRASE = {
    2000: 1105,  # Toontown Central
    1000: 1106,  # Donald's Dock
    4000: 1107,  # Minnie's Melodyland
    5000: 1108,  # Daisy Gardens
    3000: 1109,  # The Brrrgh
    9000: 1110,  # Donald's Dreamland
}

# Each entry alternates speaker A/B.  Read the comment as "A / B / A / B".
_CONVERSATIONS = {
    # Plain friendly chit-chat -- the always-available baseline.
    'social': (
        (108, 309, 705, 305),   # How are you doing? / Great! / I like this game! / Yeah!
        (100, 102, 108, 309),   # Hi! / Hi there! / How are you doing? / Great!
        (510, 2, 515, 1),       # Are you new here? / No / Have you been here before? / Yes
        (705, 305, 506, 303),   # I like this game! / Yeah! / That was fun! / Cool!
        (509, 500, 505, 303),   # You guys are great! / Thanks! / Good teamwork! / Cool!
        (601, 500, 602, 307),   # You are awesome! / Thanks! / You rock! / Hee hee!
        (107, 303, 705, 305),   # What's up? / Cool! / I like this game! / Yeah!
        (511, 1, 505, 306),     # Did you win? / Yes / Good teamwork! / Ha ha!
    ),
    # Out looking for / about to take on Cogs.
    'cogs': (
        (1102, 1416, 17014, 305),  # Let's fight Cogs! / We can do this! / They won't know what hit them / Yeah!
        (17005, 1406, 1556, 1),    # That Cog looks suspicious / Bring it on! / Weakest Cog first / Yes
        (1103, 1416, 1000, 305),   # Let's take a Cog building! / We can do this! / Let's go! / Yeah!
        (1406, 1407, 1408, 306),   # Bring it on! / Piece of cake! / That was easy! / Ha ha!
        (17003, 1, 1558, 505),     # Save our strongest gags / Yes / Save your powerful gags / Good teamwork!
    ),
    # Just came out of a fight on a good run.
    'victory': (
        (1405, 505, 506, 305),   # We did it! / Good teamwork! / That was fun! / Yeah!
        (1404, 500, 1401, 307),  # You did it! / Thanks! / Nice shot! / Hee hee!
        (1408, 306, 1407, 315),  # That was easy! / Ha ha! / Piece of cake! / Toontastic!
        (17012, 306, 505, 303),  # That was almost graceful / Ha ha! / Good teamwork! / Cool!
    ),
    # Worn down -- low Laff or a rough run.
    'trouble': (
        (17002, 1414, 17008, 1),  # I could use a Toon-Up / I need a Toon-Up / Regroup at playground / Yes
        (1411, 405, 17008, 1),    # Phew! / Ouch! / Regroup at playground / Yes
        (410, 17008, 1005, 1),    # I need more Laff / Regroup at playground / This way / Yes
        (403, 401, 1416, 305),    # Rats! / Oh no! / We can do this! / Yeah!
    ),
    # Gag pouch is running low.
    'gags': (
        (17001, 1600, 17011, 1),  # Pouch getting heavy / I have enough gags / Saving my best gag / Yes
        (1413, 17010, 1, 1005),   # I need more gags / Don't forget to restock / Yes / This way
        (17010, 1600, 505, 303),  # Don't forget to restock / I have enough gags / Good teamwork! / Cool!
    ),
    # Working a ToonTask.
    'task': (
        (1200, 1203, 1201, 1000),  # What ToonTask? / Going to look for that / Let's work on that / Let's go!
        (1205, 1204, 1203, 1),     # Haven't found it yet / Not on this street / Going to look for that / Yes
        (1299, 1200, 1201, 305),   # Need to get a ToonTask / What ToonTask? / Let's work on that / Yeah!
    ),
    'fishing': (
        (1117, 305, 1000, 303),  # Let's go fishing! / Yeah! / Let's go! / Cool!
        (1117, 1, 1005, 305),    # Let's go fishing! / Yes / This way / Yeah!
    ),
    'jellybeans': (
        (1601, 1602, 17009, 1),  # I need more jellybeans / Me too / Quick jellybean break / Yes
        (17009, 1602, 1000, 305),  # Quick jellybean break / Me too / Let's go! / Yeah!
    ),
    # Deciding where to head next.
    'travel': (
        (1003, 1005, 1000, 305),  # Where should we go? / This way / Let's go! / Yeah!
        (1002, 1, 1005, 1000),    # Shall we go? / Yes / This way / Let's go!
        (1009, 1, 1000, 303),     # Let's find other Toons / Yes / Let's go! / Cool!
        (1101, 1, 1005, 305),     # Back to the playground! / Yes / This way / Yeah!
    ),
    # General Toontown silliness / world flavor.
    'silly': (
        (17004, 17006, 306, 303),  # I have a silly plan / This place needs more jokes / Ha ha! / Cool!
        (17006, 705, 306, 305),    # Needs more jokes / I like this game! / Ha ha! / Yeah!
        (17013, 1, 505, 303),      # Let's help the new Toon / Yes / Good teamwork! / Cool!
    ),
}

# Baseline appeal of each topic before the initiator's live state tilts it.
# ``social`` leads so a bot with nothing notable going on still mostly makes
# ordinary small talk; ``victory``/``trouble`` start at zero because they only
# make sense right after a win or while worn down.
_TOPIC_BASE_WEIGHTS = {
    'social': 3.0,
    'travel': 1.5,
    'silly': 1.0,
    'cogs': 1.0,
    'task': 0.8,
    'gags': 0.5,
    'fishing': 0.4,
    'jellybeans': 0.4,
    'victory': 0.0,
    'trouble': 0.0,
}


def _weightedChoice(weights, rng):
    """Sample a key from a ``{key: weight}`` map (weights need not sum to 1)."""
    total = float(sum(w for w in weights.values() if w > 0))
    if total <= 0:
        return 'social'
    pick = rng.random() * total
    upto = 0.0
    for key, weight in weights.items():
        if weight <= 0:
            continue
        upto += weight
        if pick <= upto:
            return key
    return 'social'


def conversationTopic(ctx, rng=random):
    """Weight ambient topics by what the initiating bot is actually doing."""
    ctx = ctx or {}
    weights = dict(_TOPIC_BASE_WEIGHTS)
    state = (ctx.get('state') or '').lower()
    laffRatio = ctx.get('laffRatio')
    confidence = float(ctx.get('confidence', 0.0) or 0.0)

    if state in ('hunt', 'askhelp', 'helpreserved', 'helprun', 'helptravel'):
        weights['cogs'] += 3.0
    elif state == 'building':
        weights['cogs'] += 2.5
    elif state == 'fishing':
        weights['fishing'] += 3.0
    elif state in ('idle', 'move', 'waitingforworld', 'visit'):
        weights['social'] += 1.0
        weights['travel'] += 0.5

    if ctx.get('hasTask'):
        weights['task'] += 2.0
    if ctx.get('lowGags'):
        weights['gags'] += 3.0

    if laffRatio is not None:
        if laffRatio < 0.4:
            weights['trouble'] += 3.0
        elif laffRatio < 0.6:
            weights['trouble'] += 1.0

    # Recent battle luck: a bot on a winning streak brags, a beaten-down one
    # commiserates.  ``confidence`` is the BotDecisions mood signal in [-1, 1].
    if confidence > 0.2:
        weights['victory'] += 1.5 + confidence * 2.5
    elif confidence < -0.2:
        weights['trouble'] += 1.5 + (-confidence) * 2.5

    return _weightedChoice(weights, rng)


def conversationThread(ctx, rng=random):
    """Return an alternating-speaker list of SpeedChat ids for a nearby chat.

    The list is always at least two lines.  ``ctx`` is the initiator's live
    snapshot (see ``BotBrain.smallTalkContext``); pass ``{}`` for a purely
    random exchange.
    """
    ctx = ctx or {}
    topic = conversationTopic(ctx, rng)
    if topic == 'travel':
        # Name the actual playground half the time so travel talk isn't always
        # a vague "This way."
        phraseId = HOOD_TRAVEL_PHRASE.get(ctx.get('hoodId'))
        if phraseId and rng.random() < 0.5:
            return (phraseId, 1, 1005, 1000)  # Let's go to X! / Yes / This way / Let's go!
    threads = _CONVERSATIONS.get(topic) or _CONVERSATIONS['social']
    return rng.choice(threads)


def battleReactionSpeedChat(kind='normal', lowLaff=False, rng=random):
    """Choose one stock phrase appropriate after the battle movie ends."""
    if lowLaff:
        return rng.choice((410, 1414, 1411))          # Need Laff / Toon-Up / Phew!
    if kind in ('helper', 'group', 'companion'):
        return rng.choice((505, 508, 1401, 1402, 1405, 1416, 304))
    return rng.choice((303, 305, 505, 1401, 1402, 1404, 1408, 1416))


# --------------------------------------------------------------------- #
# Personas
#
# A persona only changes voice, never behavior.  Index is derived from the
# avatar id so a given bot keeps one voice for its whole life without the
# roster file having to store anything.

PERSONAS = ('cheerful', 'chill', 'eager', 'goofy')


def personaFor(avId):
    try:
        return PERSONAS[int(avId) % len(PERSONAS)]
    except (TypeError, ValueError):
        return PERSONAS[0]
