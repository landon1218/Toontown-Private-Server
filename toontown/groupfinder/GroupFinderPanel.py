"""Compact always-available HUD for the in-game Group Finder.

Deliberately built out of the stock Boarding Group art (the member-list plate,
the status pips, the edge arrow) and mirrored onto the right-hand side of the
screen, so it reads as part of Toontown rather than as a flat coloured box
pasted over it.  The Boarding Group panel owns the left edge; this owns the
right.  Its top is kept below z=0.70 so it never runs into the Friends button
at (1.192, 0.875).

``tools/render_group_finder.py leader`` renders it offscreen.
"""

from direct.gui.DirectGui import *
from direct.showbase import DirectObject
from direct.task import Task
from panda3d.core import TextNode, Vec4

from toontown.groupfinder import GroupFinderGlobals
from toontown.groupfinder import GroupFinderProtocol


class GroupFinderPanel(DirectObject.DirectObject):
    TEXT_COLOR = Vec4(0.08, 0.12, 0.16, 1.0)
    MUTED_COLOR = Vec4(0.30, 0.36, 0.42, 1.0)
    GOOD_COLOR = Vec4(0.06, 0.42, 0.13, 1.0)
    WARN_COLOR = Vec4(0.66, 0.12, 0.08, 1.0)
    EMPTY_COLOR = Vec4(0.48, 0.50, 0.52, 1.0)

    FRAME_POS = (1.030, 0, 0.300)
    EDGE_X = 1.3081
    HALF_WIDTH = 0.273
    HALF_HEIGHT = 0.347

    TITLE_Z = 0.272
    ACTIVITY_Z = 0.218
    MEMBER_TOP_Z = 0.148
    MEMBER_PITCH = 0.074
    STATUS_Z = -0.158
    BUTTON_Z = -0.252
    # The plate art has a round socket moulded into its bottom-right corner --
    # the Boarding Group panel drops its leave button in there, and so do we.
    LEAVE_POS = (0.223, 0, -0.304)

    STATUS_HOLD = 8.0

    def __init__(self):
        DirectObject.DirectObject.__init__(self)
        self.snapshot = {'groups': [], 'ownGroupId': 0, 'ownGroup': None}
        self.group = None
        self.manualHidden = False
        self.forcedHidden = False
        self.refreshAttempts = 0
        avId = int(getattr(base.localAvatar, 'doId', 0) or 0)
        self.refreshTaskName = 'groupFinderPanelRefresh-%s' % avId
        self.statusClearTask = 'groupFinderPanelStatus-%s' % avId

        guiBg = loader.loadModel('phase_9/models/gui/tt_m_gui_brd_groupListBg')
        guiStatus = loader.loadModel('phase_9/models/gui/tt_m_gui_brd_status')
        arrowGui = loader.loadModel('phase_9/models/gui/tt_m_gui_brd_arrow')
        self.buttonGui = loader.loadModel('phase_3/models/gui/quit_button')

        # These stay usable after guiStatus is removed below: the NodePaths
        # keep their own reference to the found nodes (same as GroupPanel).
        self.leaderIcon = guiStatus.find('**/tt_t_gui_brd_statusLeader')
        self.memberIcon = guiStatus.find('**/tt_t_gui_brd_statusOn')

        self.frame = DirectFrame(
            parent=aspect2d, relief=None,
            image=guiBg.find('**/tt_t_gui_brd_memberListTop'),
            image_scale=(0.5, 1, 0.5), pos=self.FRAME_POS, sortOrder=90)

        self.title = DirectLabel(
            parent=self.frame, relief=None, text='GROUP', textMayChange=1,
            text_scale=0.055, text_fg=self.TEXT_COLOR,
            pos=(0, 0, self.TITLE_Z))
        self.activity = DirectLabel(
            parent=self.frame, relief=None, text='', textMayChange=1,
            text_scale=0.036, text_fg=self.MUTED_COLOR,
            text_wordwrap=13, pos=(0, 0, self.ACTIVITY_Z))

        self.memberIcons = []
        self.memberLabels = []
        self.memberDetails = []
        for index in range(GroupFinderGlobals.MAX_GROUP_SIZE):
            z = self.MEMBER_TOP_Z - index * self.MEMBER_PITCH
            icon = DirectFrame(
                parent=self.frame, relief=None, image=self.memberIcon,
                image_scale=0.030, pos=(-0.222, 0, z - 0.010))
            self.memberIcons.append(icon)
            self.memberLabels.append(DirectLabel(
                parent=self.frame, relief=None, text='', textMayChange=1,
                text_scale=0.035, text_fg=self.TEXT_COLOR,
                text_align=TextNode.ALeft, pos=(-0.190, 0, z)))
            self.memberDetails.append(DirectLabel(
                parent=self.frame, relief=None, text='', textMayChange=1,
                text_scale=0.026, text_fg=self.MUTED_COLOR,
                text_align=TextNode.ALeft, pos=(-0.190, 0, z - 0.036)))

        self.status = DirectLabel(
            parent=self.frame, relief=None, text='', textMayChange=1,
            text_scale=0.027, text_fg=self.GOOD_COLOR,
            text_wordwrap=17, pos=(0, 0, self.STATUS_Z))

        self.primaryButton = self.__makeButton(
            'START', (-0.055, 0, self.BUTTON_Z), self.__primaryAction,
            imageScale=(0.62, 1, 0.42), textScale=0.036)
        leaveGui = loader.loadModel('phase_3.5/models/gui/tt_m_gui_brd_leaveBtn')
        self.secondaryButton = DirectButton(
            parent=self.frame, relief=None,
            image=(leaveGui.find('**/tt_t_gui_brd_leaveUp'),
                   leaveGui.find('**/tt_t_gui_brd_leaveDown'),
                   leaveGui.find('**/tt_t_gui_brd_leaveHover'),
                   leaveGui.find('**/tt_t_gui_brd_leaveUp')),
            image_scale=0.065, pos=self.LEAVE_POS,
            text=('', 'Disband Group', 'Disband Group', ''), textMayChange=1,
            text_scale=0.052, text_fg=Vec4(1, 1, 1, 1),
            text_shadow=Vec4(0, 0, 0, 1), text_align=TextNode.ARight,
            text_pos=(-0.055, -0.015), command=self.__secondaryAction)
        leaveGui.removeNode()

        # Edge tab, mirroring the Boarding Group panel's arrow on the left.
        hideImages = (arrowGui.find('**/tt_t_gui_brd_arrow_up'),
                      arrowGui.find('**/tt_t_gui_brd_arrow_down'),
                      arrowGui.find('**/tt_t_gui_brd_arrow_hover'))
        self.hideButton = DirectButton(
            parent=aspect2d, relief=None, image=hideImages,
            image_scale=(0.35, 1, 0.5), pos=(self.EDGE_X, 0, self.FRAME_POS[2]),
            scale=1.05, sortOrder=90, command=self.hide)
        self.showButton = DirectButton(
            parent=aspect2d, relief=None, image=hideImages,
            image_scale=(-0.35, 1, 0.5),
            text=('', 'Group Finder', 'Group Finder'),
            text_scale=0.055, text_align=TextNode.ARight, text_pos=(-0.04, 0),
            text_fg=Vec4(1, 1, 1, 1), text_shadow=Vec4(0, 0, 0, 1),
            pos=(self.EDGE_X, 0, self.FRAME_POS[2]), scale=1.05,
            sortOrder=90, command=self.show)

        guiBg.removeNode()
        guiStatus.removeNode()
        arrowGui.removeNode()

        self.frame.hide()
        self.hideButton.hide()
        self.showButton.hide()

        self.accept('groupFinderUpdate', self.__handleSnapshot)
        self.accept('groupFinderNotice', self.__handleNotice)
        self.accept('stickerBookEntered', self.__forceHide)
        self.accept('stickerBookExited', self.__forceShow)

        cached = getattr(base.localAvatar, 'groupFinderState', None)
        if isinstance(cached, dict):
            self.__handleSnapshot(cached)
        GroupFinderProtocol.sendRequest('subscribe')
        GroupFinderProtocol.sendRequest('refresh')
        taskMgr.doMethodLater(1.0, self.__initialRefresh, self.refreshTaskName)

    def cleanup(self):
        GroupFinderProtocol.sendRequest('unsubscribe')
        taskMgr.remove(self.refreshTaskName)
        taskMgr.remove(self.statusClearTask)
        self.ignoreAll()
        if self.frame:
            self.frame.destroy()
            self.frame = None
        for name in ('hideButton', 'showButton'):
            widget = getattr(self, name, None)
            if widget:
                widget.destroy()
                setattr(self, name, None)
        if self.buttonGui:
            self.buttonGui.removeNode()
            self.buttonGui = None
        self.memberIcons = []
        self.memberLabels = []
        self.memberDetails = []
        self.group = None

    # ------------------------------------------------------------------
    # Visibility

    def hide(self):
        messenger.send('wakeup')
        self.manualHidden = True
        self.__applyVisibility()

    def show(self):
        messenger.send('wakeup')
        self.manualHidden = False
        self.__applyVisibility()

    def __forceHide(self):
        self.forcedHidden = True
        self.__applyVisibility()

    def __forceShow(self):
        self.forcedHidden = False
        self.__applyVisibility()

    def __applyVisibility(self):
        if not self.frame or not self.showButton or not self.hideButton:
            return
        if not self.group or self.forcedHidden:
            self.frame.hide()
            self.showButton.hide()
            self.hideButton.hide()
        elif self.manualHidden:
            self.frame.hide()
            self.hideButton.hide()
            self.showButton.show()
        else:
            self.showButton.hide()
            self.hideButton.show()
            self.frame.show()

    def __initialRefresh(self, task):
        self.refreshAttempts += 1
        GroupFinderProtocol.sendRequest('subscribe')
        GroupFinderProtocol.sendRequest('refresh')
        if self.refreshAttempts >= 3:
            return Task.done
        return Task.again

    # ------------------------------------------------------------------
    # Server events

    def __handleSnapshot(self, snapshot):
        if not isinstance(snapshot, dict):
            return
        taskMgr.remove(self.refreshTaskName)
        self.snapshot = snapshot
        group = snapshot.get('ownGroup')
        if not isinstance(group, dict):
            group = None
            try:
                ownGroupId = int(snapshot.get('ownGroupId', 0) or 0)
            except (TypeError, ValueError):
                ownGroupId = 0
            for candidate in snapshot.get('groups', []):
                if not isinstance(candidate, dict):
                    continue
                try:
                    if int(candidate.get('id', 0)) == ownGroupId:
                        group = candidate
                        break
                except (TypeError, ValueError):
                    continue
        self.group = group
        self.__render()

    def __handleNotice(self, payload):
        if not isinstance(payload, dict) or not self.status:
            return
        code = str(payload.get('code', ''))
        text = payload.get('text') or GroupFinderGlobals.NOTICE_MESSAGES.get(
            code, '')
        self.status['text'] = str(text)
        self.status['text_fg'] = (
            self.WARN_COLOR if code in GroupFinderGlobals.WARNING_NOTICES
            else self.GOOD_COLOR)
        taskMgr.remove(self.statusClearTask)
        if text:
            taskMgr.doMethodLater(self.STATUS_HOLD, self.__clearStatus,
                                  self.statusClearTask)
        if code in ('created', 'joined'):
            GroupFinderProtocol.sendRequest('refresh')

    def __clearStatus(self, task):
        self.__showHint()
        return task.done

    def __showHint(self):
        """Fall back to the standing guidance for this seat.

        The status line doubles as the hint line: transient notices take it
        for STATUS_HOLD seconds and then it reverts, so the panel never has a
        blank row and never needs a second one.
        """
        if not self.status:
            return
        if not self.group:
            self.status['text'] = ''
            return
        self.status['text'] = (
            'Stand by the elevator, then ask if everyone is ready.'
            if self.__isLeader(self.group)
            else 'Teleport to the leader, or wait for Start.')
        self.status['text_fg'] = self.MUTED_COLOR

    # ------------------------------------------------------------------
    # Rendering

    def __render(self):
        group = self.group
        if not group:
            self.__applyVisibility()
            return

        leader = self.__isLeader(group)
        size = int(group.get('size', len(group.get('members', []))) or 0)
        maxSize = int(group.get('maxSize', GroupFinderGlobals.MAX_GROUP_SIZE) or
                      GroupFinderGlobals.MAX_GROUP_SIZE)
        self.title['text'] = 'GROUP  %s/%s' % (size, maxSize)

        detail = GroupFinderGlobals.objectiveLabel(group)
        summary = GroupFinderGlobals.activityLabel(group)
        if detail:
            summary = '%s\n%s' % (summary, detail)
        self.activity['text'] = summary

        members = list(group.get('members', []))
        for index in range(len(self.memberLabels)):
            icon = self.memberIcons[index]
            label = self.memberLabels[index]
            info = self.memberDetails[index]
            if index < len(members):
                member = members[index]
                icon['image'] = (self.leaderIcon if member.get('leader')
                                 else self.memberIcon)
                icon['image_scale'] = 0.030
                icon.show()
                label['text'] = self.__fitName(member.get('name', 'Toon'))
                label['text_fg'] = (self.GOOD_COLOR if member.get('leader')
                                    else self.TEXT_COLOR)
                info['text'] = '%s/%s Laff  |  Gag Lv %s%s' % (
                    member.get('currentLaff', member.get('laff', 0)),
                    member.get('laff', 0), member.get('gagLevel', 0),
                    '  |  AI' if member.get('ai') else '')
            else:
                icon.hide()
                label['text'] = 'Open slot'
                label['text_fg'] = self.EMPTY_COLOR
                info['text'] = 'Waiting for a Toon...'

        if leader:
            self.primaryButton['text'] = 'START'
            self.primaryButton['state'] = (DGG.NORMAL if size > 1
                                           else DGG.DISABLED)
            label = 'Disband Group'
        else:
            self.primaryButton['text'] = 'TELEPORT'
            self.primaryButton['state'] = DGG.NORMAL
            label = 'Leave Group'
        self.secondaryButton['text'] = ('', label, label, '')
        if not taskMgr.hasTaskNamed(self.statusClearTask):
            self.__showHint()
        self.__applyVisibility()

    # ------------------------------------------------------------------
    # Commands

    def __primaryAction(self):
        messenger.send('wakeup')
        if not self.group:
            return
        if self.__isLeader(self.group):
            self.__setStatus('Asking if everyone is ready...')
            GroupFinderProtocol.sendRequest('start')
        else:
            self.__setStatus('Teleporting to the leader...')
            GroupFinderProtocol.sendRequest('teleport')

    def __secondaryAction(self):
        messenger.send('wakeup')
        if not self.group:
            return
        if self.__isLeader(self.group):
            GroupFinderProtocol.sendRequest('disband')
        else:
            GroupFinderProtocol.sendRequest('leave')

    def __setStatus(self, text):
        if not self.status:
            return
        self.status['text'] = text
        self.status['text_fg'] = self.MUTED_COLOR
        taskMgr.remove(self.statusClearTask)
        taskMgr.doMethodLater(self.STATUS_HOLD, self.__clearStatus,
                              self.statusClearTask)

    def __makeButton(self, text, pos, command, imageScale, textScale):
        return DirectButton(
            parent=self.frame, relief=None,
            image=(self.buttonGui.find('**/QuitBtn_UP'),
                   self.buttonGui.find('**/QuitBtn_DN'),
                   self.buttonGui.find('**/QuitBtn_RLVR')),
            image_scale=imageScale, text=text, textMayChange=1,
            text_scale=textScale, text_pos=(0, -0.011),
            text_fg=self.TEXT_COLOR, pos=pos, command=command)

    @staticmethod
    def __fitName(name):
        """Keep a name inside the plate.

        The row is one line by design (the Laff/gag line sits under it), so a
        long name has to be clipped rather than wrapped -- wrapping would run
        the second line straight through the detail line below it.
        """
        name = str(name or 'Toon')
        return name if len(name) <= 22 else name[:21] + '.'

    @staticmethod
    def __isLeader(group):
        try:
            return int(group.get('leaderId', 0)) == int(base.localAvatar.doId)
        except Exception:
            return False
