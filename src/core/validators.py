from typing import Literal

ReadingStatus = Literal["to_read", "reading", "completed", "abandoned"]
VALID_READING_STATUSES: tuple[ReadingStatus, ...] = (
    "to_read",
    "reading",
    "completed",
    "abandoned",
)


def validate_reading_status(status: str) -> ReadingStatus:
    if not isinstance(status, str):
        raise ValueError("Reading status must be a string.")

    normalized = status.strip().lower()
    for valid_status in VALID_READING_STATUSES:
        if normalized == valid_status:
            return valid_status

    allowed = ", ".join(VALID_READING_STATUSES)
    raise ValueError(f"Invalid reading status {status!r}; expected one of: {allowed}.")


def validate_rating(rating: int | None) -> int | None:
    if rating is None:
        return None
    if isinstance(rating, bool) or not isinstance(rating, int) or not 1 <= rating <= 5:
        raise ValueError("Rating must be an integer from 1 to 5, or None.")
    return rating


def validate_rereads(rereads: int) -> int:
    if isinstance(rereads, bool) or not isinstance(rereads, int) or rereads < 0:
        raise ValueError("Rereads must be a non-negative integer.")
    return rereads
