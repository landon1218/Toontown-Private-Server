"""The destination picker Rosie Hopscotch puts up.

Layout is the Shticker Book's toontown_map on the left with a coloured pin on
every destination, and a scrolling list of those destinations on the right.  A
destination the Toon has been to is green and costs jellybeans; one they have
never walked into themselves is red and reads "(Not visited before)", and its
row can't be selected.

Nothing is sent to the server until Teleport is pressed, and the picker only
ever offers zones from TeleporterGlobals.DESTINATION_COSTS -- the AI re-checks
both the visit and the fee, so this class is presentation only.
"""

from panda3d.core import TextNode
from direct.gui.DirectGui import (DGG, DirectButton, DirectFrame, DirectLabel,
                                  DirectScrolledFrame)

from toontown.toon import TeleporterGlobals
from toontown.toonbase import TTLocalizer
from toontown.toonbase import ToontownGlobals

PANEL_POS = (0.0, 0.0, 0.0)
MAP_POS = (-0.46, 0.0, 0.06)
MAP_SCALE = 0.62
LIST_POS = (0.62, 0.0, 0.06)
LIST_WIDTH = 0.62
LIST_HEIGHT = 0.86
ROW_HEIGHT = 0.115
PIN_SIZE = 0.035


class TeleporterGui(DirectFrame):

    def __init__(self, destinations, hoodsVisited, totalMoney, goCallback, cancelCallback, parent = None, **kw):
        gui = loader.loadModel('phase_3/models/gui/dialog_box_gui')
        buttons = loader.loadModel('phase_3/models/gui/quit_button')
        mapModel = loader.loadModel('phase_3.5/models/gui/toontown_map')
        optiondefs = (('relief', None, None),
                      ('image', gui, None),
                      ('image_scale', (2.6, 1.0, 1.9), None),
                      ('image_color', ToontownGlobals.GlobalDialogColor, None),
                      ('pos', PANEL_POS, None))
        self.defineoptions(kw, optiondefs)
        DirectFrame.__init__(self, parent if parent is not None else aspect2d)
        self.initialiseoptions(TeleporterGui)
        self.goCallback = goCallback
        self.cancelCallback = cancelCallback
        self.totalMoney = totalMoney
        self.selected = None
        self.rows = {}
        self.pins = {}
        # zoneId -> (name, cost, unlocked); the rows and the Teleport button all
        # read this rather than recomputing the visit check.
        self.entries = {}
        for zoneId in destinations:
            self.entries[zoneId] = (TeleporterGlobals.getDestinationName(zoneId),
                                    TeleporterGlobals.getCost(zoneId),
                                    TeleporterGlobals.hasVisited(zoneId, hoodsVisited))

        DirectLabel(parent=self,
                    relief=None,
                    text=TTLocalizer.TeleporterTitle,
                    text_scale=0.09,
                    text_font=ToontownGlobals.getSignFont(),
                    text_fg=(0.3, 0.15, 0.5, 1),
                    pos=(0, 0, 0.66))
        self.beanLabel = DirectLabel(parent=self,
                                     relief=None,
                                     text=TTLocalizer.TeleporterYourBeans % totalMoney,
                                     text_scale=0.055,
                                     text_fg=(0.1, 0.1, 0.1, 1),
                                     pos=(-0.46, 0, -0.62))
        self.__buildMap(mapModel)
        self.__buildList()

        buttonGeom = (buttons.find('**/QuitBtn_UP'),
                      buttons.find('**/QuitBtn_DN'),
                      buttons.find('**/QuitBtn_RLVR'))
        self.goButton = DirectButton(parent=self,
                                     relief=None,
                                     image=buttonGeom,
                                     image_scale=(0.8, 1, 1),
                                     text=TTLocalizer.TeleporterGo,
                                     text_scale=0.055,
                                     text_pos=(0, -0.015),
                                     pos=(0.42, 0, -0.62),
                                     command=self.__handleGo)
        self.cancelButton = DirectButton(parent=self,
                                         relief=None,
                                         image=buttonGeom,
                                         image_scale=(0.8, 1, 1),
                                         text=TTLocalizer.TeleporterCancel,
                                         text_scale=0.055,
                                         text_pos=(0, -0.015),
                                         pos=(0.82, 0, -0.62),
                                         command=self.__handleCancel)
        self.statusLabel = DirectLabel(parent=self,
                                       relief=None,
                                       text=TTLocalizer.TeleporterPickOne,
                                       text_scale=0.05,
                                       text_align=TextNode.ACenter,
                                       text_fg=(0.1, 0.1, 0.1, 1),
                                       pos=(0.62, 0, -0.53))
        self.__refreshGoButton()
        gui.removeNode()
        buttons.removeNode()
        mapModel.removeNode()

    # --- map ----------------------------------------------------------------

    def __buildMap(self, mapModel):
        self.map = DirectFrame(parent=self,
                               relief=None,
                               image=mapModel.find('**/toontown_map'),
                               image_scale=(1.8, 1, 1.35),
                               scale=MAP_SCALE,
                               pos=MAP_POS)
        for zoneId, (name, cost, unlocked) in self.entries.items():
            pos = TeleporterGlobals.getMapPos(zoneId)
            if pos is None:
                continue
            color = (TeleporterGlobals.DESTINATION_OPEN_COLOR if unlocked
                     else TeleporterGlobals.DESTINATION_LOCKED_COLOR)
            # Pins are drawn rather than modelled: a small coloured frame reads
            # clearly at this scale and needs no art.  They sit above the map
            # art via sortOrder so the parchment doesn't swallow them.
            pin = DirectFrame(parent=self.map,
                              relief=DGG.RAISED,
                              borderWidth=(0.006, 0.006),
                              frameColor=color,
                              frameSize=(-PIN_SIZE, PIN_SIZE, -PIN_SIZE, PIN_SIZE),
                              state=DGG.DISABLED,
                              pos=pos,
                              sortOrder=1)
            self.pins[zoneId] = pin

    def __highlightPin(self, zoneId, on):
        pin = self.pins.get(zoneId)
        if pin is None:
            return
        scale = 1.6 if on else 1.0
        pin.setScale(scale)

    # --- destination list ---------------------------------------------------

    def __buildList(self):
        # DESTINATION_COSTS is already ordered cheapest first, and entries was
        # built from it, so the list reads as a rough progression rather than
        # jumping around the map.
        order = list(self.entries.keys())
        canvasHeight = max(LIST_HEIGHT, ROW_HEIGHT * len(order))
        self.listFrame = DirectScrolledFrame(
            parent=self,
            relief=DGG.SUNKEN,
            frameColor=(0.92, 0.89, 0.80, 1),
            borderWidth=(0.01, 0.01),
            frameSize=(-LIST_WIDTH, LIST_WIDTH, -LIST_HEIGHT / 2.0, LIST_HEIGHT / 2.0),
            canvasSize=(-LIST_WIDTH, LIST_WIDTH, -canvasHeight, 0),
            manageScrollBars=1,
            autoHideScrollBars=1,
            verticalScroll_scale=0.05,
            pos=LIST_POS)
        canvas = self.listFrame.getCanvas()
        for index, zoneId in enumerate(order):
            name, cost, unlocked = self.entries[zoneId]
            z = -ROW_HEIGHT * index - ROW_HEIGHT / 2.0
            color = (TeleporterGlobals.DESTINATION_OPEN_COLOR if unlocked
                     else TeleporterGlobals.DESTINATION_LOCKED_COLOR)
            row = DirectButton(parent=canvas,
                               relief=DGG.FLAT,
                               frameColor=((0.85, 0.82, 0.72, 1), (0.75, 0.85, 0.75, 1),
                                           (0.80, 0.88, 0.80, 1), (0.85, 0.82, 0.72, 1)),
                               frameSize=(-LIST_WIDTH + 0.03, LIST_WIDTH - 0.06,
                                          -ROW_HEIGHT / 2.0 + 0.008, ROW_HEIGHT / 2.0 - 0.008),
                               pos=(0, 0, z),
                               text=name,
                               text_scale=0.048,
                               text_align=TextNode.ALeft,
                               text_fg=color,
                               text_pos=(-LIST_WIDTH + 0.06, 0.012),
                               command=self.__handleRow,
                               extraArgs=[zoneId])
            if unlocked:
                detail = TTLocalizer.TeleporterCost % cost
                detailColor = (0.15, 0.15, 0.15, 1)
            else:
                detail = TTLocalizer.TeleporterNotVisited
                detailColor = TeleporterGlobals.DESTINATION_LOCKED_COLOR
                row['state'] = DGG.DISABLED
            DirectLabel(parent=row,
                        relief=None,
                        text=detail,
                        text_scale=0.036,
                        text_align=TextNode.ALeft,
                        text_fg=detailColor,
                        pos=(-LIST_WIDTH + 0.06, 0, -0.028))
            row.bind(DGG.WITHIN, self.__handleRowHover, extraArgs=[zoneId, True])
            row.bind(DGG.WITHOUT, self.__handleRowHover, extraArgs=[zoneId, False])
            self.rows[zoneId] = row

    def __handleRowHover(self, zoneId, inside, mousePos):
        if zoneId != self.selected:
            self.__highlightPin(zoneId, inside)

    def __handleRow(self, zoneId):
        name, cost, unlocked = self.entries[zoneId]
        if not unlocked:
            return
        if self.selected is not None:
            self.__highlightPin(self.selected, False)
            previous = self.rows.get(self.selected)
            if previous:
                previous['frameColor'] = ((0.85, 0.82, 0.72, 1), (0.75, 0.85, 0.75, 1),
                                          (0.80, 0.88, 0.80, 1), (0.85, 0.82, 0.72, 1))
        self.selected = zoneId
        self.__highlightPin(zoneId, True)
        row = self.rows.get(zoneId)
        if row:
            row['frameColor'] = ((0.70, 0.86, 0.70, 1), (0.70, 0.86, 0.70, 1),
                                 (0.75, 0.90, 0.75, 1), (0.70, 0.86, 0.70, 1))
        self.__refreshGoButton()

    def __refreshGoButton(self):
        if self.selected is None:
            self.goButton['state'] = DGG.DISABLED
            self.statusLabel['text'] = TTLocalizer.TeleporterPickOne
            self.statusLabel['text_fg'] = (0.1, 0.1, 0.1, 1)
            return
        name, cost, unlocked = self.entries[self.selected]
        if cost > self.totalMoney:
            self.goButton['state'] = DGG.DISABLED
            self.statusLabel['text'] = TTLocalizer.TeleporterNotEnough % cost
            self.statusLabel['text_fg'] = TeleporterGlobals.DESTINATION_LOCKED_COLOR
        else:
            self.goButton['state'] = DGG.NORMAL
            self.statusLabel['text'] = '%s - %s' % (name, TTLocalizer.TeleporterCost % cost)
            self.statusLabel['text_fg'] = (0.1, 0.1, 0.1, 1)

    # --- buttons ------------------------------------------------------------

    def __handleGo(self):
        if self.selected is None:
            return
        if self.goCallback:
            self.goCallback(self.selected)

    def __handleCancel(self):
        if self.cancelCallback:
            self.cancelCallback()

    def destroy(self):
        self.goCallback = None
        self.cancelCallback = None
        self.rows = {}
        self.pins = {}
        DirectFrame.destroy(self)
