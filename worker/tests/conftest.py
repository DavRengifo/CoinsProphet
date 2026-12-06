"""
Shared test setup for the worker.

worker.py imports embedding.py as a top-level module, as inside the Docker image,
so the worker/ folder is put on sys.path. Postgres and OpenAI are faked.
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# embedding.py creates the OpenAI client at import time and only needs a
# non-empty key. No test reaches OpenAI: generate_embedding is replaced.
os.environ.setdefault("OPENAI_API_KEY", "test-key")
