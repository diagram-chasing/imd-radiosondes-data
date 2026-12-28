# Data dictionary

Terms used throughout:

- **Observation slot**: a launch window, named by its date and hour in UTC. Radiosonde stations fly at 00 UTC and 12 UTC, and a few have also flown at 06 UTC and 18 UTC. Pilot balloon stations fly at 00, 06, 12 and 18 UTC.
- **Ascent**: one station's balloon flight for one slot. A row exists whether or not the balloon flew.
- **Completed ascent**: a row of `ascents` whose `misda_reason` is `NONE`.
- **MISDA**: IMD's abbreviation for missing data.
- **RS**, **RW**: IMD's abbreviations for radiosonde (the instrument package) and radiowind (the wind-tracking observation).
- **Pilot balloon**: a balloon that carries no instruments and is tracked from the ground to measure wind. IMD runs a separate network of pilot balloon stations.
- **Stock report**: IMD's count of supplies held at each station. The portal serves two editions for each date, one for 00 UTC and one for 12 UTC.
- **Portal**: the IMD monitoring website that the dataset is scraped from.

All dates and slot hours are UTC. Release times are given in IST, as the portal reports them, and `ascents` also gives them in UTC.

## Columns shared by several tables

`ascents`, `radiosondes`, `pilot_ascents` and `coded_messages` identify a row by the first three columns below, so rows for the same station and slot join across them. `ascents` and `pilot_ascents` also share the last two.

| Column | Type | Description |
| --- | --- | --- |
| `observation_date` | date | Date of the observation slot |
| `observation_hour_utc` | integer | Hour of the observation slot |
| `station_name` | text | Station name as spelled on the portal. Every table has this column |
| `release_time_ist` | text | Balloon release time in IST, as `HH:MM` |
| `flight_duration_minutes` | decimal | Flight duration in minutes |

## ascents

Files: `ascents.csv`, `ascents.parquet`. One row per radiosonde station and observation slot. The slot hour is `0`, `6`, `12` or `18`.

At 00 UTC and 12 UTC the portal lists stations that did not fly as well as those that did. Few stations fly at 06 UTC or 18 UTC, so most of those slots have no rows.

| Column | Type | Description |
| --- | --- | --- |
| `wmo_id` | integer | WMO station number from the `stations` table, or blank if the station has no match there |
| `release_time_utc` | date and time | Balloon release time in UTC. The portal prints the clock time only, so the date is the one that puts the release nearest the slot |
| `radiosonde_maximum_height_pressure_hpa` | decimal | Pressure at the last radiosonde report, in hectopascals |
| `radiosonde_maximum_height_gpm` | decimal | Geopotential height of the last radiosonde report, in geopotential metres |
| `radiowind_maximum_height_pressure_hpa` | decimal | Pressure at the last radiowind report, in hectopascals |
| `radiowind_maximum_height_km` | decimal | Height of the last radiowind report, in kilometres |
| `height_at_100_hpa_gpm` | decimal | Geopotential height of the 100 hPa surface, in geopotential metres |
| `temperature_at_100_hpa_celsius` | decimal | Temperature at 100 hPa, in degrees Celsius |
| `misda_reason` | text | The portal's reason code for the ascent. See [misda_reason](#misda_reason) |
| `ascent_completed` | true or false | `true` if `misda_reason` is `NONE` |
| `report_section` | text | The portal's section heading for this row. See [report_section](#report_section) |
| `ground_equipment` | text | Class of ground receiving equipment, such as `IMS` or `KORGPS`. The portal reports this for its latest slot only, so it is filled only for slots that were scraped while they were the latest. The earliest is 2026-09-10 12 UTC |

### Missing values

The portal shows `0.0` wherever it has no value, so those cells are blank here.

A row with every measurement blank is a slot for which the portal reported no flight data. On such rows the portal shows the slot's launch window in the release time column as a placeholder, so the release time is blank here as well.

### Gaps

The portal's reports start on 2008-08-01, apart from four Bangalore rows in January 2008.

After that, a slot has no rows when the portal holds no report for it. As of 2026-12-27:

- **2026-09-21 12 UTC to 2026-12-09 00 UTC.** The portal was offline from 2026-09-22 and, since its return, holds almost nothing for this period. The only rows are Aminidivi's, from 2026-10-07 to 2026-10-31. Reports resume on 2026-12-09 from fewer stations than before.
- **73 slots between 2024-09-04 and 2025-06-22**, most of them in March and June 2025.

Rows from 2026-08-31 12 UTC to 2026-09-21 00 UTC were scraped before the portal went offline. As of 2026-12-27 the portal no longer serves those slots.

The `consumables` and `radiosondes` tables have the same gaps.

### misda_reason

Every row carries a reason code from the portal, copied as is. IMD does not publish definitions for these codes, so none are given here.

Rows outside the two MISDA sections always carry `NONE`. Codes seen so far:

`ASCENTSUSPEND`, `DATADOUBTFUL`, `GNDEQUIPFAULT`, `METELEMENTFAIL`, `NIL`, `NOBALLOONS`, `NOCHEMICALS`, `NOINSTRUMENTS`, `NONE`, `NOREFERENCE`, `OTHERS`, `SIGNALFAIL`

**Note:** Some rows in the MISDA sections also carry `NONE`, so `ascent_completed` is `true` for them even though they have no radiosonde measurements. To select ascents with radiosonde data, filter on `radiosonde_maximum_height_gpm` instead.

### report_section

The portal groups rows under headings named for the pressure at which the radiosonde stopped reporting. Because pressure falls with height, the first heading holds the highest ascents and `Less than 200 hPa` the lowest.

| Code | Portal heading |
| --- | --- |
| `ABOVE_10_HPA` | Above 10 hPa |
| `BETWEEN_20_AND_10_HPA` | Between 20 and 10 hPa |
| `BETWEEN_30_AND_20_HPA` | Between 30 and 20 hPa |
| `BETWEEN_100_AND_30_HPA` | Between 100 and 30 hPa |
| `BETWEEN_200_AND_100_HPA` | Between 200 and 100 hPa |
| `BELOW_200_HPA` | Less than 200 hPa |
| `MISDA_RADIOSONDE_AND_RADIOWIND` | MISDA [RS&RW] |
| `MISDA_RADIOWIND` | Radio Wind [RS-Misda] |

The bracketed text in the last two headings names the instruments involved but not which one failed, so the codes reproduce the heading rather than interpret it.

## radiosondes

Files: `radiosondes.csv`, `radiosondes.parquet`. One row per radiosonde station and observation slot for which the portal records the type of radiosonde used.

The portal keeps this record in its analysis of the 100 hPa level, so only ascents that reached 100 hPa have a row. About four in five of them do.

Each figure is the number of radiosondes of that type used on the ascent. A cell is blank where the portal shows a dash. IMD gives no definitions for the type names, so none are given here.

| Column | Type | Description |
| --- | --- | --- |
| `radiosondes_mk_3` | integer | Radiosondes of type Mk 3 |
| `radiosondes_mk_4` | integer | Radiosondes of type Mk 4 |
| `radiosondes_fgps` | integer | Radiosondes of type FGPS |
| `radiosondes_imdgps` | integer | Radiosondes of type IMDGPS |
| `radiosondes_others` | integer | Radiosondes of any other type |

A few rows carry a slot hour other than `0`, `6`, `12` or `18`, as the station entered it. These rows have no match in `ascents`.

## consumables

Files: `consumables.csv`, `consumables.parquet`. One row per station, date and edition of the stock report.

The portal serves a 00 UTC and a 12 UTC edition of the stock report for each date, so a date can hold two rows for a station. The two editions can list different stations and different quantities.

Each figure is the integer quantity the station reported in stock. IMD gives no units and no definitions for the type names, so none are given here.

| Column | Type | Description |
| --- | --- | --- |
| `report_date` | date | Date of the stock report |
| `report_hour_utc` | integer | Edition of the stock report: `0` or `12` |
| `instruments_mk_3` | integer | Radiosondes of type Mk 3 |
| `instruments_mk_4` | integer | Radiosondes of type Mk 4 |
| `instruments_imdgps` | integer | Radiosondes of type IMDGPS |
| `instruments_fgps` | integer | Radiosondes of type FGPS |
| `instruments_others` | integer | Radiosondes of any other type |
| `balloons_pr875` | integer | Balloons of type PR875 |
| `balloons_chinese` | integer | Balloons of the type the portal labels Chinese |
| `balloons_others` | integer | Balloons of any other type |
| `thread` | integer | Thread |
| `batteries` | integer | Batteries |
| `targets` | integer | Radar targets |
| `chemicals_caustic_soda` | integer | Caustic soda |
| `chemicals_ferro_silicon` | integer | Ferro silicon |

A zero is a reported quantity, whereas a station that an edition does not list has no row for it.

## pilot_ascents

Files: `pilot_ascents.csv`, `pilot_ascents.parquet`. One row per pilot balloon station and observation slot for which the station filed a report, whether or not the balloon flew. The slot hour is `0`, `6`, `12` or `18`.

The portal holds pilot balloon reports from April 2016. A slot with no rows is one the portal holds no report for.

| Column | Type | Description |
| --- | --- | --- |
| `ascent_number` | integer | Number of the ascent. The portal heads the column `As.#` |
| `balloon_type` | integer | Balloon type as a number, such as `30`. The portal heads the column `Balloon Type` and does not say what the number measures |
| `maximum_height_km` | decimal | Height, in kilometres. The portal heads the column `Height (kms)` |
| `rate_of_ascent` | decimal | Rate of ascent. The portal heads the column `ROA (kms)` |
| `last_vertical_angle_degrees` | decimal | An angle in degrees. The portal heads the column `V Ang[L] (Deg)` and does not expand it |
| `visibility` | integer | Visibility as the station entered it. The portal heads the column `Vis` and does not state the scale |
| `cloud_total` | integer | Total cloud amount. The portal does not state the unit |
| `cloud_low` | integer | Low cloud amount. The portal does not state the unit |
| `low_cloud_height_actual` | integer | Measured height of low cloud. The portal does not state the unit |
| `low_cloud_height_estimated` | integer | Estimated height of low cloud. The portal does not state the unit |
| `reason` | text | The portal's reason code for the ascent, copied as is. IMD does not publish definitions for these codes |

The portal shows `0` wherever it has no value. A zero cannot be a real value for the duration or in the first five columns above, so those cells are blank here. In the visibility and cloud columns a zero can be a real reading, so a `0` there means either a reading of zero or no reading.

## coded_messages

Files: `coded_messages.csv`, `coded_messages.parquet`. One row per radiosonde station, observation slot and part of the coded message the station sent for its ascent.

The portal shows these messages for its latest slot only. A slot is here only if the scraper ran while that slot was the latest, and the earliest is 2026-12-27 00 UTC.

| Column | Type | Description |
| --- | --- | --- |
| `part` | text | Part of the message: `TTAA`, `TTBB`, `TTCC` or `TTDD` for the four parts of a TEMP message, or `PILOT` for the PILOT message, whose parts PPAA to PPDD the portal shows together |
| `message` | text | The message as the station typed it, in the World Meteorological Organization's TEMP and PILOT code forms. `Nil` where the station sent no such part |

## monthly_statistics

Files: `monthly_statistics.csv`, `monthly_statistics.parquet`. One row per statistic, month, slot and station listing in the portal's monthly statistics report.

The portal computes these figures from records it does not otherwise publish. A month with no row has a zero on the portal.

| Column | Type | Description |
| --- | --- | --- |
| `month` | date | First day of the month |
| `observation_hour_utc` | integer | Slot the figure covers: `0` or `12` |
| `statistic` | text | What the figure counts. See [statistic](#statistic) |
| `station_name` | text | Station name as spelled on the portal |
| `station_listing` | integer | The portal lists some stations two or three times, with different figures, and does not say what sets the listings apart. This numbers a station's listings in the order the portal gives them |
| `value` | decimal | The figure |

### statistic

| Code | Heading the portal prints on the report |
| --- | --- |
| `termination_balloon_burst_radiosonde` | Number of Balloon Bursts Radiosonde Ascents |
| `termination_balloon_burst_radiowind` | Number of Balloon Bursts Radiowind Ascents |
| `termination_pressure_range_over` | Number of Ascents - Cause of Termination - Pressure Range Over |
| `termination_signal_failed` | Number of Ascents - Cause of Termination - Signal Failed |
| `termination_data_doubtful` | Number of Ascents - Cause of Termination - Data Doubtfull |
| `termination_met_element_failed` | Number of Ascents - Cause of Termination - Met Element Failed |
| `termination_others` | Number of Ascents - Cause of Termination - Others |
| `mean_burst_height_radiosonde_gpm` | Average Balloon Burst Heights [Radiosonde-gpm] Ascents |
| `mean_burst_height_radiowind_km` | Average Balloon Burst Heights [Radiowind-kms] Ascents |
| `radiosondes_used` | Number of Instruments Used [mk3, mk4, gps] |
| `radiosondes_rejected` | Number of Rejected Instruments [mk3, mk4, gps] |
| `caustic_soda_consumed` | Consumption of Chemical -Caustic Soda |
| `ferro_silicon_consumed` | Consumption of Chemical -Ferrosilicon |

The two average burst height reports print the number of bursts beside each average. That number is the count the matching balloon burst report gives for the same station and month, so `value` holds the average alone. A month with bursts but an average of zero has no row.

The portal does not state a unit for the chemical figures.

## stations

Files: `stations.csv`, and `stations.geojson` for the stations that have coordinates. One row per station named in `ascents`: the 57 on the portal's roster of the radiosonde network, and four that have rows but are not on it. Pilot balloon stations are not listed unless they are also radiosonde stations.

Because the portal publishes station names only, the coordinates, elevation, and WMO numbers are taken from `reference/igra2-station-list.txt`, an unmodified copy of the NOAA Integrated Global Radiosonde Archive (IGRA) station list, matched on station name. This is the only table with data from outside IMD.

| Column | Type | Description |
| --- | --- | --- |
| `wmo_id` | integer | WMO station number |
| `igra_id` | text | IGRA station identifier |
| `igra_name` | text | Station name as spelled by IGRA |
| `latitude` | decimal | Latitude in decimal degrees |
| `longitude` | decimal | Longitude in decimal degrees |
| `elevation_m` | decimal | Station elevation in metres. Blank where IGRA gives none |
| `in_network_roster` | true or false | `true` if the station appears in the portal's network roster |

The four stations not on the roster are Siliguri, with rows from 2009 to 2023, and Ambala, Manali and Udaipur, with five rows between them and no measurements.

Five stations have no coordinates:

- **Dimapur**: not in IGRA.
- **Maitri** (Antarctica): not in IGRA.
- **Manali**: not in IGRA.
- **Udaipur**: IGRA lists two stations at Udaipur, and the portal does not say which it means.
- **Kavali**: IGRA lists longitude 0.008, which is wrong, so only the WMO number is kept.
