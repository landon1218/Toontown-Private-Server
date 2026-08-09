"""Offline checks for the bot conversation layer (toontown/bots/BotChat.py).

BotChat has no Panda/AI imports, so this runs under plain python with no
district, socket, or ppython:

    python tools/test_botchat.py

It pins three things:
  * typed open/whisper text is classified into the right Intent (the "understand
    common words" surface a player types near a bot);
  * SpeedChat menu ids map to the right Intent (the SpeedChat surface);
  * every reply id the module can ever emit is a real SpeedChatStaticText id,
    so a bot never tries to speak a phrase that does not exist.
"""

import os
import random
import sys

REPO = 'B:/open-toontown-develop'
os.chdir(REPO)
sys.path.insert(0, REPO)

from toontown.bots import BotChat as C  # noqa: E402

FAILURES = []


def check(label, condition, detail=''):
    if not condition:
        FAILURES.append(label)
        print('  [FAIL] %s%s' % (label, ('  -- %s' % detail) if detail else ''))
    else:
        print('  [ok  ] %s' % label)


# --------------------------------------------------------------------- #
# Typed-text classification

CLASSIFY_CASES = {
    # greetings / farewells across common spellings
    'hi there': C.Intent.GREETING,
    'heyy': C.Intent.GREETING,
    'howdy partner': C.Intent.GREETING,
    'good morning': C.Intent.GREETING,
    'wassup': C.Intent.GREETING,
    'bye bye': C.Intent.FAREWELL,
    'ttyl': C.Intent.FAREWELL,
    'peace out': C.Intent.FAREWELL,
    'gotta go gn': C.Intent.FAREWELL,
    # thanks
    'thanks so much': C.Intent.THANKS,
    'ty': C.Intent.THANKS,
    'cheers': C.Intent.THANKS,
    'youre a lifesaver': C.Intent.THANKS,
    # help, many phrasings and word orders
    'help me please': C.Intent.HELP,
    'i need help': C.Intent.HELP,
    'too many cogs': C.Intent.HELP,
    'these cogs are too tough': C.Intent.HELP,
    'lets fight cogs with me': C.Intent.HELP,
    'can you help': C.Intent.HELP,
    'you coming': C.Intent.HELP,
    'im in trouble': C.Intent.HELP,
    'sos': C.Intent.HELP,
    'teleport to me': C.Intent.HELP,
    # yes / no
    'yes please': C.Intent.AFFIRM,
    'sure thing': C.Intent.AFFIRM,
    'count me in': C.Intent.AFFIRM,
    'nah': C.Intent.DENY,
    'nvm': C.Intent.DENY,
    'no thanks': C.Intent.DENY,
    # status questions
    'how are you': C.Intent.STATUS_LAFF,
    'what gags do you have': C.Intent.STATUS_GAGS,
    'where are you': C.Intent.STATUS_LOCATION,
    'where are you going': C.Intent.STATUS_LOCATION,
    'what street is this': C.Intent.STATUS_LOCATION,
    'what task are you on': C.Intent.STATUS_TASK,
    'what are you doing': C.Intent.STATUS_ACTIVITY,
    'you busy': C.Intent.STATUS_ACTIVITY,
    'wyd': C.Intent.STATUS_ACTIVITY,
    # identity / friend
    'are you a bot': C.Intent.WHO,
    'whats your name': C.Intent.WHO,
    'add me': C.Intent.FRIEND,
    'wanna be friends': C.Intent.FRIEND,
    # compliments
    'nice': C.Intent.COMPLIMENT,
    'awesome!': C.Intent.COMPLIMENT,
    'good job': C.Intent.COMPLIMENT,
    'youre awesome': C.Intent.COMPLIMENT,
    'i like your toon': C.Intent.COMPLIMENT,
    # new light social reactions
    'lol': C.Intent.LAUGH,
    'haha that was great': C.Intent.LAUGH,
    'hehe': C.Intent.LAUGH,
    'woohoo': C.Intent.CHEER,
    'yay': C.Intent.CHEER,
    'gg': C.Intent.CHEER,
    'we did it': C.Intent.CHEER,
    'good luck': C.Intent.WELLWISH,
    'glhf': C.Intent.WELLWISH,
    'have fun': C.Intent.WELLWISH,
    'sorry': C.Intent.APOLOGY,
    'my bad': C.Intent.APOLOGY,
    'oops': C.Intent.APOLOGY,
    'you stink': C.Intent.INSULT,
    'noob': C.Intent.INSULT,
    # companion commands
    'follow me': C.Intent.COMPANION_FOLLOW,
    'lets team up': C.Intent.COMPANION_FOLLOW,
    'wait here': C.Intent.COMPANION_WAIT,
    'stay put': C.Intent.COMPANION_WAIT,
    'you can go now': C.Intent.COMPANION_LEAVE,
    'follow me again': C.Intent.COMPANION_RESUME,
    # jokes / unknown
    'tell me a joke': C.Intent.JOKE,
    'asdfghjkl': C.Intent.UNKNOWN,
    '': C.Intent.UNKNOWN,
}

# Precedence guards: a call for help that mentions a task must not be read as a
# status question, and a bare celebratory word must not be a plain compliment.
PRECEDENCE_CASES = {
    'can you help me with my task': C.Intent.HELP,
    'good game': C.Intent.CHEER,        # not COMPLIMENT / THANKS
    'haha': C.Intent.LAUGH,             # not GREETING
}


def test_typed_classification():
    print('Typed-text classification')
    for text, expected in dict(CLASSIFY_CASES, **PRECEDENCE_CASES).items():
        got = C.classify(text)
        check('%-34r -> %s' % (text, expected), got == expected,
              'got %s' % got)


# --------------------------------------------------------------------- #
# SpeedChat classification

SPEEDCHAT_CASES = {
    1: C.Intent.AFFIRM, 2: C.Intent.DENY,
    100: C.Intent.GREETING, 900: C.Intent.GREETING,
    200: C.Intent.FAREWELL, 205: C.Intent.WELLWISH,
    301: C.Intent.CHEER, 306: C.Intent.LAUGH, 315: C.Intent.CHEER,
    401: C.Intent.DISMAY, 408: C.Intent.DISMAY,
    500: C.Intent.THANKS, 506: C.Intent.CHEER,
    507: C.Intent.FRIEND, 509: C.Intent.COMPLIMENT,
    600: C.Intent.COMPLIMENT, 705: C.Intent.COMPLIMENT,
    800: C.Intent.APOLOGY, 905: C.Intent.INSULT,
    514: C.Intent.HELP, 1102: C.Intent.HELP, 1410: C.Intent.HELP,
    1200: C.Intent.STATUS_TASK, 1003: C.Intent.STATUS_LOCATION,
    1006: C.Intent.COMPANION_FOLLOW, 1010: C.Intent.COMPANION_WAIT,
    17600: C.Intent.COMPANION_FOLLOW, 17603: C.Intent.COMPANION_LEAVE,
    1404: C.Intent.CHEER, 1401: C.Intent.COMPLIMENT,
    99999: C.Intent.UNKNOWN,
}


def test_speedchat_classification():
    print('\nSpeedChat classification')
    for msgId, expected in SPEEDCHAT_CASES.items():
        got = C.classifySpeedChat(msgId)
        check('SpeedChat %-6s -> %s' % (msgId, expected), got == expected,
              'got %s' % got)


# --------------------------------------------------------------------- #
# Emote requests (only the always-available emotes come back)

def test_emote_requests():
    print('\nEmote requests')
    for text, expected in {
        'wave': 0, 'wave back': 0, 'shrug': 5, 'i dunno': 5,
        'hmm': 7, 'yawn': 8, 'confused': 11,
        'dance': None, 'do a backflip': None, 'hello': None,
    }.items():
        got = C.emoteRequest(text)
        check('emote %-14r -> %s' % (text, expected), got == expected,
              'got %s' % got)


# --------------------------------------------------------------------- #
# Multi-turn ambient conversations
#
# The initiator's live snapshot should tilt the topic toward what it is doing,
# while every line stays a real, alternating-speaker SpeedChat exchange.

_CONVO_CONTEXTS = (
    {},
    {'state': 'idle'},
    {'state': 'hunt'},
    {'state': 'building'},
    {'state': 'fishing'},
    {'hasTask': True},
    {'lowGags': True},
    {'laffRatio': 0.2},
    {'laffRatio': 1.0},
    {'confidence': 0.8},
    {'confidence': -0.8},
    {'state': 'move', 'hoodId': 2000},
)


def _topic_rate(ctx, topic, samples=600, seed=99):
    rng = random.Random(seed)
    hits = sum(1 for _ in range(samples)
               if C.conversationTopic(ctx, rng) == topic)
    return hits / float(samples)


def test_conversations():
    print('\nAmbient conversations')
    # Structure: every thread alternates speakers, so it needs at least two
    # lines, and conversationThread must always hand back a usable exchange.
    for topic, threads in C._CONVERSATIONS.items():
        for thread in threads:
            check('thread %-10s %s has >= 2 lines' % (topic, list(thread)),
                  len(thread) >= 2)
    rng = random.Random(7)
    for ctx in _CONVO_CONTEXTS:
        thread = C.conversationThread(ctx, rng)
        check('conversationThread%s -> %s' % (ctx, list(thread)),
              isinstance(thread, (tuple, list)) and len(thread) >= 2,
              'got %r' % (thread,))

    # State/mood signals must visibly bias the topic (thresholds sit well under
    # the ~0.26-0.30 share each strong signal produces, so this is not flaky).
    check('out hunting leans Cog talk',
          _topic_rate({'state': 'hunt'}, 'cogs') > 0.15,
          '%.2f' % _topic_rate({'state': 'hunt'}, 'cogs'))
    check('fishing leans fishing talk',
          _topic_rate({'state': 'fishing'}, 'fishing') > 0.15,
          '%.2f' % _topic_rate({'state': 'fishing'}, 'fishing'))
    check('low gags leans restock talk',
          _topic_rate({'lowGags': True}, 'gags') > 0.15,
          '%.2f' % _topic_rate({'lowGags': True}, 'gags'))
    check('low laff leans trouble talk',
          _topic_rate({'laffRatio': 0.2}, 'trouble') > 0.12,
          '%.2f' % _topic_rate({'laffRatio': 0.2}, 'trouble'))
    check('a winning streak leans victory talk',
          _topic_rate({'confidence': 0.8}, 'victory') > 0.12,
          '%.2f' % _topic_rate({'confidence': 0.8}, 'victory'))
    check('a task on the books leans task talk',
          _topic_rate({'hasTask': True}, 'task') > 0.12,
          '%.2f' % _topic_rate({'hasTask': True}, 'task'))
    # The playground-naming travel line only appears when a hood is supplied.
    hoodRng = random.Random(3)
    named = set()
    for _ in range(400):
        named.update(C.conversationThread({'state': 'move', 'hoodId': 5000},
                                          hoodRng))
    check('travel talk can name the current playground (1108)', 1108 in named)


# --------------------------------------------------------------------- #
# Every reply id the module can emit must be a real SpeedChatStaticText id.

def _all_reply_ids():
    ids = set()
    for table in (C._STOCK_REPLY_IDS, C._HELP_REPLY_IDS):
        for value in table.values():
            ids.update(value)
    for opener, reply in C._STOCK_SMALL_TALK:
        ids.update((opener, reply))
    # Multi-turn conversation threads and the hood-travel lines.
    for threads in C._CONVERSATIONS.values():
        for thread in threads:
            ids.update(thread)
    ids.update(C.HOOD_TRAVEL_PHRASE.values())
    convoRng = random.Random(20260723)
    for ctx in _CONVO_CONTEXTS:
        for _ in range(40):
            ids.update(C.conversationThread(ctx, convoRng))
    # Context-driven and reaction replies, exercised across their branches.
    ctxs = [
        {'laff': 5, 'maxLaff': 50}, {'laff': 30, 'maxLaff': 50},
        {'laff': 50, 'maxLaff': 50}, {'gags': [('Throw', 3)]}, {'gags': []},
        {'task': 'x'}, {'task': None},
        {'activity': 'battle'}, {'activity': 'fishing'},
        {'activity': 'building'}, {'activity': 'helping a friend'},
        {'activity': 'task'}, {'activity': 'idle'},
    ]
    for intent in vars(C.Intent).values():
        if not isinstance(intent, str) or intent.startswith('__'):
            continue
        for ctx in ctxs:
            ids.add(C.responseSpeedChat(intent, ctx))
    for key in C._HELP_REPLY_IDS:
        ids.add(C.helpSpeedChat(key))
    for kind in ('normal', 'helper', 'group', 'companion'):
        for low in (True, False):
            ids.add(C.battleReactionSpeedChat(kind=kind, lowLaff=low))
    for opener, reply in [C.smallTalkSpeedChat() for _ in range(50)]:
        ids.update((opener, reply))
    return ids


def test_reply_ids_all_exist():
    print('\nReply-id validity')
    from otp.otpbase import OTPLocalizerEnglish as L
    valid = set(L.SpeedChatStaticTextCommon) | set(L.SpeedChatStaticTextToontown)
    used = _all_reply_ids()
    missing = sorted(i for i in used if i not in valid)
    check('every reply id BotChat can emit exists in SpeedChatStaticText',
          not missing, 'missing: %s' % missing)
    check('a meaningful number of replies were exercised', len(used) >= 60,
          '%d ids' % len(used))


if __name__ == '__main__':
    test_typed_classification()
    test_speedchat_classification()
    test_emote_requests()
    test_conversations()
    test_reply_ids_all_exist()

    print('\n' + '-' * 60)
    if FAILURES:
        print('%d check(s) FAILED: %s' % (len(FAILURES), ', '.join(FAILURES)))
        sys.exit(1)
    print('All bot-chat checks passed.')
