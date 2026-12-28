"""Command line entry point for building and updating the dataset.

Run `backfill` to walk the portal's archive from 2008 forward. It skips any report the
dataset already holds, so you can interrupt it and restart where it stopped. Run `update`
to re-read a short trailing window, which keeps the most recent slots accurate: the portal
fills a slot in through the Indian morning, so a day's first report is not its final one.
Run `statistics` to read the monthly statistics reports, which are too slow to belong in
either of the others.

This module alone knows where the dataset lands and what state it keeps.
"""

import argparse
import json
from collections import namedtuple
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path

import polars as pl

import fetch
import parse
import stations

DATA = Path("data")
MANIFEST = DATA / "manifest.json"

# How many days back `update` re-reads. The 00 UTC report is still filling in during the
# Indian morning, and late corrections to the previous day are common.
UPDATE_DAYS = 3

# How many days back `update` re-reads the radiosonde type reports. Stations enter the
# type well after the flight, and one request a station covers any span, so a wide
# window costs nothing extra.
RADIOSONDE_UPDATE_DAYS = 30

# How many reports a run holds in memory before writing. See `_checkpoint`.
CHECKPOINT_REPORTS = 500

# The portal answers concurrent requests without slowing down, and its stock report takes
# about twelve seconds a page, so reading one report at a time would run for days. Six
# workers hold the combined rate below one request a second.
WORKERS = 6

# One report the portal files by date and hour, and the table its rows belong to.
Report = namedtuple("Report", "table day hour")

SLOT_KEYS = ("observation_date", "observation_hour_utc", "station_name")

KEYS = {
    "ascents": SLOT_KEYS,
    "consumables": ("report_date", "report_hour_utc", "station_name"),
    "pilot_ascents": SLOT_KEYS,
    "radiosondes": SLOT_KEYS,
    "coded_messages": (*SLOT_KEYS, "part"),
    "monthly_statistics": ("month", "observation_hour_utc", "statistic", "station_name",
                           "station_listing"),
}

# The tables `backfill` and `update` maintain, in the order a run reads them.
TABLES = ("ascents", "consumables", "pilot_ascents", "radiosondes", "coded_messages")

# Columns the portal serves only while a slot is its latest. A later read of the same
# slot comes back without them, and must not blank what an earlier read captured.
KEPT = {"ascents": ("ground_equipment",)}

# The monthly statistics this dataset keeps: the number the portal's menu requests each
# one by, and the heading the report prints, less its slot. The portal offers 48. These
# are the ones the ascents table cannot reproduce, because the daily reports never say
# why a flight ended, how many radiosondes a station rejected, or how much
# hydrogen-making chemical it used. A report is saved only if it comes back under the
# heading given here, so a renumbered menu cannot file figures under the wrong name.
STATISTICS = {
    "termination_balloon_burst_radiosonde":
        (95, "Number of Balloon Bursts Radiosonde Ascents"),
    "termination_balloon_burst_radiowind":
        (98, "Number of Balloon Bursts Radiowind Ascents"),
    "termination_pressure_range_over":
        (128, "Number of Ascents - Cause of Termination - Pressure Range Over"),
    "termination_signal_failed":
        (131, "Number of Ascents - Cause of Termination - Signal Failed"),
    "termination_data_doubtful":
        (134, "Number of Ascents - Cause of Termination - Data Doubtfull"),
    "termination_met_element_failed":
        (137, "Number of Ascents - Cause of Termination - Met Element Failed"),
    "termination_others":
        (140, "Number of Ascents - Cause of Termination - Others"),
    "mean_burst_height_radiosonde_gpm":
        (17, "Average Balloon Burst Heights [Radiosonde-gpm] Ascents"),
    "mean_burst_height_radiowind_km":
        (32, "Average Balloon Burst Heights [Radiowind-kms] Ascents"),
    "radiosondes_used":
        (59, "Number of Instruments Used [mk3, mk4, gps]"),
    "radiosondes_rejected":
        (56, "Number of Rejected Instruments [mk3, mk4, gps]"),
    "caustic_soda_consumed":
        (20, "Consumption of Chemical -Caustic Soda"),
    "ferro_silicon_consumed":
        (23, "Consumption of Chemical -Ferrosilicon"),
}

_SLOT = {"observation_date": pl.Date, "observation_hour_utc": pl.Int8,
         "station_name": pl.String}

SCHEMAS = {
    "ascents": {
        **_SLOT,
        "wmo_id": pl.Int64,
        "release_time_ist": pl.String,
        "release_time_utc": pl.Datetime("us"),
        "flight_duration_minutes": pl.Float64,
        "radiosonde_maximum_height_pressure_hpa": pl.Float64,
        "radiosonde_maximum_height_gpm": pl.Float64,
        "radiowind_maximum_height_pressure_hpa": pl.Float64,
        "radiowind_maximum_height_km": pl.Float64,
        "height_at_100_hpa_gpm": pl.Float64,
        "temperature_at_100_hpa_celsius": pl.Float64,
        "misda_reason": pl.String,
        "ascent_completed": pl.Boolean,
        "report_section": pl.String,
        "ground_equipment": pl.String,
    },
    "consumables": {
        "report_date": pl.Date,
        "report_hour_utc": pl.Int8,
        "station_name": pl.String,
        **{column: pl.Int64 for column in parse.COMMODITY_COLUMNS},
    },
    "pilot_ascents": {
        **_SLOT,
        "release_time_ist": pl.String,
        "ascent_number": pl.Int64,
        "balloon_type": pl.Int64,
        **{column: pl.Float64 for column in parse.PILOT_MEASURED_COLUMNS},
        **{column: pl.Int64 for column in parse.PILOT_REPORTED_COLUMNS},
        "reason": pl.String,
    },
    "radiosondes": {
        **_SLOT,
        **{column: pl.Int64 for column in parse.RADIOSONDE_COLUMNS},
    },
    "coded_messages": {**_SLOT, "part": pl.String, "message": pl.String},
    "monthly_statistics": {
        "month": pl.Date,
        "observation_hour_utc": pl.Int8,
        "statistic": pl.String,
        "station_name": pl.String,
        "station_listing": pl.Int8,
        "value": pl.Float64,
    },
}


def load_manifest():
    """Reads the record of reports already fetched.

    Returns:
        A dictionary mapping a report key to the time it was last fetched.
    """
    return json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {}


def save_manifest(manifest):
    """Writes the record of reports already fetched.

    Args:
        manifest: The dictionary to write.
    """
    DATA.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(manifest, indent=0, sort_keys=True))


def _upsert(frame, path, keys, keep=()):
    """Merges rows into a Parquet file, replacing any that share a key.

    Args:
        frame: The rows to write.
        path: The file to merge into.
        keys: The columns that identify a row.
        keep: Columns the portal serves only for a while. Where a new row has no value
            in one of them, the row it replaces passes its value on.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        existing = pl.read_parquet(path)
        if keep:
            frame = frame.join(existing.select(*keys, *keep), on=list(keys), how="left",
                               suffix="_existing")
            frame = frame.with_columns(
                pl.coalesce(column, f"{column}_existing").alias(column) for column in keep
            ).drop(f"{column}_existing" for column in keep)
        kept = existing.join(frame.select(keys).unique(), on=list(keys), how="anti")
        frame = pl.concat([kept, frame], how="diagonal")
    frame.sort(list(keys)).write_parquet(path)


def write_table(frame, name, keys, keep=()):
    """Merges rows into a table and writes both of its published forms.

    Each table is one Parquet file and one CSV file. This function writes the CSV from
    the merged Parquet contents rather than maintaining it separately, so the two cannot
    drift apart.

    Args:
        frame: The rows to write.
        name: The table name, such as `ascents`.
        keys: The columns that identify a row.
        keep: Columns whose existing values survive a new row that lacks them.
    """
    path = DATA / f"{name}.parquet"
    _upsert(frame, path, keys, keep)
    pl.read_parquet(path).write_csv(DATA / f"{name}.csv")


def _ascent_frame(records, registry, ground):
    """Assembles one slot's ascents into a typed frame.

    Args:
        records: Dictionaries returned by `parse.parse_flight_status`.
        registry: Station names mapped to WMO numbers.
        ground: The tuple returned by `parse.parse_ground_status`.

    Returns:
        A polars DataFrame matching the ascents schema.
    """
    ground_day, ground_hour, classes = ground
    for record in records:
        # The ground equipment report describes one slot. Attaching it to any other
        # would assert something the source never said.
        described = (record["observation_date"], record["observation_hour_utc"]) == (
            ground_day, ground_hour)
        record["ground_equipment"] = classes.get(record["station_name"]) if described else None
        record["wmo_id"] = registry.get(record["station_name"])
    return pl.DataFrame(records, schema=SCHEMAS["ascents"])


def _reported_stations():
    """Lists the station names that have a row in the ascents table.

    Returns:
        A list of station names, empty if the table does not exist yet.
    """
    path = DATA / "ascents.parquet"
    if not path.exists():
        return []
    return pl.read_parquet(path, columns=["station_name"])["station_name"].unique().to_list()


def _manifest_key(report):
    """Names a report in the manifest.

    The keys for ascents and for the 00 UTC stock report predate the other tables, and
    keep their original form so that an existing manifest stays valid.

    Args:
        report: A `Report`.

    Returns:
        A string such as `20260908-00`, `20260908-stock12` or `20260908-06-pilot`.
    """
    if report.table == "ascents":
        return f"{report.day:%Y%m%d}-{report.hour:02d}"
    if report.table == "consumables":
        return f"{report.day:%Y%m%d}-stock" + (f"{report.hour:02d}" if report.hour else "")
    return f"{report.day:%Y%m%d}-{report.hour:02d}-pilot"


def _reports(start, end, tables):
    """Lists every dated report in a date range.

    Args:
        start: The first date, inclusive.
        end: The last date, inclusive.
        tables: The tables to list reports for.

    Yields:
        `Report` tuples, a day at a time.
    """
    day = start
    while day <= end:
        if "ascents" in tables:
            for hour in fetch.SLOTS:
                yield Report("ascents", day, hour)
        if "consumables" in tables:
            for hour in fetch.STOCK_EDITIONS:
                yield Report("consumables", day, hour)
        if "pilot_ascents" in tables and day >= fetch.PILOT_ARCHIVE_START:
            for hour in fetch.PILOT_SLOTS:
                yield Report("pilot_ascents", day, hour)
        day += timedelta(days=1)


def _read_report(client, report):
    """Requests one dated report.

    Args:
        client: An open `httpx.Client`.
        report: A `Report`.

    Returns:
        A tuple of the report, its markup or None, and the error that stopped the request
        or None.
    """
    request = {
        "ascents": fetch.flight_status,
        "consumables": fetch.consumable_stock,
        "pilot_ascents": fetch.pilot_flight_status,
    }[report.table]
    try:
        return report, request(client, report.day, report.hour), None
    except RuntimeError as error:
        return report, None, error


def _report_frame(report, markup, registry, ground):
    """Interprets one dated report as a typed frame.

    Args:
        report: A `Report`.
        markup: The report's markup.
        registry: Station names mapped to WMO numbers.
        ground: The tuple returned by `parse.parse_ground_status`.

    Returns:
        A tuple of a polars DataFrame, or None if the report holds no rows, and a short
        description of what the report held.
    """
    if report.table == "ascents":
        records = parse.parse_flight_status(markup, report.day, report.hour)
        flown = sum(record["ascent_completed"] for record in records)
        frame = _ascent_frame(records, registry, ground) if records else None
        return frame, f"{len(records)} rows, {flown} completed"
    if report.table == "consumables":
        records = parse.parse_consumable_stock(markup, report.day, report.hour)
    else:
        records = parse.parse_pilot_flight_status(markup, report.day, report.hour)
    frame = pl.DataFrame(records, schema=SCHEMAS[report.table]) if records else None
    return frame, f"{len(records)} rows"


def run(start, end, limit, skip_recorded, tables, radiosonde_start):
    """Fetches every report in a date range and writes the result.

    Args:
        start: The first observation date, inclusive.
        end: The last observation date, inclusive.
        limit: If non-zero, stop after this many dated reports, and after this many
            stations' radiosonde type reports.
        skip_recorded: Whether to pass over reports already in the manifest.
        tables: The tables to fetch.
        radiosonde_start: The first date to ask the radiosonde type reports for.
    """
    client = fetch.new_client()
    manifest = load_manifest()

    wmo, ground = {}, (None, None, {})
    if "ascents" in tables:
        roster = parse.parse_network_roster(fetch.network_roster(client))
        registry = stations.build_registry(roster, stations.read_igra_list(),
                                           _reported_stations())
        stations.write_stations(registry, DATA)
        wmo = dict(zip(registry["station_name"], registry["wmo_id"]))
        print(f"registry: {registry.height} stations, "
              f"{registry.filter(registry['latitude'].is_not_null()).height} located")

        # The ground equipment report ignores its date parameter and describes only the
        # latest slot, so read it once and attach it to that slot alone.
        try:
            ground = parse.parse_ground_status(fetch.ground_status(client))
        except RuntimeError as error:
            print(f"ground equipment: SKIPPED ({error})")

    reports = list(_reports(start, end, tables))
    if skip_recorded:
        reports = [r for r in reports if _manifest_key(r) not in manifest]
    if limit:
        reports = reports[:limit]

    frames, fetched = {}, {}
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        pages = pool.map(lambda report: _read_report(client, report), reports)
        for index, (report, markup, error) in enumerate(pages, 1):
            key = _manifest_key(report)
            if error is not None:
                print(f"[{index}/{len(reports)}] {key}: SKIPPED ({error})")
                continue
            frame, held = _report_frame(report, markup, wmo, ground)
            if frame is not None:
                frames.setdefault(report.table, []).append(frame)
            print(f"[{index}/{len(reports)}] {key}: {held}")
            fetched[key] = datetime.now().isoformat(timespec="seconds")

            # Each table is a single file, so rewriting it after every report would
            # dominate a long backfill. The loop holds rows until a checkpoint and
            # advances the manifest only after they reach disk, so an interrupted run
            # re-reads at most this many reports.
            if index % CHECKPOINT_REPORTS == 0:
                _checkpoint(frames, manifest, fetched)
    _checkpoint(frames, manifest, fetched)

    if "radiosondes" in tables:
        _read_radiosondes(client, radiosonde_start, end, limit)
    if "coded_messages" in tables:
        _read_coded_messages(client)
    client.close()


def _read_radiosondes(client, start, end, limit):
    """Fetches every station's radiosonde type report and writes the result.

    The portal links each station on its current roster to a report under a code such as
    `rsdelhi`. A station that has left the roster keeps its report but loses the link, so
    for any other name in the ascents table this function forms the code the same way.

    Args:
        client: An open `httpx.Client`.
        start: The first date to ask for.
        end: The last date to ask for.
        limit: If non-zero, stop after this many stations.
    """
    try:
        codes = parse.parse_radiosonde_station_codes(fetch.radiosonde_station_codes(client))
    except RuntimeError as error:
        print(f"radiosondes: SKIPPED ({error})")
        return
    for name in _reported_stations():
        codes.setdefault(name, "rs" + name.lower().replace(" ", ""))
    names = sorted(codes)[:limit] if limit else sorted(codes)

    def read(name):
        try:
            return name, fetch.radiosondes_used(client, codes[name], start, end), None
        except RuntimeError as error:
            return name, None, error

    frames = []
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for index, (name, markup, error) in enumerate(pool.map(read, names), 1):
            if error is not None:
                print(f"[{index}/{len(names)}] radiosondes {name}: SKIPPED ({error})")
                continue
            records = parse.parse_radiosondes_used(markup, name)
            if records:
                frames.append(pl.DataFrame(records, schema=SCHEMAS["radiosondes"]))
            print(f"[{index}/{len(names)}] radiosondes {name}: {len(records)} rows")
    if frames:
        write_table(pl.concat(frames), "radiosondes", KEYS["radiosondes"])


def _read_coded_messages(client):
    """Fetches the coded messages for the portal's latest slot and writes the result.

    Args:
        client: An open `httpx.Client`.
    """
    records = []
    for part in fetch.MESSAGE_PARTS:
        try:
            found = parse.parse_coded_messages(fetch.coded_messages(client, part), part)
        except RuntimeError as error:
            print(f"coded messages {part}: SKIPPED ({error})")
            continue
        print(f"coded messages {part}: {len(found)} rows")
        records.extend(found)
    if records:
        write_table(pl.DataFrame(records, schema=SCHEMAS["coded_messages"]),
                    "coded_messages", KEYS["coded_messages"])


def run_statistics(first_year, last_year, limit):
    """Fetches the monthly statistics reports and writes the result.

    Each request covers one statistic, one slot and one calendar year, and takes the
    portal two to three minutes, so this function sends them one at a time. It skips any
    report the manifest records. A report for the current year is still changing, so it
    is never recorded there and every run reads it again.

    Args:
        first_year: The first calendar year to cover.
        last_year: The last calendar year to cover.
        limit: If non-zero, stop after this many reports.
    """
    client = fetch.new_client()
    manifest = load_manifest()
    wanted = [(name, hour, year)
              for name in STATISTICS
              for hour in (0, 12)
              for year in range(first_year, last_year + 1)]
    wanted = [(name, hour, year) for name, hour, year in wanted
              if year == date.today().year
              or f"statistics-{name}-{hour:02d}-{year}" not in manifest]
    if limit:
        wanted = wanted[:limit]

    for index, (name, hour, year) in enumerate(wanted, 1):
        key = f"statistics-{name}-{hour:02d}-{year}"
        number, heading = STATISTICS[name]
        try:
            markup = fetch.monthly_statistics(client, number, hour, year)
        except RuntimeError as error:
            print(f"[{index}/{len(wanted)}] {key}: SKIPPED ({error})", flush=True)
            continue
        printed = parse.parse_statistics_heading(markup)
        if printed != (heading, hour):
            print(f"[{index}/{len(wanted)}] {key}: SKIPPED (the report is headed "
                  f"{printed[0]!r} for slot {printed[1]})", flush=True)
            continue
        try:
            records = parse.parse_monthly_statistics(markup, year)
        except ValueError as error:
            print(f"[{index}/{len(wanted)}] {key}: SKIPPED ({error})", flush=True)
            continue
        for record in records:
            record["observation_hour_utc"] = hour
            record["statistic"] = name
        print(f"[{index}/{len(wanted)}] {key}: {len(records)} rows", flush=True)
        if records:
            write_table(pl.DataFrame(records, schema=SCHEMAS["monthly_statistics"]),
                        "monthly_statistics", KEYS["monthly_statistics"])
        if year < date.today().year:
            manifest[key] = datetime.now().isoformat(timespec="seconds")
            save_manifest(manifest)
    client.close()


def _checkpoint(frames, manifest, fetched):
    """Writes buffered rows to disk and records the reports they came from.

    Args:
        frames: Lists of frames by table name, emptied by this call.
        manifest: The manifest to update and save.
        fetched: Report keys and fetch times to fold into the manifest, emptied by this
            call.
    """
    for table, held in frames.items():
        write_table(pl.concat(held, how="diagonal"), table, KEYS[table],
                    keep=KEPT.get(table, ()))
    if fetched:
        manifest.update(fetched)
        save_manifest(manifest)
    frames.clear()
    fetched.clear()


def main():
    """Parses arguments and runs the requested command."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["backfill", "update", "statistics"])
    parser.add_argument("--start", type=date.fromisoformat,
                        help="first observation date, ISO format")
    parser.add_argument("--days", type=int, default=0,
                        help="number of days to cover from the start date")
    parser.add_argument("--limit", type=int, default=0,
                        help="stop after this many reports")
    parser.add_argument("--tables", nargs="+", choices=TABLES, default=TABLES,
                        help="tables to fetch, all of them by default")
    args = parser.parse_args()

    today = date.today()
    if args.command == "statistics":
        first = args.start.year if args.start else fetch.ARCHIVE_START.year
        run_statistics(first, today.year, args.limit)
        return
    if args.command == "backfill":
        start = args.start or fetch.ARCHIVE_START
        end = start + timedelta(days=args.days - 1) if args.days else today
        radiosonde_start = start
    else:
        days = args.days or UPDATE_DAYS
        start = args.start or today - timedelta(days=days - 1)
        end = min(start + timedelta(days=days - 1), today)
        radiosonde_start = min(start, end - timedelta(days=RADIOSONDE_UPDATE_DAYS - 1))

    run(start, min(end, today), args.limit, args.command == "backfill", args.tables,
        radiosonde_start)


if __name__ == "__main__":
    main()
