"""Erase expired source volumes without waiting for the execution queue.

Run from a scheduler or by hand: ``python -m scripts.purge_expired``.
Safe to interrupt and re-run; already-purged volumes are skipped.
"""
import json

from src.services.cases import purge_due


if __name__ == "__main__":
    print(json.dumps(purge_due("librarian"), sort_keys=True))
