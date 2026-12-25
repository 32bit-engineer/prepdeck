from directory import Directory
from models import Customer


class MergeError(Exception):
    """These two cannot be merged. The message is shown to support."""


def merge(directory: Directory, keep_id: str, other_id: str) -> Customer:
    """Two records of one person become one. keep_id is the record support picked to stay; it is returned."""
    raise NotImplementedError("merging is not built yet")
