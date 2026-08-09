"""Random name generation for Toon Bots.

Two styles, matching what real players produce:
  * "pick-a-name" names built from the official NameMaster parts file, using
    the exact combination rules of toontown.makeatoon.NameGenerator (which we
    do not import directly because it touches TextNode/fonts, unavailable on
    a headless AI server).
  * "typed" names assembled from a curated word pool, optionally extended by
    the user through config/bot_names.json:
        {
          "typedWhole":  ["Snickerdoodle", ...],
          "typedFirst":  ["Fluffy", ...],
          "typedSecond": ["Biscuit", ...]
        }
"""

import json
import os
import random

from toontown.toonbase import TTLocalizer
from toontown.bots.BotLog import getBotLog

NAME_MASTER_PATH = os.path.join('resources', 'phase_3', 'etc')
BOT_NAMES_CONFIG = os.path.join('config', 'bot_names.json')

# Category ids in the NameMaster file, same order NameGenerator uses.
BOY_TITLES = 0
GIRL_TITLES = 1
NEUTRAL_TITLES = 2
BOY_FIRSTS = 3
GIRL_FIRSTS = 4
NEUTRAL_FIRSTS = 5
CAP_PREFIXES = 6
LAST_PREFIXES = 7
LAST_SUFFIXES = 8

# Starter pool for "typed" style names; config/bot_names.json can extend it.
DEFAULT_TYPED_FIRST = [
    'Fluffy', 'Silly', 'Wacky', 'Bouncy', 'Sleepy', 'Grumpy', 'Snazzy',
    'Zippy', 'Dizzy', 'Jolly', 'Loopy', 'Nutty', 'Perky', 'Quirky',
    'Sparky', 'Sunny', 'Toasty', 'Wiggly', 'Zany', 'Giggles',
]
DEFAULT_TYPED_SECOND = [
    'Biscuit', 'Waffles', 'Noodle', 'Pickles', 'Sprinkles', 'Muffin',
    'Doodle', 'Pretzel', 'Cupcake', 'Jellybean', 'Marshmallow', 'Pudding',
    'Snickers', 'Taffy', 'Wombat', 'Zigzag', 'Bumbles', 'Crumbs',
]
DEFAULT_TYPED_WHOLE = [
    'Snickerdoodle', 'Bumblefluff', 'Wafflesworth', 'Picklesby',
    'Zoodlewhack', 'Tumbleweed', 'Fizzlepop', 'Gigglesnort',
]


class BotNameGenerator:
    def __init__(self):
        self.log = getBotLog()
        self.categories = {i: [] for i in range(9)}
        self.typedFirst = list(DEFAULT_TYPED_FIRST)
        self.typedSecond = list(DEFAULT_TYPED_SECOND)
        self.typedWhole = list(DEFAULT_TYPED_WHOLE)
        self.__loadNameMaster()
        self.__loadTypedConfig()

    def __loadNameMaster(self):
        path = os.path.join(NAME_MASTER_PATH, TTLocalizer.NameShopNameMaster)
        try:
            with open(path, 'r', encoding='utf-8', errors='replace') as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith('#'):
                        continue
                    a1 = line.find('*')
                    a2 = line.find('*', a1 + 1)
                    if a1 == -1 or a2 == -1:
                        continue
                    try:
                        category = int(line[a1 + 1:a2])
                    except ValueError:
                        continue
                    name = line[a2 + 1:].rstrip()
                    if category in self.categories and name:
                        self.categories[category].append(name)
            self.log.info('NAMES', 'Loaded name master %s (%s parts)' %
                          (path, sum(len(v) for v in self.categories.values())))
        except Exception as e:
            self.log.warning('NAMES', 'Could not read name master %s: %s' % (path, e))

    def __loadTypedConfig(self):
        if not os.path.exists(BOT_NAMES_CONFIG):
            return
        try:
            with open(BOT_NAMES_CONFIG, 'r', encoding='utf-8') as f:
                data = json.load(f)
            self.typedFirst.extend(data.get('typedFirst', []))
            self.typedSecond.extend(data.get('typedSecond', []))
            self.typedWhole.extend(data.get('typedWhole', []))
            self.log.info('NAMES', 'Loaded typed-name pool from %s' % BOT_NAMES_CONFIG)
        except Exception as e:
            self.log.warning('NAMES', 'Could not read %s: %s' % (BOT_NAMES_CONFIG, e))

    def hasNameParts(self):
        return any(self.categories[c] for c in (BOY_FIRSTS, GIRL_FIRSTS, NEUTRAL_FIRSTS))

    def randomPickAName(self, boy):
        """Mirror of NameGenerator.randomName()."""
        style = random.choice(['title-first', 'title-last', 'first', 'last',
                               'first-last', 'title-first-last'])
        titleFlag = 'title' in style
        firstFlag = 'first' in style
        lastFlag = 'last' in style
        parts = []
        if titleFlag:
            titleList = self.categories[NEUTRAL_TITLES][:]
            titleList += self.categories[BOY_TITLES if boy else GIRL_TITLES]
            if titleList:
                parts.append(random.choice(titleList))
        if firstFlag:
            firstList = self.categories[NEUTRAL_FIRSTS][:]
            firstList += self.categories[BOY_FIRSTS if boy else GIRL_FIRSTS]
            if firstList:
                parts.append(random.choice(firstList))
        if lastFlag:
            prefixes = self.categories[LAST_PREFIXES]
            suffixes = self.categories[LAST_SUFFIXES]
            if prefixes and suffixes:
                lastPrefix = random.choice(prefixes)
                lastSuffix = random.choice(suffixes)
                if lastPrefix in self.categories[CAP_PREFIXES]:
                    lastSuffix = lastSuffix.capitalize()
                parts.append(lastPrefix + lastSuffix)
        return ' '.join(parts)

    def randomTypedName(self):
        roll = random.random()
        if roll < 0.3 and self.typedWhole:
            return random.choice(self.typedWhole)
        first = random.choice(self.typedFirst) if self.typedFirst else 'Toon'
        second = random.choice(self.typedSecond) if self.typedSecond else 'Bot'
        return '%s %s' % (first, second)

    def randomName(self, boy, usedNames=None, typedChance=0.3):
        """Generate a name, avoiding (case-insensitive) collisions with usedNames."""
        used = {n.lower() for n in (usedNames or ())}
        for _ in range(40):
            if self.hasNameParts() and random.random() >= typedChance:
                name = self.randomPickAName(boy)
            else:
                name = self.randomTypedName()
            if name and name.lower() not in used:
                return name
        # Extremely unlikely fallback: tack on a numeral like typed names do.
        base = name or 'Toon Bot'
        n = 2
        while ('%s %s' % (base, n)).lower() in used:
            n += 1
        return '%s %s' % (base, n)
