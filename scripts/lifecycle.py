from datetime import datetime, time as clock
from typing import Any, Optional, Tuple
from zoneinfo import ZoneInfo


JST = ZoneInfo("Asia/Tokyo")


def interpret_datetime(
    value: Any,
    *,
    end_of_day: bool = False,
) -> Tuple[Optional[datetime], str]:
    if value is None:
        return None, "missing"

    raw = str(value).strip()
    if not raw:
        return None, "missing"

    try:
        if len(raw) == 10:
            day = datetime.strptime(raw, "%Y-%m-%d").date()
            parsed_clock = clock.max if end_of_day else clock.min
            dt = datetime.combine(day, parsed_clock, tzinfo=JST)
        else:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=JST)

        return dt.astimezone(JST), "valid"
    except (TypeError, ValueError, OverflowError):
        return None, "invalid"


def is_expired(record: dict, now: datetime) -> bool:
    until, status = interpret_datetime(
        record.get("valid_until"),
        end_of_day=True,
    )
    if status != "valid" or until is None:
        return False

    if now.tzinfo is None:
        now = now.replace(tzinfo=JST)
    else:
        now = now.astimezone(JST)

    return until < now


def period_status(record: dict) -> str:
    start, start_status = interpret_datetime(record.get("valid_from"))
    end, end_status = interpret_datetime(
        record.get("valid_until"),
        end_of_day=True,
    )

    if start_status == "invalid":
        return "invalid valid_from"
    if end_status == "invalid":
        return "invalid valid_until"
    if start is not None and end is not None and end < start:
        return "invalid period"
    return "valid"


def datetime_milliseconds(value: Any, *, end_of_day: bool = False) -> Optional[int]:
    dt, status = interpret_datetime(value, end_of_day=end_of_day)
    if status != "valid" or dt is None:
        return None
    return int(dt.timestamp() * 1000)
