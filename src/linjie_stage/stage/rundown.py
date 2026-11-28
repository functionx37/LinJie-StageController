from .models import RundownEntry, Show


def step(show: Show, entry_id: str, delta: int = 1) -> RundownEntry | None:
    rows = show.order
    if not rows:
        return None
    if not entry_id:
        return rows[0] if delta > 0 else None
    index = next((i for i, entry in enumerate(rows) if entry.id == entry_id), -1)
    target = index + delta
    if index < 0 or not 0 <= target < len(rows):
        return None
    return rows[target]
