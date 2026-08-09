"""The launcher players run: check for an update, apply it, start the game.

Standard library only, so ``build_launcher.py`` can freeze it into a single exe
with no wheels to build.  ``shared/`` holds copies of the three modules this
shares with ``tools/client_dist``; they are synced by the build script and
``tools/test_client_updater.py`` fails if they drift.
"""

__version__ = '1.0.0'
PROTOCOL = 1
