from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from typing import Dict, Any, Optional
from fastapi.responses import JSONResponse

PACIFIC_TZ = ZoneInfo("America/Los_Angeles")
STALE_CACHE_TTL_SECONDS = 300  # 5 minutes if serving previous day's S3 data after midnight


def seconds_until_end_of_day(now: Optional[datetime] = None, min_seconds: int = 60) -> int:
    """Compute seconds remaining until midnight (00:00:00) America/Los_Angeles."""
    current = now.astimezone(PACIFIC_TZ) if now else datetime.now(PACIFIC_TZ)
    next_day = current.date() + timedelta(days=1)
    midnight = datetime(next_day.year, next_day.month, next_day.day, tzinfo=PACIFIC_TZ)
    remaining = int((midnight - current).total_seconds())
    return max(remaining, min_seconds)


def _is_stale_for_today(
    data: Any,
    last_modified: Optional[datetime] = None,
    now: Optional[datetime] = None,
) -> bool:
    """Return True if the data's last-modified timestamp is from a previous PT calendar day."""
    ts = last_modified
    if ts is None and isinstance(data, dict):
        raw_ts = data.get("lastUpdated")
        if isinstance(raw_ts, str):
            try:
                ts = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
            except ValueError:
                return False
        elif isinstance(raw_ts, datetime):
            ts = raw_ts

    if ts is None:
        return False
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)

    current = now.astimezone(PACIFIC_TZ) if now else datetime.now(PACIFIC_TZ)
    return ts.astimezone(PACIFIC_TZ).date() < current.date()


def create_response(
    data: Dict[str, Any],
    status_code: int = 200,
    headers: Dict[str, str] = None,
    cache_ttl: Optional[int] = None,
    last_modified: Optional[datetime] = None,
) -> JSONResponse:
    """Create a standardized JSON response with end-of-day TTL caching by default.
    If the underlying S3 data is still from a previous PT day (e.g. 12:01 AM before
    the daily scraper completes), caps the HTTP Cache-Control TTL to 5 minutes so
    CloudFront does not pin yesterday's data for the whole day.
    """
    if cache_ttl is None:
        eod_ttl = seconds_until_end_of_day()
        ttl = (
            min(eod_ttl, STALE_CACHE_TTL_SECONDS)
            if _is_stale_for_today(data, last_modified=last_modified)
            else eod_ttl
        )
    else:
        ttl = max(0, int(cache_ttl))
    cache_control = f"public, max-age={ttl}" if ttl > 0 else "no-cache"

    default_headers = {
        'Cache-Control': cache_control,
        'Access-Control-Allow-Origin': '*',
        'Access-Control-Allow-Headers': 'Content-Type,X-Amz-Date,Authorization,X-Api-Key,X-Amz-Security-Token',
        'Access-Control-Allow-Methods': 'GET,OPTIONS',
    }

    if headers:
        default_headers.update(headers)

    return JSONResponse(
        content=data,
        status_code=status_code,
        headers=default_headers,
    )


def create_error_response(status_code: int, message: str) -> JSONResponse:
    """Create a standardized error response"""
    return JSONResponse(
        content={
            'error': {
                'message': message,
                'statusCode': status_code,
            }
        },
        status_code=status_code,
        headers={
            'Access-Control-Allow-Origin': '*',
        },
    )
