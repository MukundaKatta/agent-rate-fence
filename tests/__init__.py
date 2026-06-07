"""Test package for agent_rate_fence.

This project uses a ``src/`` layout. To allow the test suite to be run
directly with the standard library and no install step::

    python3 -m unittest discover -s tests

we prepend the ``src/`` directory to ``sys.path`` here. When the package is
installed (e.g. ``pip install -e .``) the installed copy is found first and
this fallback is harmless.
"""

import os
import sys

_SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)
