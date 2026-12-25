"""Opens Deskmate. Start.cmd gets everything it needs and then runs this; there is no console, so errors go to data/client.log."""
import os
import sys
import time
from pathlib import Path

for name in ("PYTHONHOME", "PYTHONPATH"):
    os.environ.pop(name, None)
os.environ["PYTHONNOUSERSITE"] = "1"  # only the Python parts in this folder count, also for what this starts
sys.path.insert(0, str(Path(__file__).resolve().parent))
from server.character import DATA  # noqa: E402

DATA.mkdir(parents=True, exist_ok=True)
log = DATA / "client.log"
if log.exists() and log.stat().st_size > 1_000_000:
    try:
        log.replace(DATA / "client.old.log")
    except OSError:
        pass  # another one writes to it
sys.stdout = sys.stderr = open(log, "a", encoding="utf-8", buffering=1)
print(f"\n--- Deskmate started {time.strftime('%Y-%m-%d %H:%M:%S')} ---")

import setup  # noqa: E402

if setup.outdated():  # updated, then opened by its shortcut or with Windows: Start gets the rest, and opens this again
    os.startfile(setup.ROOT / "Start.cmd")
    raise SystemExit

if "--boot" in sys.argv:  # started with Windows: let the drives come up first
    time.sleep(10)

try:
    from client.app import main  # noqa: E402
    main()
    print(f"--- Deskmate closed {time.strftime('%Y-%m-%d %H:%M:%S')} ---")
except BaseException:
    import traceback
    traceback.print_exc()
    raise
