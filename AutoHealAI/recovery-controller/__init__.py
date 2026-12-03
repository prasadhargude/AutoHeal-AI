"""AutoHeal AI Recovery Controller Package Shim."""

import sys
from pathlib import Path

# Add parent to sys.path if not present
pkg_dir = Path(__file__).resolve().parent.parent
if str(pkg_dir) not in sys.path:
    sys.path.insert(0, str(pkg_dir))

from recovery_controller import *
