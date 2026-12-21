import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fleet.cli import main

try:
    sys.exit(main())
except (subprocess.CalledProcessError, ValueError, RuntimeError, OSError, KeyError) as error:
    sys.exit(f"Fleet: {error}")
