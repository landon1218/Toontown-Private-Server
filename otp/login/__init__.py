"""
Lightweight exports for OTP login DC imports.

The DC file imports Astron login classes from the otp.login package.  Keep these
lazy so normal client imports such as ``from otp.login import LoginScreen`` still
resolve to their original submodules instead of eagerly importing server-only
classes on startup.
"""


def __getattr__(name):
    if name == 'AstronLoginManager':
        from .AstronLoginManager import AstronLoginManager
        return AstronLoginManager
    if name == 'AstronLoginManagerUD':
        from .AstronLoginManagerUD import AstronLoginManagerUD
        return AstronLoginManagerUD
    raise AttributeError(name)
