import csv
import io
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo


def bounds(start: date, end: date, timezone: str):
    if end < start or (end - start).days > 365:
        raise ValueError("Invalid date range")
    zone = ZoneInfo(timezone)
    return (
        datetime.combine(start, time.min, zone),
        datetime.combine(end + timedelta(days=1), time.min, zone),
    )


def financial(row):
    data = dict(row)
    for key, value in data.items():
        if isinstance(value, Decimal):
            data[key] = str(value)
    return data


def safe_cell(value):
    if isinstance(value, str) and (
        value.lstrip().startswith(("=", "+", "-", "@"))
        or value.startswith(("\t", "\r", "\n"))
    ):
        return "'" + value
    return value


def csv_report(rows, columns):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(columns)
    for row in rows:
        writer.writerow([safe_cell(row.get(key)) for key in columns])
    return stream.getvalue()
