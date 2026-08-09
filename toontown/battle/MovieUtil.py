"""Compatibility loader for a battle module whose source file was lost.

The previous startup patch tried to load the preserved bytecode from
``__pycache__``.  That is unsafe because importing this source file can cause
Python to overwrite that same cache entry with the loader itself.  Keep the
real preserved bytecode in ``_preserved_pyc`` instead and load it from there.
"""

import importlib.machinery
import importlib.util
import os
import sys


_MODULE_NAME = os.path.splitext(os.path.basename(__file__))[0]
_PRESERVED_DIR = os.path.join(os.path.dirname(__file__), '_preserved_pyc')
_PRESERVED_FILE = os.path.join(_PRESERVED_DIR, _MODULE_NAME + '.cpython-39.pyc')


def _load_preserved_module():
    if not os.path.exists(_PRESERVED_FILE):
        raise ModuleNotFoundError(
            'Missing preserved bytecode for %s at %s' % (_MODULE_NAME, _PRESERVED_FILE)
        )

    cache_tag = getattr(sys.implementation, 'cache_tag', '')
    if cache_tag and cache_tag != 'cpython-39':
        raise RuntimeError(
            '%s requires the preserved Python 3.9 bytecode, but this runtime is %s. '
            'Run the game with the Panda3D Python 3.9 runtime used by Open Toontown.'
            % (_MODULE_NAME, cache_tag)
        )

    preserved_name = (__package__ or 'toontown.battle') + '._preserved_' + _MODULE_NAME
    loader = importlib.machinery.SourcelessFileLoader(preserved_name, _PRESERVED_FILE)
    spec = importlib.util.spec_from_file_location(preserved_name, _PRESERVED_FILE, loader=loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[preserved_name] = module
    loader.exec_module(module)
    return module


_preserved_module = _load_preserved_module()

for _key, _value in _preserved_module.__dict__.items():
    if _key in ('__name__', '__package__', '__loader__', '__spec__', '__file__', '__cached__'):
        continue
    globals()[_key] = _value

__all__ = [name for name in globals() if not name.startswith('_')]
