"""Run inside the image: does the day start at 4:00 in the zone that was chosen?

Anki's engine reads the system's zone files. If the image has none, it silently uses UTC.
"""

import sys
import tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from anki.collection import Collection

from anki_sync_hub.db import Database
from anki_sync_hub.study import StudyService

folder = Path(tempfile.mkdtemp())
database = Database(folder / "control.db")
database.migrate()
service = StudyService(folder / "study", "http://127.0.0.1:9", database)
for name, offset in (("Europe/Riga", int(sys.argv[1])), ("UTC", 0)):
    service.set_timezone(name)
    collection = Collection(str(folder / "collection.anki2"))
    start = datetime.fromtimestamp(collection.sched.day_cutoff, ZoneInfo(name))
    collection.close()
    print(f"{datetime.now():%Y-%m-%d}: the next day starts at {start}")
    assert (start.hour, start.minute) == (4, 0)
    # Shows that the pretended date is in use, and not today's.
    assert start.utcoffset().total_seconds() == offset * 3600
