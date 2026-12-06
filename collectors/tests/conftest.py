"""
Shared test setup for the collectors.

The collectors run as top-level scripts inside their Docker image, so the
collectors/ folder is put on sys.path. Redis and HTTP calls are faked.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
