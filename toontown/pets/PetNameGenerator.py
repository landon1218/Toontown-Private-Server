import os
import random

from direct.directnotify import DirectNotifyGlobal
from direct.showbase import AppRunnerGlobal
from panda3d.core import DSearchPath, Filename, StreamReader, VirtualFileSystem
from toontown.toonbase import TTLocalizer


class PetNameGenerator:
    notify = DirectNotifyGlobal.directNotify.newCategory('PetNameGenerator')

    # These names are only used when the original localized
    # PetNameMaster*.txt resource is not installed.  The tuple's first value
    # is the name category used by the original file: 0=boy, 1=girl,
    # 2=gender-neutral.  Pet DNA itself uses 1=boy and 0=girl, which is why
    # randomName maps those values below.
    FallbackNames = (
        (0, 'Alfie'), (0, 'Archie'), (0, 'Bailey'), (0, 'Barney'),
        (0, 'Baxter'), (0, 'Benji'), (0, 'Biscuit'), (0, 'Buddy'),
        (0, 'Buster'), (0, 'Charlie'), (0, 'Chester'), (0, 'Cooper'),
        (0, 'Dexter'), (0, 'Duke'), (0, 'Eddie'), (0, 'Finn'),
        (0, 'George'), (0, 'Gizmo'), (0, 'Harvey'), (0, 'Henry'),
        (0, 'Jack'), (0, 'Jasper'), (0, 'Louie'), (0, 'Lucky'),
        (0, 'Max'), (0, 'Milo'), (0, 'Monty'), (0, 'Murphy'),
        (0, 'Oliver'), (0, 'Oscar'), (0, 'Riley'), (0, 'Rocky'),
        (0, 'Sammy'), (0, 'Teddy'), (0, 'Toby'), (0, 'Winston'),

        (1, 'Abby'), (1, 'Annie'), (1, 'Bella'), (1, 'Bonnie'),
        (1, 'Cleo'), (1, 'Coco'), (1, 'Daisy'), (1, 'Dixie'),
        (1, 'Dolly'), (1, 'Ellie'), (1, 'Gigi'), (1, 'Ginger'),
        (1, 'Gracie'), (1, 'Hazel'), (1, 'Holly'), (1, 'Honey'),
        (1, 'Lily'), (1, 'Lola'), (1, 'Lucy'), (1, 'Lulu'),
        (1, 'Maggie'), (1, 'Maisie'), (1, 'Millie'), (1, 'Minnie'),
        (1, 'Molly'), (1, 'Nellie'), (1, 'Penny'), (1, 'Pippa'),
        (1, 'Poppy'), (1, 'Rosie'), (1, 'Ruby'), (1, 'Sadie'),
        (1, 'Sophie'), (1, 'Tilly'), (1, 'Winnie'), (1, 'Zoe'),

        (2, 'Bubbles'), (2, 'Buttons'), (2, 'Caramel'), (2, 'Cheerio'),
        (2, 'Cookie'), (2, 'Cuddles'), (2, 'Cupcake'), (2, 'Doodle'),
        (2, 'Fluffy'), (2, 'Freckles'), (2, 'Fudge'), (2, 'Jellybean'),
        (2, 'Marbles'), (2, 'Mittens'), (2, 'Mochi'), (2, 'Muffin'),
        (2, 'Nibbles'), (2, 'Noodle'), (2, 'Peaches'), (2, 'Peanut'),
        (2, 'Pepper'), (2, 'Pickles'), (2, 'Pudding'), (2, 'Pumpkin'),
        (2, 'Scooter'), (2, 'Skittles'), (2, 'Snickers'), (2, 'Socks'),
        (2, 'Sprinkles'), (2, 'Taffy'), (2, 'Toffee'), (2, 'Waffles'),
    )

    def __init__(self):
        self.boyFirsts = []
        self.girlFirsts = []
        self.neutralFirsts = []
        self.nameDictionary = {}
        self.generateLists()

    def _buildSearchPath(self):
        searchPath = DSearchPath()

        if AppRunnerGlobal.appRunner:
            searchPath.appendDirectory(Filename.expandFrom('$TT_3_ROOT/phase_3/etc'))
        else:
            # Original Toontown layout.
            searchPath.appendDirectory(Filename('phase_3/etc'))
            # This project keeps phase files below the source-root resources
            # directory, so support that layout directly as well.
            searchPath.appendDirectory(Filename('resources/phase_3/etc'))

            toontownRoot = os.path.expandvars('$TOONTOWN')
            if toontownRoot and toontownRoot != '$TOONTOWN':
                searchPath.appendDirectory(
                    Filename.fromOsSpecific(os.path.join(toontownRoot, 'src', 'configfiles')))

            moduleRoot = os.path.abspath(
                os.path.join(os.path.dirname(__file__), os.pardir, os.pardir))
            searchPath.appendDirectory(
                Filename.fromOsSpecific(os.path.join(moduleRoot, 'phase_3', 'etc')))
            searchPath.appendDirectory(
                Filename.fromOsSpecific(os.path.join(moduleRoot, 'resources', 'phase_3', 'etc')))
            searchPath.appendDirectory(Filename('.'))

        return searchPath

    @staticmethod
    def _decodeLine(line):
        # Panda3D 1.11 StreamReader returns bytes under Python 3.  Convert
        # those bytes before using ordinary string operations.
        if isinstance(line, bytes):
            try:
                return line.decode('utf-8')
            except UnicodeDecodeError:
                return line.decode('latin-1')
        return str(line)

    def _loadNameFile(self):
        filename = Filename(TTLocalizer.PetNameMaster)
        vfs = VirtualFileSystem.getGlobalPtr()
        if not vfs.resolveFilename(filename, self._buildSearchPath()):
            return False

        stream = vfs.openReadFile(filename, 1)
        if not stream:
            return False

        # owns_stream must stay 0: the VirtualFileSystem owns this stream and
        # reclaims it via closeReadFile below.  Letting StreamReader own it too
        # deletes the same native stream twice, which corrupts the heap and
        # hard-crashes the process (0xC0000374) instead of raising.
        reader = StreamReader(stream, 0)
        try:
            currentLine = reader.readline()
            while currentLine:
                line = self._decodeLine(currentLine).strip()
                if line and not line.startswith('#'):
                    firstSeparator = line.find('*')
                    secondSeparator = line.find('*', firstSeparator + 1)
                    if firstSeparator <= 0 or secondSeparator <= firstSeparator:
                        raise ValueError('Malformed pet name line: %r' % line)

                    uniqueId = int(line[:firstSeparator])
                    nameType = int(line[firstSeparator + 1:secondSeparator])
                    name = line[secondSeparator + 1:].strip()
                    if nameType not in (0, 1, 2) or not name:
                        raise ValueError('Invalid pet name entry: %r' % line)
                    self.nameDictionary[uniqueId] = (nameType, name)
                currentLine = reader.readline()
        finally:
            # VirtualFileSystem owns the stream returned by openReadFile.
            # Closing both StreamReader and the VFS stream can double-close
            # the same native handle on Panda3D 1.11.
            try:
                vfs.closeReadFile(stream)
            except Exception:
                pass

        return bool(self.nameDictionary)

    def _loadFallbackNames(self):
        self.nameDictionary = {
            uniqueId: nameInfo
            for uniqueId, nameInfo in enumerate(self.FallbackNames)
        }
        self.notify.warning(
            'Could not find %s; using %s built-in doodle names.' %
            (TTLocalizer.PetNameMaster, len(self.nameDictionary)))

    def _rebuildGenderLists(self):
        self.boyFirsts = []
        self.girlFirsts = []
        self.neutralFirsts = []
        masterList = [self.boyFirsts, self.girlFirsts, self.neutralFirsts]
        for nameType, name in self.nameDictionary.values():
            masterList[nameType].append(name)

    def generateLists(self):
        self.nameDictionary = {}
        try:
            loaded = self._loadNameFile()
        except Exception as error:
            loaded = False
            self.notify.warning(
                'Could not read %s (%s); using built-in doodle names.' %
                (TTLocalizer.PetNameMaster, error))

        if not loaded:
            self._loadFallbackNames()

        self._rebuildGenderLists()
        return 1

    def getName(self, uniqueID):
        try:
            return self.nameDictionary[int(uniqueID)][1]
        except (KeyError, TypeError, ValueError):
            return self.nameDictionary[min(self.nameDictionary)][1]

    def returnUniqueID(self, name):
        for uniqueId, nameInfo in self.nameDictionary.items():
            if nameInfo[1] == name:
                return uniqueId
        return -1

    def randomName(self, gender=None, seed=None):
        oldState = random.getstate()
        try:
            if seed is not None:
                random.seed(seed)
            if gender is None:
                gender = random.choice([0, 1])

            firstList = self.neutralFirsts[:]
            if gender == 1:
                firstList += self.boyFirsts
            elif gender == 0:
                firstList += self.girlFirsts
            else:
                self.notify.error('Pet gender must be 0 (girl) or 1 (boy).')

            return random.choice(firstList)
        finally:
            random.setstate(oldState)
