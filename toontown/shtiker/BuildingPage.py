from direct.gui.DirectGui import DirectLabel, DirectFrame
from panda3d.core import TextNode
from toontown.toonbase import TTLocalizer
from toontown.shtiker import ShtikerPage


class BuildingPage(ShtikerPage.ShtikerPage):

    def __init__(self):
        ShtikerPage.ShtikerPage.__init__(self)
        self.loaded = 0

    def load(self):
        if self.loaded:
            return
        self.loaded = 1
        self.title = DirectLabel(parent=self, relief=None, text=TTLocalizer.BuildingPageTitle, text_scale=0.12, text_fg=(0.05, 0.14, 0.4, 1), pos=(0, 0, 0.62), text_align=TextNode.ACenter)
        self.bodyFrame = DirectFrame(parent=self, relief=None, frameColor=(1, 1, 1, 0.25), frameSize=(-0.72, 0.72, -0.42, 0.42), pos=(0, 0, 0.03))
        self.summary = DirectLabel(parent=self.bodyFrame, relief=None, text='', text_scale=0.055, text_fg=(0.05, 0.14, 0.4, 1), text_align=TextNode.ALeft, text_wordwrap=24, textMayChange=True, pos=(-0.65, 0, 0.3))
        self.hint = DirectLabel(parent=self.bodyFrame, relief=None, text='The Toon HQ leaderboard still shows the district building trophy rankings.', text_scale=0.045, text_fg=(0.25, 0.25, 0.25, 1), text_align=TextNode.ACenter, text_wordwrap=24, pos=(0, 0, -0.3))

    def unload(self):
        if self.loaded:
            self.title.destroy()
            self.bodyFrame.destroy()
            self.loaded = 0
        ShtikerPage.ShtikerPage.unload(self)

    def enter(self):
        mgr = getattr(base.cr, 'trophyManager', None)
        lines = []
        if mgr:
            try:
                mgr.d_requestTrophyScore()
            except Exception:
                pass
        lines.append('Building trophies are now tracked server-side when Toons save Cog Buildings.')
        lines.append('Trophy points are based on the number of floors saved.')
        lines.append('Visit Toon HQ to see the live leaderboard.')
        self.summary['text'] = '\n'.join(lines)
        ShtikerPage.ShtikerPage.enter(self)
