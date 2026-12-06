"""Child preload that simulates a hard crash (segfault/OOM-kill style exit)."""
import os

os._exit(139)
