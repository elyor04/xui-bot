"""Small presentation helpers (bytes, dates, durations)."""
from __future__ import annotations

import html
import io
import json
import time
import qrcode
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

GB = 1024 ** 3
LOCAL_TZ = datetime.now().astimezone().tzinfo


def get_tz(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, KeyError):
        return ZoneInfo("UTC")


def make_qr_png(data: str) -> bytes:
    img = qrcode.make(data)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def human_bytes(n: int | float) -> str:
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB", "PB"):
        if abs(n) < 1024.0:
            return f"{n:.2f} {unit}" if unit != "B" else f"{int(n)} {unit}"
        n /= 1024.0
    return f"{n:.2f} EB"


def fmt_quota(total_bytes: int) -> str:
    return "∞" if not total_bytes else human_bytes(total_bytes)


def fmt_expiry(expiry_ms: int, tz: ZoneInfo | None = None) -> str:
    """Render a panel expiryTime (unix ms) as a friendly string.

    A value of 0 means unlimited. Negative values are interpreted as a
    'days from first use' duration, which 3x-ui uses for unused clients.
    """
    if not expiry_ms:
        return "∞ (no expiry)"
    if expiry_ms < 0:
        days = abs(expiry_ms) // (1000 * 86400)
        return f"{days} days from first use"
    dt = datetime.fromtimestamp(expiry_ms / 1000, tz=tz or LOCAL_TZ)
    remaining = expiry_ms / 1000 - time.time()
    if remaining <= 0:
        return f"{dt:%Y-%m-%d} (expired)"
    days = int(remaining // 86400)
    return f"{dt:%Y-%m-%d} ({days}d left)"


def fmt_uptime(seconds: int) -> str:
    seconds = int(seconds or 0)
    d, rem = divmod(seconds, 86400)
    h, rem = divmod(rem, 3600)
    m, _ = divmod(rem, 60)
    parts = []
    if d:
        parts.append(f"{d}d")
    if h:
        parts.append(f"{h}h")
    parts.append(f"{m}m")
    return " ".join(parts)


def progress_bar(used: int, total: int, width: int = 12) -> str:
    if not total:
        return "—"
    ratio = min(used / total, 1.0)
    filled = int(ratio * width)
    return "█" * filled + "░" * (width - filled) + f" {ratio * 100:.0f}%"


def esc(text: str | None) -> str:
    return html.escape(str(text)) if text is not None else ""


def compact_bytes(n: int | float) -> str:
    """Like human_bytes but no space between number and unit."""
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB", "PB"):
        if abs(n) < 1024.0:
            return f"{n:.2f}{unit}"
        n /= 1024.0
    return f"{n:.2f}EB"


def fmt_expiry_card(expiry_ms: int, reset: int = 0, tz: ZoneInfo | None = None) -> str:
    """Render expiry in the new card style."""
    suffix = "(Reset)" if reset else ""
    if not expiry_ms:
        return f"♾️ Unlimited{suffix}"
    if expiry_ms < 0:
        days = abs(expiry_ms) // (1000 * 86400)
        return f"{days}d from first use{suffix}"
    dt = datetime.fromtimestamp(expiry_ms / 1000, tz=tz or LOCAL_TZ)
    remaining = expiry_ms / 1000 - time.time()
    if remaining <= 0:
        return f"{dt:%Y-%m-%d} (expired){suffix}"
    days = int(remaining // 86400)
    return f"{dt:%Y-%m-%d} ({days}d left){suffix}"


def fmt_quota_card(total_bytes: int, reset: int = 0) -> str:
    """Render quota in the new card style."""
    suffix = "(Reset)" if reset else ""
    if not total_bytes:
        return f"♾️ Unlimited{suffix}"
    return compact_bytes(total_bytes)


def fmt_uptime_days(seconds: int) -> str:
    return f"{int(seconds or 0) // 86400} Days"


def _parse_ip_log_timestamp(ts: object) -> datetime | None:
    """Parse a timestamp from a panel IP-log entry.

    The panel has sent this in two shapes across versions:
      • a unix timestamp (int / numeric string) under "timestamp" (≤ 3.3.x)
      • a pre-formatted "YYYY-MM-DD HH:MM:SS" local-time string under "time" (≥ 3.4.x)
    """
    if ts is None:
        return None
    if isinstance(ts, str):
        try:
            return datetime.strptime(ts, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            pass
    try:
        return datetime.fromtimestamp(int(ts), tz=timezone.utc)
    except (ValueError, TypeError, OSError):
        return None


def extract_last_online(raw: object, tz: ZoneInfo | None = None) -> str | None:
    """Extract the most recent timestamp from a client IP log."""
    if raw is None:
        return None
    if isinstance(raw, str):
        raw_str = raw.strip()
        if not raw_str:
            return None
        try:
            raw = json.loads(raw_str)
        except json.JSONDecodeError:
            return None
    if not isinstance(raw, list) or not raw:
        return None
    latest_dt: datetime | None = None
    for entry in raw:
        if isinstance(entry, dict):
            dt = _parse_ip_log_timestamp(entry.get("timestamp") or entry.get("time"))
            if dt is not None and (latest_dt is None or dt > latest_dt):
                latest_dt = dt
    if latest_dt is None:
        return None
    if latest_dt.tzinfo is None:
        # Pre-formatted "time" strings are already local; treat naive dt as such.
        return latest_dt.strftime("%Y-%m-%d %H:%M:%S")
    return latest_dt.astimezone(tz or LOCAL_TZ).strftime("%Y-%m-%d %H:%M:%S")


def fmt_ips(raw: object, tz: ZoneInfo | None = None) -> str:
    """Render an IP log from the panel into a readable string.

    Panel sends either:
      • a list of strings:              ["1.2.3.4", "5.6.7.8"]
      • a list of dicts with timestamp: [{"ip": "1.2.3.4", "timestamp": 1710000000}]
      • a JSON string of the above
      • None / empty → "No IPs logged."
    """
    if raw is None:
        return "No IPs logged."

    # If the panel returned a JSON string, decode it first.
    if isinstance(raw, str):
        raw_str = raw.strip()
        if not raw_str:
            return "No IPs logged."
        try:
            raw = json.loads(raw_str)
        except json.JSONDecodeError:
            return esc(raw_str)

    if not isinstance(raw, list) or not raw:
        return "No IPs logged."

    lines: list[str] = []
    for entry in raw:
        if isinstance(entry, dict):
            ip = entry.get("ip") or entry.get("address") or "?"
            line = f"<code>{esc(ip)}</code>"
            dt = _parse_ip_log_timestamp(entry.get("timestamp") or entry.get("time"))
            if dt is not None:
                if dt.tzinfo is not None:
                    dt = dt.astimezone(tz or LOCAL_TZ)
                line += f"  {dt:%Y-%m-%d %H:%M}"
            node = entry.get("node")
            if node:
                line += f"  [{esc(str(node))}]"
            lines.append(line)
        else:
            lines.append(f"<code>{esc(str(entry))}</code>")

    return "\n".join(lines) if lines else "No IPs logged."
