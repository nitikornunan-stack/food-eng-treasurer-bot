"""When each installment column becomes due.

ปี1-ปี4 are the same cohort in consecutive academic years. A Thai academic year
starts mid-year, so June-December belong to its first calendar year and
January-May to the next. COHORT_START_YEAR is the calendar year ปี1 started
(this cohort, student IDs 67xxxxxxxx, started in 2024).
"""
import os
import re
from datetime import datetime

import pytz

COHORT_START_YEAR = int(os.getenv("COHORT_START_YEAR", "2024"))
TZ = pytz.timezone("Asia/Bangkok")

MONTHS = {
    "มกราคม": 1, "กุมภาพันธ์": 2, "มีนาคม": 3, "เมษายน": 4, "พฤษภาคม": 5, "มิถุนายน": 6,
    "กรกฎาคม": 7, "สิงหาคม": 8, "กันยายน": 9, "ตุลาคม": 10, "พฤศจิกายน": 11, "พฤจิกายน": 11,
    "ธันวาคม": 12,
    "ม.ค.": 1, "ก.พ.": 2, "มี.ค.": 3, "เม.ย.": 4, "พ.ค.": 5, "มิ.ย.": 6,
    "ก.ค.": 7, "ส.ค.": 8, "ก.ย.": 9, "ต.ค.": 10, "พ.ย.": 11, "ธ.ค.": 12,
}


def first_month(header):
    """The earliest month named in a header (combined columns like 'ตุลาคม และ พฤศจิกายน')."""
    text = re.sub(r"\s+", "", str(header or ""))
    hits = [(text.find(name), num) for name, num in MONTHS.items() if name in text]
    return min(hits)[1] if hits else None


def starts(tab, header, cohort_start=None):
    """(year, month) when this installment starts, or None if unknown."""
    match = re.search(r"(\d)", str(tab))
    month = first_month(header)
    if not match or not month:
        return None
    base = (cohort_start or COHORT_START_YEAR) + int(match.group(1)) - 1
    return (base if month >= 5 else base + 1, month)


def is_future(tab, header, now=None, cohort_start=None):
    when = starts(tab, header, cohort_start)
    if when is None:
        return False
    now = now or datetime.now(TZ)
    return when > (now.year, now.month)
