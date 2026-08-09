"""Build, sign, and publish the distributable Toontown client.

Entry points, all runnable with the system Python (3.8+, standard library only):

*  ``python -m tools.client_dist.build_client``    -- stage a clean client tree
*  ``python -m tools.client_dist.publish_update``  -- diff, pack, upload, sign
*  ``python -m tools.client_dist.ffhost``          -- talk to fuckingfast.net

The launcher that players run lives in ``launcher/`` and shares three modules
with this package (:mod:`ed25519_pure`, :mod:`manifest`, :mod:`accesskeys`).
``launcher/build_launcher.py --sync`` copies them; ``tools/test_client_updater.py``
fails if the copies drift.
"""
