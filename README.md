# imd-radiosondes

A dataset of upper-air balloon flights from India Meteorological Department (IMD) stations. Each row records one station's ascent at one observation slot: release time, flight duration, maximum reported height, and IMD's reason code when the flight returned no data.

Coverage:

- 57 stations, across India, Lakshadweep, the Andaman Islands, and Antarctica.
- Two routine observation slots per day, at 00 UTC and 12 UTC, and the occasional flight at 06 UTC or 18 UTC.
- From August 2008 to the present, with the [gaps](data/DATA.md#gaps) the portal itself has. A scheduled job appends new slots twice a day.

Further tables hold what else the portal reports about the same network: the type of radiosonde each ascent used, each station's stock of supplies, the pilot balloon network's ascents since April 2016, the coded messages stations send, and monthly statistics.

The data is scraped from the IMD Upper Air Instruments Division monitoring portal.

Browse the dataset at [diagram-chasing.github.io/imd-radiosondes-data](https://diagram-chasing.github.io/imd-radiosondes-data/).

Last updated: 2026-12-28.

## Before you use it

- **A row is a slot, not a flight.** `ascents` has a row for each station the portal lists for a slot, whether or not a balloon flew, and fewer than half the rows carry radiosonde data. To count flights that returned data, count the rows where `radiosonde_maximum_height_gpm` is filled.
- **A slot with no rows is one the portal holds no report for.** It does not mean no balloon flew. The portal went offline on 22 September 2026 and came back holding almost nothing for the eleven weeks to 9 December 2026. The data dictionary lists the other [gaps](data/DATA.md#gaps).
- **IMD publishes no definitions** for the reason codes, the instrument type names or the stock units, so the dataset copies them as the portal prints them and does not interpret them.
- **This is the network's monitoring record, not its soundings.** It says whether a balloon flew and how high it went, not what it measured on the way up. Only `coded_messages` carries the measurements, and it starts on 27 December 2026.

## Data files

| File | Contents |
| --- | --- |
| [`data/ascents.csv`](data/ascents.csv), [`data/ascents.parquet`](data/ascents.parquet) | One row per station and observation slot |
| [`data/radiosondes.csv`](data/radiosondes.csv), [`data/radiosondes.parquet`](data/radiosondes.parquet) | One row per station and observation slot: the type of radiosonde used |
| [`data/consumables.csv`](data/consumables.csv), [`data/consumables.parquet`](data/consumables.parquet) | One row per station, date and stock report: radiosondes, balloons, and other supplies in stock |
| [`data/pilot_ascents.csv`](data/pilot_ascents.csv), [`data/pilot_ascents.parquet`](data/pilot_ascents.parquet) | One row per pilot balloon station and observation slot |
| [`data/coded_messages.csv`](data/coded_messages.csv), [`data/coded_messages.parquet`](data/coded_messages.parquet) | One row per station, observation slot and part of the TEMP or PILOT message |
| [`data/monthly_statistics.csv`](data/monthly_statistics.csv), [`data/monthly_statistics.parquet`](data/monthly_statistics.parquet) | One row per statistic, month, slot and station: causes of termination, average burst heights, radiosondes used and rejected, chemicals consumed |
| [`data/stations.csv`](data/stations.csv) | One row per station: coordinates and WMO number |
| [`data/stations.geojson`](data/stations.geojson) | Stations with coordinates, as GeoJSON points |

Column definitions are in the [data dictionary](data/DATA.md).

## Build or update the dataset

Three commands scrape the portal: `backfill` builds the full archive, `update` refreshes recent slots, and `statistics` reads the monthly statistics.

### Before you begin

1. Install [uv](https://docs.astral.sh/uv/).
2. Install dependencies:

   ```sh
   uv sync
   ```

### Build the full archive

```sh
uv run python run.py backfill
```

`backfill` covers every report from 2008-01-01 to today, skipping any report already in the dataset, so you can interrupt it and run it again. The full archive is about 57,000 requests and takes more than a day.

### Update recent slots

```sh
uv run python run.py update
```

`update` re-scrapes the last three days, because a slot's report keeps changing for several hours after the portal first publishes it. It also saves the coded messages for the portal's latest slot, which the portal does not keep.

Both commands print the station registry, then one line per report:

```
registry: 57 stations, 54 located
[1/10] 20180628-00: 39 rows, 36 completed
[2/10] 20180628-06: 4 rows, 4 completed
[5/10] 20180628-stock: 38 rows
[8/10] 20180628-06-pilot: 6 rows
```

### Read the monthly statistics

```sh
uv run python run.py statistics
```

The portal takes two to three minutes to answer each of these requests, and there are about 500 of them, so `statistics` is separate from the other two commands. It skips any report already in the dataset, apart from those for the current year.

### Options

| Flag | Description |
| --- | --- |
| `--start DATE` | First observation date, in ISO format |
| `--days N` | Number of days to cover from the start date |
| `--limit N` | Stop after `N` reports |
| `--tables NAME ...` | Fetch only the named tables: `ascents`, `consumables`, `pilot_ascents`, `radiosondes`, `coded_messages` |

## Sources

- Every table except station coordinates: [IMD Upper Air Instruments Division monitoring portal](https://ddgmui.imd.gov.in/ual)
- Station coordinates and WMO numbers: [NOAA IGRA station list](https://www.ncei.noaa.gov/pub/data/igra/)

## License

Code: [MIT](LICENSE). Data: [Open Database License 1.0](LICENSE-DATA).

Under the ODbL, you can use, share, and adapt the data if you attribute the source and share derived databases under the same license. The observations are published under the World Meteorological Organization's core data policy, which places no restriction on their use or redistribution.

## Contact

To report a problem with the data, open an issue on the [repository](https://github.com/diagram-chasing/imd-radiosondes-data/issues).

## AI declaration

Parts of this code and documentation were written with the help of Claude.
