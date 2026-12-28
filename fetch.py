"""HTTP access to the India Meteorological Department upper-air monitoring portal.

IMD's Upper Air Instruments Division operates the portal at https://ddgmui.imd.gov.in/ual.
It requires no authentication, carries no documentation, and IMD's main site does not link
to it. Every function here returns the page markup unchanged; `parse` interprets it.
"""

import time
from datetime import date

import httpx

BASE = "https://ddgmui.imd.gov.in/ual2"

# Observation slots the portal files radiosonde ascents under. Every station attempts
# 00 UTC year round. A subset also attempts 12 UTC, and several of those stations fly it
# only in summer. A few stations have flown 06 and 18 UTC as well, in 2010 and from 2016
# to 2019, so those slots are read too although most of them hold nothing.
SLOTS = (0, 6, 12, 18)

# Editions of the consumable stock report. A station files one with each of its two
# routine ascents.
STOCK_EDITIONS = (0, 12)

# Observation slots of the pilot balloon network.
PILOT_SLOTS = (0, 6, 12, 18)

# Earliest month the portal holds pilot balloon reports for. Its own monthly counts show
# none before April 2016.
PILOT_ARCHIVE_START = date(2016, 4, 1)

# The parts of a coded upper-air message, in the order of the portal's `option`
# parameter. The last page carries the PILOT message, parts PPAA to PPDD together.
MESSAGE_PARTS = ("TTAA", "TTBB", "TTCC", "TTDD", "PILOT")

# Earliest year the portal serves. Regular reports start on 2008-08-01, after four rows
# from Bangalore in January 2008. A request for 2007 or earlier returns the report
# scaffolding and no station rows.
ARCHIVE_START = date(2008, 1, 1)

# Delay between requests. A complete backfill sends about 57,000 of them to a small
# departmental server, so this stays in place.
REQUEST_DELAY_SECONDS = 1.5

RETRY_ATTEMPTS = 6

# The monthly statistics report runs for two to three minutes a page. It gets a longer
# timeout and a single retry, because every abandoned request leaves the portal running
# a query nobody is waiting for.
SLOW_TIMEOUT_SECONDS = 600
SLOW_RETRY_ATTEMPTS = 2

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,*/*",
    "Referer": "https://ddgmui.imd.gov.in/ual",
}


def slot_parameter(day, hour):
    """Formats an observation slot as the portal's `d` query parameter.

    Args:
        day: A `datetime.date` naming the observation date in UTC.
        hour: The slot hour in UTC.

    Returns:
        A twelve-character `YYYYMMDDHHMM` string.
    """
    return f"{day:%Y%m%d}{hour:02d}00"


def new_client():
    """Opens an HTTP client configured for the portal.

    The portal presents a certificate that fails to validate against the public trust
    store, so this client skips verification. The connection carries no credentials and
    the portal publishes its reports for unrestricted use, which limits the risk to the
    integrity of a public report.

    Returns:
        An `httpx.Client` that callers are responsible for closing.
    """
    return httpx.Client(timeout=120, headers=HEADERS, verify=False, follow_redirects=True)


# How a page that arrived whole ends, once its whitespace is collapsed.
PAGE_END = "</html>"

# How the radiosonde type report ends when it has no ascents to list. It stops after
# the page footer and never closes the document.
EMPTY_REPORT_END = "webmaster</font></a> </td> </tr> </table>"


def _get(client, path, params=None, timeout=None, attempts=RETRY_ATTEMPTS,
         endings=(PAGE_END,)):
    """Requests one page, retrying with an exponential delay.

    The portal sometimes stops sending partway through a page and still answers 200, so
    this function accepts a page only if it runs to one of the expected endings.

    Args:
        client: An open `httpx.Client`.
        path: The page name below `BASE`, such as `DailyFlightStatusReportLive.php`.
        params: An optional mapping of query parameters.
        timeout: Seconds to wait for the page, or None for the client's own timeout.
        attempts: How many times to request the page before giving up.
        endings: Lowercase text, any one of which a whole page ends with.

    Returns:
        The response body as text.

    Raises:
        RuntimeError: If every attempt fails.
    """
    options = {} if timeout is None else {"timeout": timeout}
    for attempt in range(attempts):
        time.sleep(REQUEST_DELAY_SECONDS)
        try:
            response = client.get(f"{BASE}/{path}", params=params, **options)
            tail = " ".join(response.text[-400:].lower().split())
            if response.status_code == 200 and tail.endswith(endings):
                return response.text
        except httpx.HTTPError:
            pass
        time.sleep(min(60, 2 ** attempt))
    raise RuntimeError(f"failed after retries: {path}")


def flight_status(client, day, hour):
    """Retrieves the flight status report for one observation slot.

    This is the report that carries release time, flight duration, the height and pressure
    at which each instrument stopped reporting, and the reason recorded against ascents
    that produced no data.

    Args:
        client: An open `httpx.Client`.
        day: A `datetime.date` naming the observation date in UTC.
        hour: The slot hour in UTC, one of `SLOTS`.

    Returns:
        The report markup as text.

    Raises:
        RuntimeError: If the request fails after every retry.
    """
    return _get(client, "DailyFlightStatusReportLive.php",
                {"d": slot_parameter(day, hour)})


def consumable_stock(client, day, hour=0):
    """Retrieves one edition of the consumable stock report for one date.

    Args:
        client: An open `httpx.Client`.
        day: A `datetime.date` naming the report date.
        hour: The edition, either 0 or 12, named for the ascent it is filed with.

    Returns:
        The report markup as text.

    Raises:
        RuntimeError: If the request fails after every retry.
    """
    return _get(client, "DailyStockReportLive.php", {"d": slot_parameter(day, hour)})


def ground_status(client):
    """Retrieves the ground equipment report for the most recent slot.

    This endpoint accepts a `d` parameter but ignores it: a request for a date in 2023
    returns the same content as a request for today. The report is a live snapshot, so
    you cannot backfill it.

    Args:
        client: An open `httpx.Client`.

    Returns:
        The report markup as text.

    Raises:
        RuntimeError: If the request fails after every retry.
    """
    return _get(client, "DailyGndFlightStatusReportLive.php")


def network_roster(client):
    """Retrieves the list of stations in the radiosonde and radiowind network.

    Args:
        client: An open `httpx.Client`.

    Returns:
        The roster markup as text.

    Raises:
        RuntimeError: If the request fails after every retry.
    """
    return _get(client, "rsrwnetwork.php")


def pilot_flight_status(client, day, hour):
    """Retrieves the pilot balloon report for one observation slot.

    Args:
        client: An open `httpx.Client`.
        day: A `datetime.date` naming the observation date in UTC.
        hour: The slot hour in UTC: 0, 6, 12 or 18.

    Returns:
        The report markup as text.

    Raises:
        RuntimeError: If the request fails after every retry.
    """
    return _get(client, "pbo/pbnewformatDailyFlightStatusReportLive.php",
                {"r": 1, "d": slot_parameter(day, hour)})


def radiosonde_station_codes(client):
    """Retrieves the page that links each station to its radiosonde type report.

    Args:
        client: An open `httpx.Client`.

    Returns:
        The page markup as text.

    Raises:
        RuntimeError: If the request fails after every retry.
    """
    return _get(client, "Analysis100hPaLiveReport.php")


def radiosondes_used(client, code, start, end):
    """Retrieves one station's record of the radiosonde types its ascents used.

    The portal serves this as part of its 100 hPa analysis, so the report lists only
    ascents that reached 100 hPa. One request covers any span of dates and every slot.

    Args:
        client: An open `httpx.Client`.
        code: The portal's code for the station, such as `rsdelhi`.
        start: The first `datetime.date` to include.
        end: The last `datetime.date` to include.

    Returns:
        The report markup as text.

    Raises:
        RuntimeError: If the request fails after every retry.
    """
    return _get(client, "Daily100hPaAnalysisValues.php",
                {"station": code, "sdate": f"{start:%Y%m%d}", "edate": f"{end:%Y%m%d}",
                 "time": 2},
                endings=(PAGE_END, EMPTY_REPORT_END))


def coded_messages(client, part):
    """Retrieves one part of the coded upper-air messages for the most recent slot.

    Like the ground equipment report, this page is a live snapshot that ignores any
    date parameter, so you cannot backfill it.

    Args:
        client: An open `httpx.Client`.
        part: One of `MESSAGE_PARTS`.

    Returns:
        The page markup as text.

    Raises:
        RuntimeError: If the request fails after every retry.
    """
    return _get(client, "DisplayTempMessageLive.php",
                {"option": MESSAGE_PARTS.index(part)})


def monthly_statistics(client, report_type, hour, year):
    """Retrieves one monthly statistics report for the twelve months of one year.

    Args:
        client: An open `httpx.Client`.
        report_type: The portal's number for the statistic, such as 95.
        hour: The slot hour in UTC, either 0 or 12.
        year: The calendar year to cover.

    Returns:
        The report markup as text.

    Raises:
        RuntimeError: If the request fails after every retry.
    """
    return _get(client, "MonthlyFlightStatusLive.php",
                {"type": report_type, "time": 0 if hour == 0 else 1, "Year": year,
                 "month": 12},
                timeout=SLOW_TIMEOUT_SECONDS, attempts=SLOW_RETRY_ATTEMPTS)
