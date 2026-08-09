"""Estate ice-cream treasure.

The client class and DC definition already existed, but the AI class was only
an empty DistributedObjectAI.  Subclassing the ordinary safe-zone treasure AI
makes estate cones use the same validation, grab movie, and Laff restoration as
playground treasures.
"""

from . import DistributedSZTreasureAI


class DistributedETreasureAI(DistributedSZTreasureAI.DistributedSZTreasureAI):
    pass
