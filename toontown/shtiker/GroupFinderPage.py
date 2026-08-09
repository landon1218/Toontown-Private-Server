"""Sticker Book page for the district-wide, server-authoritative Group Finder.

Layout notes: this page lives inside the Shticker book, so its coordinate space
is the book's -- roughly x in [-0.95, 0.95] and z in [-0.70, 0.70] with the book
art's binding and edges eating the margins.  Everything is placed off the
constants in the "Layout" block below rather than off hand-tuned literals, so a
row can be added or removed without re-deriving the whole column.  The stock
pages (ShardPage, OptionsPage) draw straight onto the book paper; this one does
the same instead of covering it with opaque panels.

The listing column is a *paged* list, not a scrolled one. Listings are filed
under the sections in ``GroupFinderGlobals.CATEGORIES``; Cog Buildings are
sub-filed by playground so a district-wide coverage cast remains scannable.
Each page is packed by height until the next row will not fit, and a page that
opens in the middle of a section repeats that section's heading. Page arrows
appear only when there is more than one page. A district with Cog HQ crews
running every facility advertises far more than one screen of groups at once,
which is what the old six-row scrolling window could not show.

``tools/render_group_finder.py`` renders this page offscreen from the real class,
so the layout can be checked without launching the client; the same tool run as
``ppython tools/render_group_finder.py check`` asserts the paging invariants
(nothing lost, nothing duplicated, no page overflowing the board).
"""

from direct.gui.DirectGui import *
from panda3d.core import TextNode, Vec4

from otp.otpbase import OTPGlobals
from toontown.groupfinder import GroupFinderGlobals
from toontown.groupfinder import GroupFinderProtocol
from toontown.shtiker import ShtikerPage


class GroupFinderPage(ShtikerPage.ShtikerPage):
    # ------------------------------------------------------------------
    # Palette.  Warm paper neutrals for body text, and a bright Toontown
    # primary per section so the list reads as a set of coloured tabs rather
    # than a spreadsheet.  Saturated colour is otherwise reserved for state
    # (selected, yours, full, warnings).
    TEXT_COLOR = Vec4(0.10, 0.09, 0.06, 1.0)
    MUTED_COLOR = Vec4(0.38, 0.35, 0.30, 1.0)
    ACCENT_COLOR = Vec4(0.11, 0.30, 0.52, 1.0)
    GOOD_COLOR = Vec4(0.05, 0.43, 0.13, 1.0)
    WARN_COLOR = Vec4(0.62, 0.12, 0.08, 1.0)

    ROW_COLOR = Vec4(1.00, 0.99, 0.94, 1.0)
    ROW_FULL_COLOR = Vec4(0.89, 0.87, 0.82, 1.0)
    ROW_SELECTED_COLOR = Vec4(0.58, 0.80, 1.00, 1.0)
    ROW_OWN_COLOR = Vec4(0.68, 0.93, 0.66, 1.0)
    LIST_FRAME_COLOR = Vec4(0.95, 0.92, 0.82, 1.0)
    LIST_SHADOW_COLOR = Vec4(0.55, 0.50, 0.40, 0.45)
    RULE_COLOR = Vec4(0.60, 0.56, 0.47, 1.0)

    # One bright Toontown primary per section, plus the Shticker Book's own
    # tab icon for it.  Reusing the book's art is what makes the sections look
    # like they were always part of the book.
    CATEGORY_STYLE = {
        'Cog Buildings': (Vec4(0.96, 0.62, 0.24, 1.0), 'COG_building'),
        'Cog HQ Complexes': (Vec4(0.55, 0.52, 0.86, 1.0), 'factoryIcon2'),
        'Cog Bosses': (Vec4(0.90, 0.38, 0.36, 1.0), 'BossHead3Icon'),
        'Streets & ToonTasks': (Vec4(0.44, 0.76, 0.40, 1.0), 'questCard'),
        'Anything Else': (Vec4(0.96, 0.83, 0.34, 1.0), 'paper_note'),
    }
    CATEGORY_FALLBACK = (Vec4(0.80, 0.78, 0.70, 1.0), '')

    # ------------------------------------------------------------------
    # Layout
    TITLE_Z = 0.605
    STATUS_Z = 0.523
    HEADER_Z = 0.435
    ACTION_Z = -0.555

    LIST_X = -0.505
    LIST_HALF_WIDTH = 0.345
    ROW_HALF_WIDTH = 0.322
    ROW_HALF_HEIGHT = 0.044

    # The list is packed by height rather than by a fixed row count, because a
    # section heading is much shorter than a listing row.  Everything between
    # LIST_TOP_Z and LIST_BOTTOM_Z belongs to the board.
    LIST_TOP_Z = 0.372
    LIST_BOTTOM_Z = -0.404
    ROW_HEIGHT = 0.090
    CATEGORY_HEIGHT = 0.054
    CATEGORY_HALF_HEIGHT = 0.022
    LIST_PAD = 0.018

    PAGER_Z = -0.468

    RIGHT_X = 0.385
    RIGHT_LEFT_EDGE = -0.075
    RIGHT_RIGHT_EDGE = 0.855
    SPLIT_X = -0.118
    MEMBER_PITCH = 0.090

    # Form geometry.  Labels are right-aligned into the gutter, controls all
    # start at one x and are all one width, which is what makes the column
    # read as a form rather than as a pile of dropdowns.
    FORM_LABEL_X = 0.155
    FORM_CONTROL_X = 0.205
    FORM_ROW_PITCH = 0.093
    MENU_SCALE = 0.044
    MENU_WIDTH = 9.7

    TITLE_SCALE = 0.105
    HEADING_SCALE = 0.058
    BODY_SCALE = 0.042
    SMALL_SCALE = 0.035
    TINY_SCALE = 0.030

    STATUS_HOLD = 8.0

    def __init__(self):
        ShtikerPage.ShtikerPage.__init__(self)
        self.snapshot = {'groups': [], 'ownGroupId': 0, 'ownGroup': None}
        self.groupsById = {}
        self.selectedGroupId = 0
        self.rightMode = 'browse'
        self.listButtons = []
        self.rightWidgets = []
        self.formMenus = {}
        self.formValues = {
            'activity': GroupFinderGlobals.ACTIVITIES[0],
            'objective': GroupFinderGlobals.objectivesFor(
                GroupFinderGlobals.ACTIVITIES[0])[0],
            'cogType': GroupFinderGlobals.ANY_COG_TYPE,
            'purpose': GroupFinderGlobals.PURPOSES[0],
            'gagTrack': GroupFinderGlobals.GAG_TRACKS[0],
            'minLaff': '0',
            'allowAI': True,
        }
        self.pageIndex = 0
        self.renderedSelection = 0
        self.bookGui = None
        self.gui = None
        self.buttonGui = None
        self.listBoard = None
        self.listShadow = None
        self.pagerWidgets = []
        self.title = None
        self.statusLabel = None
        self.listHeading = None
        self.listCountLabel = None
        self.columnRule = None
        self.refreshButton = None
        self.laffEntry = None
        self.aiCheck = None
        self.activityRenderTask = 'groupFinderActivityRender-%s' % id(self)
        self.statusClearTask = 'groupFinderStatusClear-%s' % id(self)
        self.noticeRefreshTask = 'groupFinderPageRefresh-%s' % id(self)

    # ------------------------------------------------------------------
    # Page lifecycle

    def load(self):
        self.title = DirectLabel(
            parent=self, relief=None, text=GroupFinderGlobals.PAGE_TITLE,
            text_font=OTPGlobals.getSignFont(),
            text_scale=self.TITLE_SCALE, text_fg=self.TEXT_COLOR,
            pos=(0, 0, self.TITLE_Z))
        self.statusLabel = DirectLabel(
            parent=self, relief=None, text='', textMayChange=1,
            text_scale=self.SMALL_SCALE, text_fg=self.MUTED_COLOR,
            text_wordwrap=44, pos=(0, 0, self.STATUS_Z))

        self.bookGui = loader.loadModel('phase_3.5/models/gui/stickerbook_gui')
        # The friends list is where the only proper left/right arrows in the
        # GUI phases live; the book's own page arrows are curled paper corners
        # and read as torn edges at this size.
        self.gui = loader.loadModel('phase_3.5/models/gui/friendslist_gui')
        self.buttonGui = loader.loadModel('phase_3/models/gui/quit_button')

        self.listHeading = DirectLabel(
            parent=self, relief=None, text='Find a Group',
            text_font=OTPGlobals.getSignFont(),
            text_scale=self.HEADING_SCALE, text_fg=self.TEXT_COLOR,
            text_align=TextNode.ALeft,
            pos=(self.LIST_X - self.LIST_HALF_WIDTH, 0, self.HEADER_Z))
        self.listCountLabel = DirectLabel(
            parent=self, relief=None, text='', textMayChange=1,
            text_scale=self.TINY_SCALE, text_fg=self.MUTED_COLOR,
            text_align=TextNode.ARight,
            pos=(self.LIST_X + self.LIST_HALF_WIDTH, 0, self.HEADER_Z + 0.012))

        # A soft drop shadow under the board is the cheapest way to make the
        # list read as a card sitting on the paper rather than a hole cut in
        # it.  Both frames are placed once and only their contents change.
        top = self.LIST_TOP_Z + self.LIST_PAD
        bottom = self.LIST_BOTTOM_Z - self.LIST_PAD
        centre = (top + bottom) / 2.0
        self.listShadow = DirectFrame(
            parent=self, relief=DGG.FLAT, frameColor=self.LIST_SHADOW_COLOR,
            frameSize=(-self.LIST_HALF_WIDTH, self.LIST_HALF_WIDTH,
                       bottom - centre, top - centre),
            pos=(self.LIST_X + 0.009, 0, centre - 0.011))
        self.listBoard = DirectFrame(
            parent=self, relief=DGG.RIDGE, frameColor=self.LIST_FRAME_COLOR,
            borderWidth=(0.010, 0.010),
            frameSize=(-self.LIST_HALF_WIDTH, self.LIST_HALF_WIDTH,
                       bottom - centre, top - centre),
            pos=(self.LIST_X, 0, centre))

        # One hairline between the two columns replaces the pair of opaque
        # panels this page used to paint over the book paper.
        self.columnRule = DirectFrame(
            parent=self, relief=DGG.FLAT, frameColor=self.RULE_COLOR,
            frameSize=(-0.0025, 0.0025, -0.53, 0.50),
            pos=(self.SPLIT_X, 0, -0.03))

        self.refreshButton = self.__makeButton(
            'Refresh', (self.LIST_X, 0, self.ACTION_Z), self.__refresh,
            imageScale=(0.74, 1, 0.50), textScale=0.040)

        self.__rebuildList()
        self.__renderRight()

    def unload(self):
        for taskName in (self.activityRenderTask, self.statusClearTask,
                         self.noticeRefreshTask):
            taskMgr.remove(taskName)
        self.__destroyList()
        self.__clearRight()
        for name in ('title', 'statusLabel', 'listHeading',
                     'listCountLabel', 'columnRule', 'refreshButton',
                     'listBoard', 'listShadow'):
            widget = getattr(self, name, None)
            if widget:
                widget.destroy()
                setattr(self, name, None)
        for name in ('bookGui', 'gui', 'buttonGui'):
            model = getattr(self, name, None)
            if model:
                model.removeNode()
                setattr(self, name, None)
        ShtikerPage.ShtikerPage.unload(self)

    def enter(self):
        self.accept('groupFinderUpdate', self.__handleSnapshot)
        self.accept('groupFinderNotice', self.__handleNotice)
        cached = getattr(base.localAvatar, 'groupFinderState', None)
        if isinstance(cached, dict):
            self.__handleSnapshot(cached)
        GroupFinderProtocol.sendRequest('subscribe')
        GroupFinderProtocol.sendRequest('refresh')
        ShtikerPage.ShtikerPage.enter(self)

    def exit(self):
        taskMgr.remove(self.activityRenderTask)
        self.__captureForm()
        self.ignore('groupFinderUpdate')
        self.ignore('groupFinderNotice')
        ShtikerPage.ShtikerPage.exit(self)

    # ------------------------------------------------------------------
    # Snapshot/list handling

    def __handleSnapshot(self, snapshot):
        if not isinstance(snapshot, dict):
            return
        self.snapshot = snapshot
        groups = snapshot.get('groups', [])
        if not isinstance(groups, list):
            groups = []
        self.groupsById = {}
        for group in groups:
            if not isinstance(group, dict):
                continue
            try:
                groupId = int(group.get('id', 0))
            except (TypeError, ValueError):
                continue
            if groupId:
                self.groupsById[groupId] = group
        ownGroup = snapshot.get('ownGroup')
        if isinstance(ownGroup, dict):
            try:
                ownGroupId = int(ownGroup.get('id', 0))
            except (TypeError, ValueError):
                ownGroupId = 0
            if ownGroupId:
                self.groupsById[ownGroupId] = ownGroup

        ownId = self.__ownGroupId()
        if ownId:
            self.selectedGroupId = ownId
            if self.rightMode not in ('members', 'settings'):
                self.rightMode = 'members'
        else:
            if self.rightMode in ('members', 'settings'):
                self.rightMode = 'browse'
            if self.selectedGroupId not in self.groupsById:
                self.selectedGroupId = 0
        self.__rebuildList()
        self.__renderRight()

    def __handleNotice(self, payload):
        if not isinstance(payload, dict):
            return
        code = str(payload.get('code', ''))
        text = payload.get('text') or GroupFinderGlobals.NOTICE_MESSAGES.get(
            code, '')
        color = (self.WARN_COLOR if code in GroupFinderGlobals.WARNING_NOTICES
                 else self.GOOD_COLOR)
        self.__setStatus(str(text), color)
        if code in ('created', 'joined'):
            self.rightMode = 'members'
            taskMgr.remove(self.noticeRefreshTask)
            taskMgr.doMethodLater(0.25, self.__refreshAfterNotice,
                                  self.noticeRefreshTask)

    def __refreshAfterNotice(self, task):
        GroupFinderProtocol.sendRequest('refresh')
        return task.done

    def __ownGroupId(self):
        try:
            return int(self.snapshot.get('ownGroupId', 0) or 0)
        except (TypeError, ValueError):
            return 0

    def __ownGroup(self):
        ownGroup = self.snapshot.get('ownGroup')
        if isinstance(ownGroup, dict):
            return ownGroup
        return self.groupsById.get(self.__ownGroupId())

    def __selectGroup(self, groupId):
        messenger.send('wakeup')
        self.__captureForm()
        self.selectedGroupId = int(groupId)
        self.rightMode = 'browse'
        self.__rebuildList()
        self.__renderRight()

    def __destroyList(self):
        for item in self.listButtons + self.pagerWidgets:
            try:
                item.destroy()
            except Exception:
                pass
        self.listButtons = []
        self.pagerWidgets = []

    def __listOrder(self, group):
        """Sections in order, then your group, joinable, type, and goal."""
        ownId = self.__ownGroupId()
        groupId = int(group.get('id', 0) or 0)
        full = (int(group.get('size', 0) or 0) >=
                int(group.get('maxSize', GroupFinderGlobals.MAX_GROUP_SIZE) or
                    GroupFinderGlobals.MAX_GROUP_SIZE))
        category = GroupFinderGlobals.categoryFor(group.get('activity', ''))
        section, unusedStyle = self.__sectionInfo(group)
        return (GroupFinderGlobals.categoryRank(category), section,
                0 if ownId and groupId == ownId else 1,
                1 if full else 0,
                GroupFinderGlobals.activityLabel(group),
                GroupFinderGlobals.objectiveLabel(group),
                groupId)

    def __sectionInfo(self, group):
        """Visible section name and the base category supplying its style."""
        category = GroupFinderGlobals.categoryFor(group.get('activity', ''))
        if category == 'Cog Buildings':
            playground = str(group.get('playgroundName', '') or '')
            if playground:
                return '%s Buildings' % playground, category
        return category, category

    def __paginate(self, groups):
        """Split the sorted groups into pages of ``('category'|'group', v)``.

        Two rules beyond "fill until it does not fit".  A section heading is
        never stranded as the last row of a page, and a page that opens in the
        middle of a section repeats that section's heading -- otherwise every
        page after the first is exactly the uncategorised list this replaced.
        """
        available = self.LIST_TOP_Z - self.LIST_BOTTOM_Z
        counts = {}
        for group in groups:
            section, unusedStyle = self.__sectionInfo(group)
            counts[section] = counts.get(section, 0) + 1

        pages = []
        page = []
        used = 0.0
        current = None
        for group in groups:
            section, style = self.__sectionInfo(group)

            def batch(openSection):
                if section == openSection:
                    return [('group', group)], self.ROW_HEIGHT
                return ([('category', (section, counts[section], style)),
                         ('group', group)],
                        self.CATEGORY_HEIGHT + self.ROW_HEIGHT)

            entries, height = batch(current)
            if page and used + height > available:
                pages.append(page)
                page = []
                used = 0.0
                current = None
                # The heading has to come back at the top of the new page.
                entries, height = batch(current)
            page.extend(entries)
            used += height
            current = section
        if page:
            pages.append(page)
        return pages or [[]]

    def __pageContaining(self, pages, groupId):
        for index, page in enumerate(pages):
            for kind, value in page:
                if kind == 'group' and int(value.get('id', 0) or 0) == groupId:
                    return index
        return None

    def __rebuildList(self):
        self.__destroyList()
        groups = sorted(self.groupsById.values(), key=self.__listOrder)
        if self.listCountLabel:
            self.listCountLabel['text'] = (
                '%s open' % len(groups) if len(groups) != 1
                else '1 open')

        # A selection is what the right column renders from, so make sure one
        # exists whenever the list is non-empty -- otherwise the page claims
        # there are no groups while six of them sit in the list.
        if groups and self.selectedGroupId not in self.groupsById:
            self.selectedGroupId = int(groups[0].get('id', 0) or 0)

        if not groups:
            self.pageIndex = 0
            self.listButtons.append(DirectLabel(
                parent=self, relief=None,
                text='No open groups.\n\nCreate the first one!',
                text_scale=self.BODY_SCALE, text_fg=self.MUTED_COLOR,
                text_wordwrap=15,
                pos=(self.LIST_X, 0, (self.LIST_TOP_Z + self.LIST_BOTTOM_Z) / 2.0)))
            return

        pages = self.__paginate(groups)
        # Turn to the page holding a *newly* selected group -- creating your
        # own group, or a snapshot moving the selection -- but never fight the
        # reader who just pressed an arrow, and never yank the page out from
        # under them on an ordinary refresh.
        if self.selectedGroupId != self.renderedSelection:
            selectedPage = self.__pageContaining(pages, self.selectedGroupId)
            if selectedPage is not None:
                self.pageIndex = selectedPage
        self.renderedSelection = self.selectedGroupId
        self.pageIndex = max(0, min(self.pageIndex, len(pages) - 1))

        z = self.LIST_TOP_Z
        for kind, value in pages[self.pageIndex]:
            if kind == 'category':
                name, count, style = value
                self.listButtons.append(self.__makeCategoryHeader(
                    name, count, z - self.CATEGORY_HALF_HEIGHT, style))
                z -= self.CATEGORY_HEIGHT
            else:
                self.listButtons.append(self.__makeListRow(
                    value, z - self.ROW_HALF_HEIGHT))
                z -= self.ROW_HEIGHT

        self.__makePager(len(pages))

    def __makePager(self, pageCount):
        """Page arrows under the board.  Absent entirely for a single page."""
        if pageCount <= 1:
            return
        arrows = (self.gui.find('**/Horiz_Arrow_UP'),
                  self.gui.find('**/Horiz_Arrow_DN'),
                  self.gui.find('**/Horiz_Arrow_Rllvr'),
                  self.gui.find('**/Horiz_Arrow_UP'))
        # Horiz_Arrow is authored about 0.08 across, so it needs a much larger
        # scale than the usual GUI geometry to reach a pressable size.
        back = DirectButton(
            parent=self, relief=None, image=arrows,
            scale=(-0.62, 0.62, 0.62),
            pos=(self.LIST_X - 0.208, 0, self.PAGER_Z),
            image3_color=Vec4(1, 1, 1, 0.25),
            command=self.__changePage, extraArgs=[-1])
        forward = DirectButton(
            parent=self, relief=None, image=arrows, scale=0.62,
            pos=(self.LIST_X + 0.208, 0, self.PAGER_Z),
            image3_color=Vec4(1, 1, 1, 0.25),
            command=self.__changePage, extraArgs=[1])
        back['state'] = (DGG.NORMAL if self.pageIndex > 0 else DGG.DISABLED)
        forward['state'] = (DGG.NORMAL if self.pageIndex < pageCount - 1
                            else DGG.DISABLED)
        label = DirectLabel(
            parent=self, relief=None,
            text='Page %s of %s' % (self.pageIndex + 1, pageCount),
            text_font=OTPGlobals.getSignFont(),
            text_scale=0.040, text_fg=self.TEXT_COLOR,
            pos=(self.LIST_X, 0, self.PAGER_Z - 0.013))
        self.pagerWidgets.extend((back, forward, label))

    def __changePage(self, delta):
        messenger.send('wakeup')
        self.pageIndex = max(0, self.pageIndex + int(delta))
        self.__rebuildList()

    def __makeCategoryHeader(self, name, count, z, style=None):
        color, iconName = self.CATEGORY_STYLE.get(
            style or name, self.CATEGORY_FALLBACK)
        header = DirectFrame(
            parent=self, relief=DGG.RAISED, frameColor=color,
            frameSize=(-self.ROW_HALF_WIDTH, self.ROW_HALF_WIDTH,
                       -self.CATEGORY_HALF_HEIGHT, self.CATEGORY_HALF_HEIGHT),
            borderWidth=(0.006, 0.006), pos=(self.LIST_X, 0, z))
        textX = -self.ROW_HALF_WIDTH + 0.026
        icon = self.bookGui.find('**/%s' % iconName) if iconName else None
        if icon and not icon.isEmpty():
            # The book's own tab icons are authored at wildly different sizes,
            # so each one is fitted to the strip height instead of trusted.
            holder = DirectFrame(parent=header, relief=None,
                                 pos=(textX + 0.018, 0, 0.001))
            art = icon.copyTo(holder)
            low, high = art.getTightBounds()
            span = max(high[0] - low[0], high[2] - low[2], 0.001)
            fit = 0.034 / span
            art.setScale(fit)
            art.setPos(-(low[0] + high[0]) / 2.0 * fit, 0,
                       -(low[2] + high[2]) / 2.0 * fit)
            textX += 0.044
        DirectLabel(
            parent=header, relief=None, text=name.upper(),
            text_font=OTPGlobals.getSignFont(),
            text_scale=0.030, text_align=TextNode.ALeft,
            text_fg=Vec4(0.14, 0.11, 0.05, 1.0),
            pos=(textX, 0, -0.010))
        DirectLabel(
            parent=header, relief=None, text=str(count),
            text_font=OTPGlobals.getSignFont(),
            text_scale=0.028, text_align=TextNode.ARight,
            text_fg=Vec4(0.14, 0.11, 0.05, 1.0),
            pos=(self.ROW_HALF_WIDTH - 0.022, 0, -0.009))
        return header

    def __makeListRow(self, group, z):
        groupId = int(group.get('id', 0) or 0)
        maxSize = int(group.get('maxSize', GroupFinderGlobals.MAX_GROUP_SIZE) or
                      GroupFinderGlobals.MAX_GROUP_SIZE)
        size = int(group.get('size', 0) or 0)
        full = size >= maxSize
        own = bool(self.__ownGroupId()) and groupId == self.__ownGroupId()

        if groupId == self.selectedGroupId:
            color = self.ROW_SELECTED_COLOR
        elif own:
            color = self.ROW_OWN_COLOR
        elif full:
            color = self.ROW_FULL_COLOR
        else:
            color = self.ROW_COLOR

        # The selected row's right pane carries the full settings.  Keep the
        # compact list row to the goal and the place, which is what actually
        # tells the reader whether this is the group they want.
        detail = GroupFinderGlobals.objectiveLabel(group)
        # Building sections already name their playground, and this finder is
        # district-local. Keep rows to the street so long hood/district names
        # cannot run underneath the capacity badge or across the book binding.
        location = str(group.get('streetName', '') or
                       group.get('playgroundName', '') or
                       'Location unavailable')

        button = DirectButton(
            parent=self, relief=DGG.RAISED, frameColor=color,
            frameSize=(-self.ROW_HALF_WIDTH, self.ROW_HALF_WIDTH,
                       -self.ROW_HALF_HEIGHT, self.ROW_HALF_HEIGHT),
            borderWidth=(0.008, 0.008), pos=(self.LIST_X, 0, z),
            text=GroupFinderGlobals.activityLabel(group),
            text_scale=0.036, text_align=TextNode.ALeft,
            text_pos=(-self.ROW_HALF_WIDTH + 0.026, 0.012),
            text_fg=self.TEXT_COLOR,
            command=self.__selectGroup, extraArgs=[groupId])
        DirectLabel(
            parent=button, relief=None,
            text=('%s  -  %s' % (detail, location)) if detail else location,
            text_scale=0.027, text_align=TextNode.ALeft,
            text_fg=self.MUTED_COLOR,
            pos=(-self.ROW_HALF_WIDTH + 0.026, 0, -0.027))
        if own:
            tag, tagColor = 'YOURS', self.GOOD_COLOR
        elif full:
            tag, tagColor = 'FULL', self.WARN_COLOR
        else:
            tag, tagColor = '', self.ACCENT_COLOR
        DirectLabel(
            parent=button, relief=None,
            text='%s/%s%s' % (size, maxSize, '\n' + tag if tag else ''),
            text_scale=0.030, text_align=TextNode.ARight, text_fg=tagColor,
            pos=(self.ROW_HALF_WIDTH - 0.022, 0, 0.010))
        return button

    # ------------------------------------------------------------------
    # Right-side rendering

    def __clearRight(self):
        self.__captureForm()
        for widget in self.rightWidgets:
            try:
                widget.destroy()
            except Exception:
                pass
        self.rightWidgets = []
        self.formMenus = {}
        self.laffEntry = None
        self.aiCheck = None

    def __renderRight(self):
        self.__clearRight()
        ownGroup = self.__ownGroup()
        if ownGroup:
            if self.rightMode == 'settings' and self.__isLeader(ownGroup):
                self.__renderForm(editing=True)
            else:
                self.rightMode = 'members'
                self.__renderOwnGroup(ownGroup)
            return
        if self.rightMode == 'create':
            self.__renderForm(editing=False)
        else:
            self.__renderBrowse()

    def __renderTabs(self, active):
        browse = self.__makeButton(
            'Browse Groups', (0.155, 0, self.HEADER_Z + 0.012),
            self.__setRightMode, ['browse'],
            imageScale=(0.86, 1, 0.44), textScale=0.034)
        create = self.__makeButton(
            'Create Group', (0.615, 0, self.HEADER_Z + 0.012),
            self.__setRightMode, ['create'],
            imageScale=(0.86, 1, 0.44), textScale=0.034)
        browse['state'] = DGG.DISABLED if active == 'browse' else DGG.NORMAL
        create['state'] = DGG.DISABLED if active == 'create' else DGG.NORMAL
        self.rightWidgets.extend((browse, create))

    def __setRightMode(self, mode):
        messenger.send('wakeup')
        self.__captureForm()
        if mode == 'settings':
            group = self.__ownGroup()
            if group:
                self.__loadFormFromGroup(group)
        self.rightMode = mode
        self.__renderRight()

    def __renderBrowse(self):
        self.__renderTabs('browse')
        group = self.groupsById.get(self.selectedGroupId)
        if not group:
            self.__label(
                'No groups are listed right now.\n\nCreate one, and other '
                'players (or available AI Toons) can join you.',
                (self.RIGHT_X, 0, 0.10), self.BODY_SCALE, wordwrap=21,
                color=self.MUTED_COLOR)
            return

        self.__label(GroupFinderGlobals.activityLabel(group),
                     (self.RIGHT_X, 0, 0.305), 0.062, wordwrap=17)
        self.__label(GroupFinderGlobals.objectiveLabel(group),
                     (self.RIGHT_X, 0, 0.243), self.BODY_SCALE,
                     color=self.MUTED_COLOR, wordwrap=22)
        self.__rule(0.198)

        z = 0.140
        for name, value in self.__detailRows(group):
            self.__infoRow(name, value, z)
            z -= 0.070

        self.__rule(z + 0.020)
        self.__label('Members  %s/%s' % (
                         group.get('size', 0),
                         group.get('maxSize', GroupFinderGlobals.MAX_GROUP_SIZE)),
                     (self.RIGHT_X, 0, z - 0.045), 0.044)
        names = []
        for member in group.get('members', []):
            name = str(member.get('name', 'Toon'))
            if member.get('leader'):
                name += ' (Leader)'
            elif member.get('ai'):
                name += ' (AI)'
            names.append(name)
        self.__label(', '.join(names) or 'No members yet',
                     (self.RIGHT_X, 0, z - 0.110), self.SMALL_SCALE,
                     color=self.MUTED_COLOR, wordwrap=25)

        full = (int(group.get('size', 0) or 0) >=
                int(group.get('maxSize', GroupFinderGlobals.MAX_GROUP_SIZE) or
                    GroupFinderGlobals.MAX_GROUP_SIZE))
        join = self.__makeButton(
            'Group Full' if full else 'Join Group',
            (self.RIGHT_X, 0, self.ACTION_Z), self.__joinSelected,
            imageScale=(0.98, 1, 0.54), textScale=0.042)
        join['state'] = DGG.DISABLED if full else DGG.NORMAL
        self.rightWidgets.append(join)

    def __detailRows(self, group):
        rows = [
            ('Leader', str(group.get('leaderName', 'Toon'))),
            ('Location', GroupFinderGlobals.areaLabel(group)),
        ]
        if GroupFinderGlobals.supportsCogType(group.get('activity', '')):
            rows.append(('Cog type',
                         str(group.get('cogType',
                                       GroupFinderGlobals.ANY_COG_TYPE))))
        rows.append(('Purpose', str(group.get('purpose', ''))))
        rows.append(('Gag focus', str(group.get('gagTrack', ''))))
        minLaff = int(group.get('minLaff', 0) or 0)
        requirement = ('%s Laff' % minLaff if minLaff else 'No Laff minimum')
        requirement += ('  |  AI allowed' if group.get('allowAI')
                        else '  |  Players only')
        rows.append(('Requirements', requirement))
        return rows

    def __renderOwnGroup(self, group):
        leader = self.__isLeader(group)
        heading = ('Your Group' if leader else
                   '%s\'s Group' % group.get('leaderName', 'Toon'))
        self.__label(heading, (self.RIGHT_X, 0, self.HEADER_Z), 0.062,
                     wordwrap=17)

        detail = GroupFinderGlobals.objectiveLabel(group)
        summary = GroupFinderGlobals.activityLabel(group)
        if detail:
            summary = '%s  -  %s' % (summary, detail)
        self.__label(summary, (self.RIGHT_X, 0, 0.362), self.SMALL_SCALE,
                     color=self.MUTED_COLOR, wordwrap=27)
        self.__label(GroupFinderGlobals.locationLabel(group),
                     (self.RIGHT_X, 0, 0.318), self.TINY_SCALE,
                     color=self.MUTED_COLOR, wordwrap=32)
        self.__label('Members  %s/%s' % (
                         group.get('size', 0),
                         group.get('maxSize', GroupFinderGlobals.MAX_GROUP_SIZE)),
                     (self.RIGHT_X, 0, 0.263), 0.046)

        z = 0.174
        members = list(group.get('members', []))[
            :GroupFinderGlobals.MAX_GROUP_SIZE]
        for index in range(GroupFinderGlobals.MAX_GROUP_SIZE):
            if index < len(members):
                self.__memberRow(members[index], z, leader)
            else:
                self.__label('Waiting for a Toon...',
                             (self.RIGHT_LEFT_EDGE + 0.03, 0, z),
                             self.SMALL_SCALE, align=TextNode.ALeft,
                             color=self.MUTED_COLOR)
            z -= self.MEMBER_PITCH

        self.__rule(z + 0.010)
        self.__label('%s  |  %s' % (group.get('purpose', ''),
                                    group.get('gagTrack', '')),
                     (self.RIGHT_X, 0, z - 0.045), self.SMALL_SCALE,
                     color=self.MUTED_COLOR, wordwrap=28)
        minLaff = int(group.get('minLaff', 0) or 0)
        self.__label('Minimum Laff: %s   |   AI Toons: %s' % (
                         minLaff if minLaff else 'None',
                         'Allowed' if group.get('allowAI') else 'Off'),
                     (self.RIGHT_X, 0, z - 0.100), self.TINY_SCALE,
                     color=self.MUTED_COLOR, wordwrap=32)

        if leader:
            self.__label(
                'Stand beside the activity elevator, then press Start. The '
                'group can answer No before gathering.',
                (self.RIGHT_X, 0, z - 0.170), self.TINY_SCALE,
                color=self.MUTED_COLOR, wordwrap=34)
            start = self.__makeButton(
                'Start', (0.115, 0, self.ACTION_Z), self.__start,
                imageScale=(0.60, 1, 0.50), textScale=0.038)
            start['state'] = (DGG.NORMAL if int(group.get('size', 0) or 0) > 1
                              else DGG.DISABLED)
            settings = self.__makeButton(
                'Edit', (0.385, 0, self.ACTION_Z),
                self.__setRightMode, ['settings'],
                imageScale=(0.60, 1, 0.50), textScale=0.038)
            disband = self.__makeButton(
                'Disband', (0.655, 0, self.ACTION_Z), self.__disband,
                imageScale=(0.60, 1, 0.50), textScale=0.034)
            self.rightWidgets.extend((start, settings, disband))
        else:
            self.__label(
                'Teleport to the leader, or wait for the leader to press '
                'Start.',
                (self.RIGHT_X, 0, z - 0.170), self.TINY_SCALE,
                color=self.MUTED_COLOR, wordwrap=34)
            teleport = self.__makeButton(
                'Teleport to Leader', (0.175, 0, self.ACTION_Z),
                self.__teleport, imageScale=(0.90, 1, 0.50), textScale=0.035)
            leave = self.__makeButton(
                'Leave Group', (0.625, 0, self.ACTION_Z), self.__leave,
                imageScale=(0.78, 1, 0.50), textScale=0.036)
            self.rightWidgets.extend((teleport, leave))

    def __memberRow(self, member, z, viewerIsLeader):
        role = ('Leader' if member.get('leader')
                else ('AI Toon' if member.get('ai') else 'Member'))
        self.__label(str(member.get('name', 'Toon')),
                     (self.RIGHT_LEFT_EDGE + 0.03, 0, z), self.SMALL_SCALE,
                     align=TextNode.ALeft, wordwrap=16,
                     color=self.ACCENT_COLOR if member.get('leader')
                     else self.TEXT_COLOR)
        self.__label('%s/%s Laff  |  Gag Lv %s  |  %s' % (
                         member.get('currentLaff', member.get('laff', 0)),
                         member.get('laff', 0),
                         member.get('gagLevel', 0), role),
                     (self.RIGHT_LEFT_EDGE + 0.03, 0, z - 0.038),
                     self.TINY_SCALE, align=TextNode.ALeft,
                     color=self.MUTED_COLOR)
        if viewerIsLeader and not member.get('leader'):
            kick = self.__makeButton(
                'Remove', (self.RIGHT_RIGHT_EDGE - 0.075, 0, z - 0.016),
                self.__kick, [int(member.get('id', 0) or 0)],
                imageScale=(0.54, 1, 0.35), textScale=0.029)
            self.rightWidgets.append(kick)

    # ------------------------------------------------------------------
    # Create/edit form

    def __loadFormFromGroup(self, group):
        activity = group.get('activity', GroupFinderGlobals.ACTIVITIES[0])
        self.formValues = {
            'activity': activity,
            'objective': group.get('objective', ''),
            'cogType': group.get('cogType', GroupFinderGlobals.ANY_COG_TYPE),
            'purpose': group.get('purpose', GroupFinderGlobals.PURPOSES[0]),
            'gagTrack': group.get('gagTrack', GroupFinderGlobals.GAG_TRACKS[0]),
            'minLaff': str(group.get('minLaff', 0)),
            'allowAI': bool(group.get('allowAI', True)),
        }

    def __formRows(self):
        """Rows the form shows for the currently selected activity.

        The Cog type row only exists for the activities that advertise a
        department, which is why the rows are laid out from this list rather
        than from fixed z values.
        """
        activity = self.formValues['activity']
        rows = [
            ('Activity', 'activity', GroupFinderGlobals.ACTIVITIES),
            ('Goal', 'objective', GroupFinderGlobals.objectivesFor(activity)),
        ]
        if GroupFinderGlobals.supportsCogType(activity):
            rows.append(('Cog type', 'cogType', GroupFinderGlobals.COG_TYPES))
        rows.extend((
            ('Purpose', 'purpose', GroupFinderGlobals.PURPOSES),
            ('Gag focus', 'gagTrack', GroupFinderGlobals.GAG_TRACKS),
        ))
        return rows

    def __renderForm(self, editing):
        if editing:
            self.__label('Edit Group Listing',
                         (self.RIGHT_X, 0, self.HEADER_Z), 0.058)
            top = 0.330
        else:
            self.__renderTabs('create')
            self.__label('Create a Group', (self.RIGHT_X, 0, 0.352), 0.058)
            top = 0.268

        submit = self.__updateForm if editing else self.__submitForm

        z = top
        for label, field, items in self.__formRows():
            if items and self.formValues.get(field) not in items:
                self.formValues[field] = items[0]
            self.__formLabel(label, z)
            self.formMenus[field] = self.__makeMenu(
                items, self.formValues[field],
                (self.FORM_CONTROL_X, 0, z - 0.004), field)
            z -= self.FORM_ROW_PITCH

        self.__formLabel('Minimum Laff', z)
        self.laffEntry = DirectEntry(
            parent=self, relief=DGG.SUNKEN, scale=0.044,
            pos=(self.FORM_CONTROL_X, 0, z - 0.014), width=5.0, numLines=1,
            initialText=str(self.formValues['minLaff']),
            frameColor=(1.0, 1.0, 0.88, 1.0),
            borderWidth=(0.08, 0.08), cursorKeys=1,
            text_align=TextNode.ALeft, focus=0, command=submit)
        self.rightWidgets.append(self.laffEntry)
        self.__label('0 - %s' % GroupFinderGlobals.MAX_MIN_LAFF,
                     (self.FORM_CONTROL_X + 0.245, 0, z), self.TINY_SCALE,
                     align=TextNode.ALeft, color=self.MUTED_COLOR)
        z -= self.FORM_ROW_PITCH

        self.aiCheck = DirectCheckButton(
            parent=self, relief=None, scale=0.050,
            pos=(self.RIGHT_LEFT_EDGE + 0.08, 0, z - 0.010),
            text='Let available AI Toons fill empty spots',
            text_align=TextNode.ALeft, text_pos=(1.0, 0),
            text_scale=0.72, text_fg=self.TEXT_COLOR,
            boxRelief=DGG.SUNKEN, boxBorder=0.06,
            indicator_frameColor=(1.0, 1.0, 0.88, 1.0),
            indicator_text_fg=(0.06, 0.42, 0.12, 1.0),
            indicatorValue=1 if self.formValues['allowAI'] else 0,
            command=self.__aiChanged)
        self.aiCheck.setIndicatorValue()
        self.rightWidgets.append(self.aiCheck)

        if editing:
            back = self.__makeButton(
                'Back', (0.155, 0, self.ACTION_Z),
                self.__setRightMode, ['members'],
                imageScale=(0.62, 1, 0.50), textScale=0.038)
            save = self.__makeButton(
                'Save Changes', (0.585, 0, self.ACTION_Z), self.__updateForm,
                imageScale=(0.92, 1, 0.52), textScale=0.038)
            self.rightWidgets.extend((back, save))
        else:
            create = self.__makeButton(
                'Create Group', (self.RIGHT_X, 0, self.ACTION_Z),
                self.__submitForm,
                imageScale=(0.98, 1, 0.54), textScale=0.042)
            self.rightWidgets.append(create)

    def __formLabel(self, text, z):
        self.__label(text, (self.FORM_LABEL_X, 0, z), self.SMALL_SCALE,
                     align=TextNode.ARight, color=self.MUTED_COLOR)

    def __makeMenu(self, items, selected, pos, field):
        items = list(items)
        try:
            initial = items.index(selected)
        except ValueError:
            initial = 0
        # An explicit frameSize makes every dropdown one width and lets
        # DirectOptionMenu put its own marker just past the right edge; the
        # popupMarker_pos this used to pass landed the arrow on top of the
        # text instead.
        menu = DirectOptionMenu(
            parent=self, relief=DGG.RAISED, items=items,
            initialitem=initial, scale=self.MENU_SCALE, pos=pos,
            frameSize=(-0.25, self.MENU_WIDTH, -0.30, 0.94),
            frameColor=(0.99, 0.97, 0.89, 1.0),
            borderWidth=(0.06, 0.06),
            text_scale=0.70, text_align=TextNode.ALeft,
            text_fg=self.TEXT_COLOR, textMayChange=1,
            # The stock marker is a 0.4 x 0.16 sliver that reads as a stray
            # dash; square it off so the control looks like a dropdown.
            popupMarker_relief=DGG.RAISED,
            popupMarker_frameSize=(-0.5, 0.5, -0.5, 0.5),
            popupMarker_frameColor=(0.82, 0.78, 0.64, 1.0),
            popupMarker_borderWidth=(0.09, 0.09),
            popupMarker_scale=0.80,
            popupMenu_relief=DGG.RAISED,
            item_text_scale=0.70, item_text_align=TextNode.ALeft,
            item_relief=DGG.FLAT, item_frameColor=(0.99, 0.97, 0.89, 1.0),
            highlightColor=(0.72, 0.86, 1.0, 1.0),
            command=self.__menuChanged, extraArgs=[field])
        self.rightWidgets.append(menu)
        return menu

    def __captureForm(self):
        for field, menu in self.formMenus.items():
            try:
                self.formValues[field] = menu.get()
            except Exception:
                pass
        if self.laffEntry:
            try:
                self.formValues['minLaff'] = self.laffEntry.get().strip()
            except Exception:
                pass
        if self.aiCheck:
            try:
                self.formValues['allowAI'] = bool(self.aiCheck['indicatorValue'])
            except Exception:
                pass

    def __menuChanged(self, value, field):
        self.formValues[field] = value
        if field != 'activity':
            return
        objectives = GroupFinderGlobals.objectivesFor(value)
        self.formValues['objective'] = objectives[0]
        if not GroupFinderGlobals.supportsCogType(value):
            self.formValues['cogType'] = GroupFinderGlobals.ANY_COG_TYPE

        # DirectOptionMenu invokes command before selectHighlightedIndex()
        # hides its popup.  Destroying/rebuilding the form here removes
        # popupMenu, then Panda tries to hide that empty NodePath and asserts.
        # Defer one task turn so the menu can finish its own cleanup first.
        taskMgr.remove(self.activityRenderTask)
        taskMgr.doMethodLater(0.0, self.__finishActivityChanged,
                              self.activityRenderTask)

    def __finishActivityChanged(self, task):
        if self.formMenus.get('activity') is not None:
            self.__renderRight()
        return task.done

    def __aiChanged(self, value):
        self.formValues['allowAI'] = bool(value)

    def __formPayload(self):
        self.__captureForm()
        try:
            minLaff = int(self.formValues.get('minLaff', '0') or 0)
        except (TypeError, ValueError):
            minLaff = 0
        minLaff = max(0, min(GroupFinderGlobals.MAX_MIN_LAFF, minLaff))
        self.formValues['minLaff'] = str(minLaff)
        activity = self.formValues['activity']
        cogType = self.formValues['cogType']
        if not GroupFinderGlobals.supportsCogType(activity):
            cogType = GroupFinderGlobals.ANY_COG_TYPE
        return {
            'activity': activity,
            'objective': self.formValues['objective'],
            'cogType': cogType,
            'purpose': self.formValues['purpose'],
            'gagTrack': self.formValues['gagTrack'],
            'minLaff': minLaff,
            'allowAI': bool(self.formValues['allowAI']),
        }

    # ------------------------------------------------------------------
    # Commands

    def __refresh(self):
        messenger.send('wakeup')
        GroupFinderProtocol.sendRequest('refresh')
        self.__setStatus('Refreshing group listings...', self.MUTED_COLOR)

    def __joinSelected(self):
        messenger.send('wakeup')
        if not self.selectedGroupId:
            return
        GroupFinderProtocol.sendRequest('join', groupId=self.selectedGroupId)
        self.__setStatus('Joining group...', self.MUTED_COLOR)

    def __submitForm(self, *unused):
        messenger.send('wakeup')
        GroupFinderProtocol.sendRequest('create', **self.__formPayload())
        self.__setStatus('Creating your group...', self.MUTED_COLOR)

    def __updateForm(self, *unused):
        messenger.send('wakeup')
        GroupFinderProtocol.sendRequest('update', **self.__formPayload())
        self.rightMode = 'members'
        self.__setStatus('Saving group settings...', self.MUTED_COLOR)

    def __leave(self):
        messenger.send('wakeup')
        GroupFinderProtocol.sendRequest('leave')

    def __disband(self):
        messenger.send('wakeup')
        GroupFinderProtocol.sendRequest('disband')

    def __kick(self, avatarId):
        messenger.send('wakeup')
        if avatarId:
            GroupFinderProtocol.sendRequest('kick', avatarId=int(avatarId))

    def __teleport(self):
        messenger.send('wakeup')
        GroupFinderProtocol.sendRequest('teleport')
        self.__setStatus('Checking the leader\'s location...', self.MUTED_COLOR)

    def __start(self):
        messenger.send('wakeup')
        GroupFinderProtocol.sendRequest('start')
        self.__setStatus('Asking if everyone is ready...',
                         self.MUTED_COLOR)

    # ------------------------------------------------------------------
    # Small UI helpers

    def __isLeader(self, group):
        try:
            return int(group.get('leaderId', 0)) == int(base.localAvatar.doId)
        except Exception:
            return False

    def __setStatus(self, text, color=None):
        if not self.statusLabel:
            return
        self.statusLabel['text'] = text
        if color is not None:
            self.statusLabel['text_fg'] = color
        taskMgr.remove(self.statusClearTask)
        if text:
            taskMgr.doMethodLater(self.STATUS_HOLD, self.__clearStatus,
                                  self.statusClearTask)

    def __clearStatus(self, task):
        if self.statusLabel:
            self.statusLabel['text'] = ''
        return task.done

    def __label(self, text, pos, scale, color=None,
                align=TextNode.ACenter, wordwrap=None):
        options = {
            'parent': self,
            'relief': None,
            'text': text,
            'text_scale': scale,
            'text_fg': color or self.TEXT_COLOR,
            'text_align': align,
            'pos': pos,
        }
        if wordwrap:
            options['text_wordwrap'] = wordwrap
        label = DirectLabel(**options)
        self.rightWidgets.append(label)
        return label

    def __rule(self, z, left=None, right=None):
        if left is None:
            left = self.RIGHT_LEFT_EDGE + 0.02
        if right is None:
            right = self.RIGHT_RIGHT_EDGE
        centre = (left + right) / 2.0
        rule = DirectFrame(
            parent=self, relief=DGG.FLAT, frameColor=self.RULE_COLOR,
            frameSize=(left - centre, right - centre, -0.002, 0.002),
            pos=(centre, 0, z))
        self.rightWidgets.append(rule)
        return rule

    def __infoRow(self, name, value, z):
        self.__label(name + ':', (self.RIGHT_X - 0.035, 0, z), self.SMALL_SCALE,
                     align=TextNode.ARight, color=self.MUTED_COLOR)
        self.__label(value, (self.RIGHT_X + 0.010, 0, z), self.SMALL_SCALE,
                     align=TextNode.ALeft, wordwrap=15)

    def __makeButton(self, text, pos, command, extraArgs=None,
                     imageScale=(0.8, 1, 0.5), textScale=0.038):
        if extraArgs is None:
            extraArgs = []
        images = (
            self.buttonGui.find('**/QuitBtn_UP'),
            self.buttonGui.find('**/QuitBtn_DN'),
            self.buttonGui.find('**/QuitBtn_RLVR'))
        return DirectButton(
            parent=self, relief=None, image=images,
            image_scale=imageScale, text=text,
            text_scale=textScale, text_pos=(0, -0.012),
            text_fg=self.TEXT_COLOR, pos=pos,
            command=command, extraArgs=extraArgs)
