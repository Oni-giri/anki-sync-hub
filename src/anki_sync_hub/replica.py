"""What the automation client and the study app both need to know about a local collection."""

from __future__ import annotations

import time
from collections.abc import Iterable

from anki import sync_pb2
from anki.collection import Collection

NORMAL_SYNC_STATES = {
    sync_pb2.SyncCollectionResponse.NO_CHANGES,
    sync_pb2.SyncCollectionResponse.NORMAL_SYNC,
}
SYNCED_TABLES = (
    "notes",
    "cards",
    "revlog",
    "graves",
    "decks",
    "deck_config",
    "notetypes",
    "tags",
    "config",
)


def has_unsent_changes(collection: Collection, tables: Iterable[str] = SYNCED_TABLES) -> bool:
    """Tell whether changes wait to be sent. After a sync, this means that Anki skipped them.

    It does so if the server was last modified in the same millisecond as the local collection.
    """
    pending = " UNION ALL ".join(f"SELECT 1 FROM {table} WHERE usn = -1" for table in tables)
    return bool(collection.db.scalar(f"SELECT EXISTS ({pending})"))


def wait_for_new_timestamp(collection: Collection) -> None:
    """Make sure the next change gets a later modification time than the last sync.

    Anki compares these times to decide whether there is anything to sync. A change made in
    the same millisecond as the pull before it would be reported as synced but never sent.
    """
    while time.time_ns() // 1_000_000 == collection.mod:
        time.sleep(0.001)
