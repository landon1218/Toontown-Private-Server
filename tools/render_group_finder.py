"""Offscreen preview of the Group Finder Shticker-book page and HUD panel.

Builds the *real* GroupFinderPage / GroupFinderPanel classes against a synthetic
server snapshot and writes a PNG, so the layout can be re-tuned without
launching the client.  Nothing here re-implements the layout: if it looks right
in the PNG it looks right in the game.

    ppython tools/render_group_finder.py                  # every view, one PNG each
    ppython tools/render_group_finder.py browse out.png   # a single view

Views: browse, create, members, settings, empty, leader (HUD), member (HUD).

etc/Configrc.prc pins aspect-ratio to 1.333333, so aspect2d is always 2.6667
wide however wide the window is -- that is the budget the HUD panel has to fit
in.  The page itself lives in the book's own space (x +/-0.95, z +/-0.70).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from panda3d.core import loadPrcFileData

loadPrcFileData('', 'window-type offscreen')
loadPrcFileData('', 'win-size 1600 1200')
loadPrcFileData('', 'aspect-ratio 1.333333')
loadPrcFileData('', 'audio-library-name null')
loadPrcFileData('', 'default-model-extension .bam')
loadPrcFileData('', 'framebuffer-multisample 1')
loadPrcFileData('', 'multisamples 4')

from direct.showbase.ShowBase import ShowBase
from direct.gui.DirectGui import DirectFrame, DGG
from panda3d.core import Filename

base = ShowBase()


class FakeAvatar:
    """Just enough local Toon for the page/panel to render."""

    doId = 100000001
    groupFinderState = None

    def sendUpdate(self, *args, **kwargs):
        pass


base.localAvatar = FakeAvatar()
import builtins
builtins.localAvatar = base.localAvatar

from toontown.groupfinder import GroupFinderGlobals
from toontown.shtiker import GroupFinderPage
from toontown.shtiker import ShtikerBook

LEADER_ID = FakeAvatar.doId
OTHER_ID = 100000002


def member(avId, name, laff, currentLaff, gagLevel, leader=False, ai=False):
    return {'id': avId, 'name': name, 'laff': laff, 'currentLaff': currentLaff,
            'gagLevel': gagLevel, 'leader': leader, 'ai': ai}


def group(groupId, leaderId, activity, objective, cogType, members,
          purpose='Questing', gagTrack='Any Gag Track', minLaff=0,
          allowAI=True, playgroundName='Toontown Central'):
    return {
        'id': groupId, 'leaderId': leaderId,
        'leaderName': members[0]['name'],
        'activity': activity, 'objective': objective, 'cogType': cogType,
        'purpose': purpose, 'gagTrack': gagTrack, 'minLaff': minLaff,
        'allowAI': allowAI, 'size': len(members),
        'districtId': 400000000, 'districtName': 'Sillyville',
        'streetName': 'Silly Street', 'playgroundName': playgroundName,
        'readyState': '',
        'maxSize': GroupFinderGlobals.MAX_GROUP_SIZE, 'members': members,
    }


OWN_GROUP = group(
    41, LEADER_ID, 'Cog Building', '4 Stories', 'Sellbot',
    [member(LEADER_ID, 'Sir Bumbleflip', 87, 71, 6, leader=True),
     member(OTHER_ID, 'Loopy McDoodlesnout', 74, 74, 5),
     member(3, 'Zippy', 51, 39, 4, ai=True)],
    purpose='Questing + Training', gagTrack='Magic', minLaff=45)

JOINED_GROUP = dict(OWN_GROUP, leaderId=OTHER_ID,
                    leaderName='Loopy McDoodlesnout')
JOINED_GROUP['members'] = [
    member(OTHER_ID, 'Loopy McDoodlesnout', 74, 74, 5, leader=True),
    member(LEADER_ID, 'Sir Bumbleflip', 87, 71, 6),
    member(3, 'Zippy', 51, 39, 4, ai=True)]

OTHER_GROUPS = [
    group(42, 7, 'Cog Building', '3 Stories', 'Cashbot',
          [member(7, 'Doctor Wackypop', 62, 62, 5, leader=True),
           member(8, 'Fizzy', 48, 48, 4, ai=True)]),
    group(43, 9, 'Sellbot Factory', 'Long Route', GroupFinderGlobals.ANY_COG_TYPE,
          [member(9, 'Bizzy Bumberpocket', 95, 95, 6, leader=True),
           member(10, 'Peppy', 70, 70, 5, ai=True),
           member(11, 'Zoom', 68, 68, 5, ai=True),
           member(12, 'Bingo', 66, 66, 5, ai=True)],
          purpose='Farming', gagTrack='Throw', minLaff=60),
    group(44, 13, 'Street Cog Battle', 'Cog Invasion', 'Lawbot',
          [member(13, 'Cool Miss Nutty', 34, 21, 3, leader=True)],
          purpose='Training', gagTrack='Sound'),
    group(45, 14, 'Cog Boss', 'CFO', GroupFinderGlobals.ANY_COG_TYPE,
          [member(14, 'Master Twinkletoes', 119, 119, 7, leader=True),
           member(15, 'Rocky', 110, 96, 7)],
          purpose='Questing', gagTrack='Drop', minLaff=100),
    group(46, 16, 'ToonTask Help', 'Current ToonTask', GroupFinderGlobals.ANY_COG_TYPE,
          [member(16, 'Wacky Waddlewhiskers', 41, 41, 3, leader=True)]),
    group(47, 17, 'Gag Training', 'Cog Facility', GroupFinderGlobals.ANY_COG_TYPE,
          [member(17, 'Sparkle', 55, 55, 4, leader=True),
           member(18, 'Pip', 52, 52, 4, ai=True)],
          purpose='Training', gagTrack='Toon-Up'),
]


def manyGroups():
    """Enough listings to fill several pages of every category.

    Sized to what a fully staffed district actually advertises: Cog HQ crews
    hold listings open on every facility objective at once, which is exactly
    the case the single-page layout could not show.
    """
    groups = list(OTHER_GROUPS)
    nextId = 100
    catalogue = [
        ('Cog Building', ('1 Story', '2 Stories', '3 Stories', '4 Stories',
                          '5 Stories'), 'Sellbot'),
        ('Sellbot Factory', ('Short Route', 'Medium Route', 'Long Route'),
         GroupFinderGlobals.ANY_COG_TYPE),
        ('Cashbot Mint', ('Coin Mint', 'Dollar Mint', 'Bullion Mint'),
         GroupFinderGlobals.ANY_COG_TYPE),
        ('Lawbot Office', ('Office A', 'Office B', 'Office C', 'Office D'),
         GroupFinderGlobals.ANY_COG_TYPE),
        ('Bossbot Country Club', ('Front Three', 'Middle Six', 'Back Nine'),
         GroupFinderGlobals.ANY_COG_TYPE),
        ('Cog Boss', ('VP', 'CFO', 'CJ', 'CEO'),
         GroupFinderGlobals.ANY_COG_TYPE),
    ]
    names = ['Bumbly Fiddlesticks', 'Captain Tootstuffer', 'Miss Waddlepop',
             'Doctor Zippersnap', 'Lord Twinkleflip']
    for activity, objectives, cogType in catalogue:
        for objective in objectives:
            for copyIndex in range(2):
                nextId += 1
                leaderName = names[nextId % len(names)]
                groups.append(group(
                    nextId, nextId, activity, objective, cogType,
                    [member(nextId, leaderName, 90, 90, 6, leader=True)] +
                    [member(nextId * 10 + i, 'Helper %s' % i, 80, 80, 5,
                            ai=True)
                     for i in range(copyIndex + 1)]))
    return groups


def snapshot(groups, ownGroup=None):
    return {
        'type': 'snapshot',
        'groups': list(groups),
        'ownGroupId': int(ownGroup['id']) if ownGroup else 0,
        'ownGroup': ownGroup,
        'serverTime': 0,
    }


def makeBook():
    """The book paper the page is drawn on, at its real scale/position."""
    bookModel = base.loader.loadModel('phase_3.5/models/gui/stickerbook_gui')
    book = DirectFrame(parent=base.aspect2d, relief=None,
                       image=bookModel.find('**/big_book'),
                       image_scale=ShtikerBook.ShtikerBook.StickerBookImageScale,
                       image_pos=ShtikerBook.ShtikerBook.StickerBookImagePos,
                       sortOrder=DGG.BACKGROUND_SORT_INDEX)
    book.setPos(0, 0, 0.1)
    bookModel.removeNode()
    return book


def renderPage(view, out):
    book = makeBook()
    page = GroupFinderPage.GroupFinderPage()
    page.reparentTo(book)
    page.load()

    if view == 'empty':
        state = snapshot([])
    elif view in ('members', 'settings'):
        state = snapshot(OTHER_GROUPS + [OWN_GROUP], OWN_GROUP)
    elif view.startswith('many'):
        state = snapshot(manyGroups())
    else:
        state = snapshot(OTHER_GROUPS)
    page.enter()
    messenger.send('groupFinderUpdate', [state])
    if view.startswith('many'):
        # 'many' is page one; 'many2'/'many3' step the pager, so the shots
        # show that a mid-list page still opens on a section heading.
        for unused in range(int(view[4:] or 1) - 1):
            page._GroupFinderPage__changePage(1)

    if view == 'create':
        page._GroupFinderPage__setRightMode('create')
    elif view == 'settings':
        page._GroupFinderPage__setRightMode('settings')
    elif view == 'building':
        # Create form with a building activity selected, so the Cog type row is
        # visible next to the plain form.
        page._GroupFinderPage__setRightMode('create')
        page.formValues['activity'] = 'Cog Building'
        page._GroupFinderPage__renderRight()

    shoot(out)
    page.exit()
    page.unload()
    page.destroy()
    book.destroy()


def renderPanel(view, out):
    from toontown.groupfinder import GroupFinderPanel
    panel = GroupFinderPanel.GroupFinderPanel()
    state = snapshot([OWN_GROUP],
                     OWN_GROUP if view == 'leader' else JOINED_GROUP)
    messenger.send('groupFinderUpdate', [state])
    messenger.send('groupFinderNotice',
                   [{'code': 'joined', 'text': ''}] if view == 'member'
                   else [{'code': 'startWaiting', 'text': ''}])
    shoot(out)
    panel.cleanup()


def checkPagination():
    """Assert the list invariants a screenshot cannot prove on its own.

    Runs here rather than in tools/test_group_finder.py because the page is
    DirectGui and needs a real graphics context to exist at all.
    """
    page = GroupFinderPage.GroupFinderPage()
    page.load()
    paginate = page._GroupFinderPage__paginate
    order = page._GroupFinderPage__listOrder
    sectionInfo = page._GroupFinderPage__sectionInfo
    available = page.LIST_TOP_Z - page.LIST_BOTTOM_Z
    failures = []

    def check(label, condition, detail=''):
        print('  [%s] %s%s' % ('ok  ' if condition else 'FAIL', label,
                               ('  -- %s' % detail) if detail else ''))
        if not condition:
            failures.append(label)

    for label, groups in (('one section', OTHER_GROUPS[:1]),
                          ('a mixed handful', OTHER_GROUPS),
                          ('a full district', manyGroups())):
        ordered = sorted(groups, key=order)
        pages = paginate(ordered)
        seen = []
        overflow = []
        badStart = []
        for index, entries in enumerate(pages):
            if entries and entries[0][0] != 'category':
                badStart.append(index + 1)
            used = 0.0
            for kind, value in entries:
                used += (page.CATEGORY_HEIGHT if kind == 'category'
                         else page.ROW_HEIGHT)
                if kind == 'group':
                    seen.append(int(value.get('id', 0)))
            if len(pages) > 1 and used > available + 1e-6:
                overflow.append((index + 1, round(used, 4)))
        expected = [int(g.get('id', 0)) for g in ordered]
        check('%s: every listing appears exactly once' % label,
              seen == expected, '%s of %s' % (len(seen), len(expected)))
        check('%s: every page opens on a section heading' % label,
              not badStart, 'pages %s do not' % badStart)
        check('%s: no page overflows the board' % label,
              not overflow, '%s (limit %.3f)' % (overflow, available))
        appeared = []
        for entries in pages:
            for kind, value in entries:
                # A section repeated at the top of a continuation page is not
                # a new section, so only first appearances count.
                if kind == 'category' and value[0] not in appeared:
                    appeared.append(value[0])
        expectedOrder = []
        for groupData in ordered:
            section = sectionInfo(groupData)[0]
            if section not in expectedOrder:
                expectedOrder.append(section)
        check('%s: sections stay in their fixed order' % label,
              appeared == expectedOrder, '%s vs %s' % (appeared, expectedOrder))

    page.unload()
    page.destroy()
    if failures:
        print('\n%s pagination check(s) FAILED' % len(failures))
        return 1
    print('\nAll pagination checks passed.')
    return 0


def shoot(out):
    for unused in range(3):
        base.graphicsEngine.renderFrame()
    base.win.saveScreenshot(Filename.fromOsSpecific(out))
    print('wrote %s' % out)


PAGE_VIEWS = ('browse', 'create', 'building', 'members', 'settings', 'empty',
              'many', 'many2', 'many3')
PANEL_VIEWS = ('leader', 'member')

if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'check':
        sys.exit(checkPagination())
    views = [sys.argv[1]] if len(sys.argv) > 1 else list(PAGE_VIEWS + PANEL_VIEWS)
    explicitOut = sys.argv[2] if len(sys.argv) > 2 else None
    for name in views:
        out = explicitOut or 'group_finder_%s.png' % name
        if name in PANEL_VIEWS:
            renderPanel(name, out)
        else:
            renderPage(name, out)
