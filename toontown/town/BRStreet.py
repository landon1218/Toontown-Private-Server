from . import Street
from toontown.effects.SnowStick import SnowStick

class BRStreet(Street.Street):

    def __init__(self, loader, parentFSM, doneEvent):
        Street.Street.__init__(self, loader, parentFSM, doneEvent)
        self.snowStick = None

    def load(self):
        Street.Street.load(self)

    def unload(self):
        Street.Street.unload(self)

    def enter(self, requestStatus, visibilityFlag=1, arrowsOn=1):
        Street.Street.enter(self, requestStatus, visibilityFlag, arrowsOn)
        self.snowStick = SnowStick(self.loader.geom)
        self.snowStick.start()

    def exit(self, visibilityFlag=1):
        if self.snowStick is not None:
            self.snowStick.destroy()
            self.snowStick = None
        Street.Street.exit(self, visibilityFlag)
