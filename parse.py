"""Interpretation of the upper-air monitoring portal's HTML report tables.

The portal publishes no machine-readable format, so every report is read out of its
markup. Each function here takes the text returned by a `fetch` function and returns
plain dictionaries. Nothing in this module performs input or output.
"""

import html
import re
from datetime import datetime, time, timedelta

# The MISDA column passes through unchanged. The portal prints a code such as
# SIGNALFAIL or ASCENTSUSPEND and publishes no definition for any of them.

# The bands the flight status report groups its stations under. The heading names the
# pressure the radiosonde reached, so it doubles as the source's own classification of
# how far the ascent got. The final two bands hold ascents that produced no data.
REPORT_SECTIONS = {
    "Above 10 hPa": "ABOVE_10_HPA",
    "Between 20 and 10 hPa": "BETWEEN_20_AND_10_HPA",
    "Between 30 and 20 hPa": "BETWEEN_30_AND_20_HPA",
    "Between 100 and 30 hPa": "BETWEEN_100_AND_30_HPA",
    "Between 200 and 100 hPa": "BETWEEN_200_AND_100_HPA",
    "Less than 200 hPa": "BELOW_200_HPA",
    "MISDA [RS&RW]": "MISDA_RADIOSONDE_AND_RADIOWIND",
    "Radio Wind [RS-Misda]": "MISDA_RADIOWIND",
}

# The thirteen numeric columns of the consumable stock report, in the order the report
# lays them out. The column-group spans in the report header confirm the grouping: five
# instrument types, three balloon types, one unqualified column each for thread,
# batteries and targets, then two chemicals. The instrument and balloon type names belong
# to the report, which never says what they stand for, so this module leaves them as
# they are.
COMMODITY_COLUMNS = (
    "instruments_mk_3",
    "instruments_mk_4",
    "instruments_imdgps",
    "instruments_fgps",
    "instruments_others",
    "balloons_pr875",
    "balloons_chinese",
    "balloons_others",
    "thread",
    "batteries",
    "targets",
    "chemicals_caustic_soda",
    "chemicals_ferro_silicon",
)

# Text the portal repeats on every report. None of it names a station.
PAGE_FURNITURE = {
    "DITUAL",
    "INDIA METEOROLOGICAL DEPARTMENT",
    "UPPER AIR OBSERVATORY MONITORING SYSTEM",
    "UPPER AIR INSTRUMENTS DIVISION(UAL) - MONITORING SYSTEM",
}

# Columns the flight status report measures. A row with none of them recorded no ascent.
MEASURED_COLUMNS = (
    "flight_duration_minutes",
    "radiosonde_maximum_height_pressure_hpa",
    "radiosonde_maximum_height_gpm",
    "radiowind_maximum_height_pressure_hpa",
    "radiowind_maximum_height_km",
    "height_at_100_hpa_gpm",
    "temperature_at_100_hpa_celsius",
)

# The radiosonde types the 100 hPa analysis counts, in the order the report lays them
# out, under the names the consumable stock report already uses for the same types.
RADIOSONDE_COLUMNS = (
    "radiosondes_mk_3",
    "radiosondes_mk_4",
    "radiosondes_fgps",
    "radiosondes_imdgps",
    "radiosondes_others",
)

# Columns of the pilot balloon report that measure the flight. As in the radiosonde
# report, the portal prints zero where it has no value, and none of these can be zero
# for a balloon that flew.
PILOT_MEASURED_COLUMNS = (
    "flight_duration_minutes",
    "maximum_height_km",
    "rate_of_ascent",
    "last_vertical_angle_degrees",
)

# Columns of the pilot balloon report that pass through as printed. Zero is a real
# reading for cloud amount, so a zero here cannot be told from a missing value and this
# module does not try.
PILOT_REPORTED_COLUMNS = (
    "visibility",
    "cloud_total",
    "cloud_low",
    "low_cloud_height_actual",
    "low_cloud_height_estimated",
)

MONTH_LABELS = ("Jan", "Feb", "Mar", "Apr", "May", "June", "July", "Aug", "Sep", "Oct",
                "Nov", "Dec")

IST_OFFSET = timedelta(hours=5, minutes=30)

_CELL = re.compile(r"<t[dh][^>]*>(.*?)</t[dh]>", re.S | re.I)
_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S | re.I)
_SCRIPT = re.compile(r"<(script|style)[^>]*>.*?</\1>", re.S | re.I)
_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")
_OPEN_ROW = re.compile(r"<tr[^>]*>", re.I)
# A cell of the average burst height reports: the number of bursts, then the average.
_COUNT_AND_AVERAGE = re.compile(r"\d+\s*/\s*(\d+(?:\.\d+)?)")
_REPORT_DATE = re.compile(r"\d{2}/\d{2}/\d{4}")
_STATION_CODE = re.compile(
    r"Daily100hPaAnalysisValues\.php\?station=([^&'\"]+)[^>]*>([^<]+)</a>", re.I)
_GROUND_CAPTION = re.compile(r"Live Report\s+(\d{2}/\d{2}/\d{4})\s+(\d{4})\s+UTC")
_STATISTICS_HEADING = re.compile(r"Monitoring System\s+(.*?)\s+Live Report", re.S)
_HEADING_SLOT = re.compile(r"\s*\[(\d{2}) UTC\]\s*")


def _rows(markup):
    """Splits report markup into rows of plain cell text.

    Args:
        markup: The text of one portal report.

    Returns:
        A list of rows, each a list of whitespace-collapsed cell strings.
    """
    body = _SCRIPT.sub("", markup)
    return [[_SPACE.sub(" ", html.unescape(_TAG.sub(" ", cell))).strip()
             for cell in _CELL.findall(row)]
            for row in _ROW.findall(body)]


def _number(text):
    """Reads one numeric cell, treating the report's zero as an absent measurement.

    The portal writes 0.0 rather than leaving a cell blank. No height, pressure or
    temperature in this report can legitimately be zero: an ascent that reached zero
    geopotential metres never happened, and the 100 hPa surface never sits at 0 degrees
    Celsius. Reporting those as measurements would misstate the record, so this function
    returns them as absent.

    Args:
        text: The cell's text.

    Returns:
        The value as a float, or None if the cell is blank, unreadable or zero.
    """
    try:
        value = float(text)
    except ValueError:
        return None
    return None if value == 0.0 else value


def _release_time(text):
    """Reads a release time written as four digits of IST clock time.

    Args:
        text: The cell's text, such as `0433`.

    Returns:
        A `datetime.time`, or None if the cell does not hold a valid clock time.
    """
    digits = text.strip()
    if not re.fullmatch(r"\d{3,4}", digits):
        return None
    digits = digits.zfill(4)
    hour, minute = int(digits[:2]), int(digits[2:])
    if hour > 23 or minute > 59:
        return None
    return time(hour, minute)


def _release_utc(day, hour, released):
    """Converts a release clock time in IST to an instant in UTC.

    The portal prints the clock time of a release and not its date. A station flying the
    00 UTC slot releases the previous evening in UTC, and one flying 12 UTC the same
    morning, so putting the clock time on the slot's own date and subtracting the IST
    offset is right for both. It is a day early for an 18 UTC flight released after
    midnight in India. This function therefore moves the result by a day when that
    brings it nearer the slot.

    Args:
        day: A `datetime.date` naming the observation date in UTC.
        hour: The observation hour in UTC.
        released: The release clock time in IST as a `datetime.time`.

    Returns:
        A naive `datetime.datetime` in UTC.
    """
    instant = datetime.combine(day, released) - IST_OFFSET
    lead = datetime.combine(day, time(hour)) - instant
    if lead > timedelta(hours=12):
        return instant + timedelta(days=1)
    if lead < timedelta(hours=-12):
        return instant - timedelta(days=1)
    return instant


def parse_flight_status(markup, day, hour):
    """Reads the flight status report for one observation slot.

    Args:
        markup: The text returned by `fetch.flight_status`.
        day: A `datetime.date` naming the observation date in UTC.
        hour: The slot hour in UTC, either 0 or 12.

    Returns:
        A list of dictionaries, one per station that appears in the report.
    """
    records = []
    section = None
    for row in _rows(markup):
        # A band heading stands alone on its own row, except for the first, which the
        # report tucks into the last cell of the column header.
        for cell in row:
            section = REPORT_SECTIONS.get(cell.removesuffix("-Nil-").strip(), section)
        if len(row) != 10 or not row[0] or row[0] == "Station":
            continue

        reason = row[9].strip().upper() or "NONE"
        measurements = dict(zip(MEASURED_COLUMNS, (_number(cell) for cell in row[2:9])))

        # A row with nothing in any measured column records an ascent that never
        # happened, and the portal fills its release column with the slot's own clock
        # time instead of a blank. Those clock times are genuine elsewhere: Patiala
        # released at 17:30 on 2026-09-10 and flew for 105 minutes.
        released = _release_time(row[1])
        if all(value is None for value in measurements.values()):
            released = None

        records.append({
            "observation_date": day,
            "observation_hour_utc": hour,
            "station_name": row[0].strip().upper(),
            "release_time_ist": released.strftime("%H:%M") if released else None,
            "release_time_utc": _release_utc(day, hour, released) if released else None,
            **measurements,
            "misda_reason": reason,
            "ascent_completed": reason == "NONE",
            "report_section": section,
        })
    return _one_row_per_station(records)


def _one_row_per_station(records):
    """Collapses stations the report lists more than once.

    The portal sometimes renders a station's row several times in one report. Most repeats
    carry identical figures and collapse without loss. A few disagree, and this function
    keeps the fullest of them: the row holding the most measurements, and the earliest of
    those when several tie.

    Args:
        records: Records from one report, in the order the report lists them.

    Returns:
        The records with one row per station, still in report order.
    """
    best = {}
    for record in records:
        measured = sum(record[column] is not None for column in MEASURED_COLUMNS)
        name = record["station_name"]
        if name not in best or measured > best[name][0]:
            best[name] = (measured, record)
    return [record for _, record in best.values()]


def parse_ground_status(markup):
    """Reads the ground equipment class recorded against each station.

    The report is a live snapshot of one slot, which its caption names, such as
    `Live Report 27/12/2026 0000 UTC`. This function returns that slot with the classes,
    so the caller can keep them off every other slot.

    Args:
        markup: The text returned by `fetch.ground_status`.

    Returns:
        A tuple of the observation date, the slot hour in UTC, and a dictionary mapping
        station names to equipment classes. The date and hour are None, and the
        dictionary empty, if the caption does not name a slot.
    """
    caption = _GROUND_CAPTION.search(_TAG.sub(" ", markup))
    if caption is None:
        return None, None, {}
    day = datetime.strptime(caption.group(1), "%d/%m/%Y").date()
    hour = int(caption.group(2)) // 100

    classes = {}
    for row in _rows(markup):
        # The report never closes its column header, so the header's sixteen cells run
        # into the first station's row. The station's own cells are the last eleven.
        row = row[-11:]
        if len(row) != 11 or not row[0] or _release_time(row[2]) is None:
            continue
        equipment = row[1].strip().upper()
        if equipment and equipment != "NONE":
            classes[row[0].strip().upper()] = equipment
    return day, hour, classes


def parse_consumable_stock(markup, day, hour=0):
    """Reads one edition of the consumable stock report for one date.

    A station that files no return at all appears as a single spanning cell rather than a
    row of figures, and this function skips it. That differs from a station which returns
    zero, and which the table records as zero.

    Args:
        markup: The text returned by `fetch.consumable_stock`.
        day: A `datetime.date` naming the report date.
        hour: The edition, either 0 or 12.

    Returns:
        A list of dictionaries, one per station, holding all thirteen stock columns.
    """
    records = []
    for row in _rows(markup):
        if len(row) != len(COMMODITY_COLUMNS) + 1 or not row[0] or row[0] == "Station":
            continue
        record = {"report_date": day, "report_hour_utc": hour,
                  "station_name": row[0].strip().upper()}
        for column, cell in zip(COMMODITY_COLUMNS, row[1:]):
            try:
                # Keep a zero. It is a real return, not a missing value, and it is why
                # the flight status report shows that station failing every morning.
                record[column] = int(float(cell))
            except ValueError:
                record[column] = None
        records.append(record)
    # The portal repeats a station's row here too, always with identical figures.
    return list({record["station_name"]: record for record in records}.values())


def parse_network_roster(markup):
    """Reads the list of stations in the radiosonde and radiowind network.

    Args:
        markup: The text returned by `fetch.network_roster`.

    Returns:
        A sorted list of station names.
    """
    names = set()
    for row in _rows(markup):
        if len(row) != 1:
            continue
        name = row[0].strip().upper()
        if re.fullmatch(r"[A-Z][A-Z .'&/-]{2,}", name) and name not in PAGE_FURNITURE:
            names.add(name)
    return sorted(names)


def _integer(text):
    """Reads one whole-number cell.

    Args:
        text: The cell's text.

    Returns:
        The value as an integer, or None if the cell does not hold a number.
    """
    try:
        return int(float(text))
    except ValueError:
        return None


def parse_pilot_flight_status(markup, day, hour):
    """Reads the pilot balloon report for one observation slot.

    The report lists the whole network and marks a station that filed nothing with
    `[*]`. This function returns only the stations that filed.

    Args:
        markup: The text returned by `fetch.pilot_flight_status`.
        day: A `datetime.date` naming the observation date in UTC.
        hour: The slot hour in UTC.

    Returns:
        A list of dictionaries, one per station that filed a report.
    """
    records = {}
    for row in _rows(markup):
        if len(row) != 14 or not row[0] or row[0] == "Station":
            continue
        released = _release_time(row[1])
        record = {
            "observation_date": day,
            "observation_hour_utc": hour,
            "station_name": row[0].strip().upper(),
            "release_time_ist": released.strftime("%H:%M") if released else None,
            # The ascent number and balloon type are labels rather than measurements,
            # and the report prints zero where a station gave none.
            "ascent_number": _integer(row[2]) or None,
            "balloon_type": _integer(row[3]) or None,
        }
        record.update(zip(PILOT_MEASURED_COLUMNS, (_number(cell) for cell in row[4:8])))
        record.update(zip(PILOT_REPORTED_COLUMNS, (_integer(cell) for cell in row[8:13])))
        record["reason"] = row[13].strip().upper() or None
        # The report repeats a station now and then. The first listing stands.
        records.setdefault(record["station_name"], record)
    return list(records.values())


def parse_radiosonde_station_codes(markup):
    """Reads the portal's code for each station out of the 100 hPa analysis page.

    Args:
        markup: The text returned by `fetch.radiosonde_station_codes`.

    Returns:
        A dictionary mapping station names to codes such as `rsdelhi`.
    """
    codes = {}
    for code, name in _STATION_CODE.findall(markup):
        name = name.strip().upper()
        if name and name not in PAGE_FURNITURE:
            codes[name] = code
    return codes


def parse_radiosondes_used(markup, station):
    """Reads one station's record of the radiosonde types its ascents used.

    Each row of the report is one ascent, with a count under each radiosonde type and a
    dash where the count is nothing. This function keeps the rows that carry at least
    one count. The rest say only that the ascent reached 100 hPa, which the flight
    status report already records.

    Args:
        markup: The text returned by `fetch.radiosondes_used`.
        station: The station's name as the portal spells it.

    Returns:
        A list of dictionaries, one per ascent with a radiosonde type on record.
    """
    records = {}
    for row in _rows(markup):
        if len(row) != 9 or not _REPORT_DATE.fullmatch(row[0]):
            continue
        counts = [_integer(cell) for cell in row[2:7]]
        if not any(counts) or not re.fullmatch(r"\d{4}", row[1]):
            continue
        key = (datetime.strptime(row[0], "%d/%m/%Y").date(), int(row[1]) // 100)
        # A few ascents appear twice. The listing with the most radiosondes stands.
        if key in records and sum(filter(None, counts)) <= sum(
                filter(None, (records[key][column] for column in RADIOSONDE_COLUMNS))):
            continue
        records[key] = {
            "observation_date": key[0],
            "observation_hour_utc": key[1],
            "station_name": station,
            **dict(zip(RADIOSONDE_COLUMNS, counts)),
        }
    return list(records.values())


def parse_coded_messages(markup, part):
    """Reads one part of the coded upper-air messages for the most recent slot.

    Args:
        markup: The text returned by `fetch.coded_messages`.
        part: The part the page holds, one of `fetch.MESSAGE_PARTS`.

    Returns:
        A list of dictionaries, one per station, holding the message as the station
        typed it.
    """
    records = {}
    for row in _rows(markup):
        if len(row) != 3 or not row[0] or not row[2]:
            continue
        try:
            filed = datetime.strptime(row[1], "%d/%m/%Y %H%M")
        except ValueError:
            continue
        record = {
            "observation_date": filed.date(),
            "observation_hour_utc": filed.hour,
            "station_name": row[0].strip().upper(),
            "part": part,
            "message": row[2],
        }
        records[(record["observation_date"], record["observation_hour_utc"],
                 record["station_name"])] = record
    return list(records.values())


def parse_statistics_heading(markup):
    """Reads which statistic and slot a monthly statistics report says it covers.

    The report is requested by number, and the number alone says nothing about what
    comes back. The heading the report prints above its table is the only statement of
    what the figures are.

    Args:
        markup: The text returned by `fetch.monthly_statistics`.

    Returns:
        A tuple of the heading with its slot removed, such as `Number of Ascents - Cause
        of Termination - Signal Failed`, and the slot hour. Both are None if the report
        has no such heading.
    """
    text = _SPACE.sub(" ", html.unescape(_TAG.sub(" ", _SCRIPT.sub("", markup))))
    heading = _STATISTICS_HEADING.search(text)
    slot = _HEADING_SLOT.search(heading.group(1)) if heading else None
    if slot is None:
        return None, None
    return _HEADING_SLOT.sub(" ", heading.group(1)).strip(), int(slot.group(1))


def _statistic_value(text):
    """Reads one cell of a monthly statistics report.

    Most reports print one number in a cell. The two reports of average burst height
    print the number of bursts, a slash and then the average, as in `27/17136.6`. That
    count is the figure the balloon-burst reports print for the same station and month,
    so this function keeps the average and drops the count.

    Args:
        text: The cell's text.

    Returns:
        The figure as a float, or None if the cell is blank or its figure is zero.

    Raises:
        ValueError: The cell holds something other than a number or a count and an
            average.
    """
    if not text:
        return None
    paired = _COUNT_AND_AVERAGE.fullmatch(text)
    value = float(paired.group(1) if paired else text)
    return None if value == 0.0 else value


def parse_monthly_statistics(markup, year):
    """Reads one monthly statistics report.

    The report never closes its rows, so this function splits the markup where each row
    opens. It lists some station names twice, with different figures, and says nothing
    about what sets the two listings apart, so each record carries the number of its
    listing. A row without a station name cannot be attributed and is left out, and so
    is a month whose figure is zero, which is how the report prints a month with
    nothing to count.

    Args:
        markup: The text returned by `fetch.monthly_statistics`.
        year: The calendar year the report was requested for.

    Returns:
        A list of dictionaries, one per station listing and month with a figure. The
        list is empty if the report's column headings are not the twelve months of
        `year`.

    Raises:
        ValueError: A cell holds text this function cannot read as a figure. Leaving
            such a cell out would pass off a report in an unfamiliar layout as a
            report with nothing to count.
    """
    body = _SCRIPT.sub("", markup)
    rows = [[_SPACE.sub(" ", html.unescape(_TAG.sub(" ", cell))).strip()
             for cell in _CELL.findall(chunk)] for chunk in _OPEN_ROW.split(body)]
    expected = [f"{label}'{year % 100:02d}" for label in MONTH_LABELS]
    records, listings, headed = [], {}, False
    for row in rows:
        if row[:13] == ["STATION", *expected]:
            headed = True
            continue
        if not headed or len(row) < 13 or not row[0]:
            continue
        name = row[0].upper()
        listings[name] = listings.get(name, 0) + 1
        for month, cell in enumerate(row[1:13], 1):
            try:
                value = _statistic_value(cell)
            except ValueError:
                raise ValueError(f"{name}, month {month}: cannot read {cell!r}") from None
            if value is not None:
                records.append({
                    "month": datetime(year, month, 1).date(),
                    "station_name": name,
                    "station_listing": listings[name],
                    "value": value,
                })
    return records
