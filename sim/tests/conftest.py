import os

# Keep the test suite independent of a local LLM server.
os.environ.setdefault("LLM_DISABLED", "1")
