# Working with intervals.icu

The tools come from the runner's own intervals.icu connector (a remote MCP server added in
claude.ai under Settings > Connectors). It works in Claude on the web, desktop and mobile. Tool
names can carry a client prefix (e.g. `mcp__icu__icu_wellness`); match on the `icu_…` suffix.

intervals.icu gets the runner's Garmin activities and wellness through Garmin's own sync, so data
appears there shortly after the watch syncs. The runner can also see everything in the
intervals.icu web app: fitness chart, calendar, activity analysis and wellness. Point them there
for charts the conversation can't draw.

If a tool fails with an auth error, the connector needs reconnecting in claude.ai settings. If
intervals.icu answers 429 (rate limit), wait and retry once later in the conversation; don't loop.

## Reading

| Tool | Use | Notes |
|---|---|---|
| `icu_athlete_settings` | run threshold pace, LTHR, max and resting HR, pace and HR zones; `ride`: FTP, indoor FTP, bike LTHR, power and HR zones | threshold pace is in sec/km; zones are upper bounds (power in % of FTP). The top-level values are running's |
| `icu_fitness` | CTL (fitness), ATL (fatigue), form (CTL - ATL) and ramp rate per day | same model as TrainingPeaks' CTL/ATL/TSB; intervals.icu calls TSB "form" |
| `icu_wellness` | HRV, resting HR, sleep, sleep score, pulse ox, respiration, stress, VO2 max, weight per day | request 35-60 days and pass the saved JSON through `icu_io.py wellness` to `readiness.py` |
| `icu_list_activities` | completed activities in a date range | `distance_m`, `moving_s`, `avg_hr`, `load`, `efficiency_factor`, `decoupling`, `elev_gain_m`, `gap_speed`; max ~120 days per call |
| `icu_get_activity` | one activity with its intervals (work and recovery parts detected by intervals.icu or recorded by the watch) | use for the 1-3 key sessions |
| `icu_activity_streams` | time series for one activity: time, distance, HR, speed, GAP speed, cadence, power, altitude | never contains location; `resolution` 250-1000 points; only for 1-2 key sessions |
| `icu_pace_curve` | best efforts by distance (with GAP) | results for `forecast.py`: `icu_io.py peaks` |
| `icu_power_curve` | best power by duration, 5 s to 4 h, for one ride type | `Ride`, `GravelRide` and `VirtualRide` are separate: call once each, for `power.py curve` |
| `icu_events` | planned workouts, notes and races in a date range | planned and completed are separate: a completed run is an activity, not an event |

intervals.icu derives its own numbers from the files. Use them, but say where a number comes from:
- **Load** per activity (`load`) is intervals.icu's training load (pace-based with GAP for running when
  the runner has set that up, otherwise HR-based). It plays the role of TrainingPeaks' rTSS.
- **Efficiency factor** and **decoupling** per activity are intervals.icu's. `analyze_session.py`
  computes its own from the streams; when they differ, prefer the script and mention both.
- Garmin's own proprietary readings (Training Readiness, Training Status, Recovery Time, Body
  Battery) mostly don't reach intervals.icu through Garmin's sync. `readiness.py` is the coach's
  readiness verdict. If the runner quotes a Garmin reading, take it into account as context.

### Saving tool results for the scripts

The scripts run in the code sandbox, which can't reach intervals.icu. Save the tool's JSON result
to a file exactly as returned, then convert it:

```bash
python scripts/icu_io.py wellness wellness.json > metrics.json      # readiness.py metrics.json
python scripts/icu_io.py history activities.json > history.json     # check_week.py "history"
python scripts/icu_io.py weeks activities.json > weeks.json         # history_summary.py --weeks
python scripts/icu_io.py fitness fitness.json --activities activities.json > fit.json
                                                                     # history_summary.py --fitness
python scripts/icu_io.py analysis activity.json --streams streams.json > analysis.json
                                                                     # analyze_session.py analysis.json
python scripts/icu_io.py peaks pace_curve.json > efforts.json       # forecast.py "results"
```

Rides: `analyze_ride.py` and `power.py` read `icu_get_activity`, `icu_activity_streams`, `icu_power_curve` and `icu_athlete_settings` output as returned, without
converting. `history` carries every sport with its load; `weeks` takes `--sport ride`.

Notes from `icu_notes_list` go to `health_log.py read` as they are (a list of date, title,
description).

## Tool outputs

The connector returns compact JSON. Field names are fixed here so the scripts can rely on them.

| Tool | Shape |
|---|---|
| `icu_wellness` | `{"days": [{"date", "hrv", "hrv_sdnn", "resting_hr", "sleep_s", "sleep_score", "sleep_quality", "avg_sleeping_hr", "spo2", "respiration", "stress", "readiness", "vo2max", "weight", "custom": {...}}]}` |
| `icu_fitness` | `{"days": [{"date", "ctl", "atl", "form", "ramp_rate"}]}` |
| `icu_list_activities` | `{"activities": [{"id", "date", "start_local", "type", "name", "distance_m", "moving_s", "elapsed_s", "avg_hr", "max_hr", "avg_speed", "gap_speed", "load", "intensity", "efficiency_factor", "decoupling", "elev_gain_m", "is_race"}]}` |
| `icu_get_activity` | `{"activity": {…as above}, "intervals": [{"type", "label", "group", "start_s", "end_s", "moving_s", "distance_m", "avg_hr", "max_hr", "min_hr", "avg_speed", "gap_speed", "avg_power"}]}` |
| `icu_activity_streams` | `{"columns": ["t", "dist_m", "hr", "speed", "gap_speed", "cadence", "power", "alt"], "rows": [[…], …]}` |
| `icu_pace_curve` | `{"efforts": [{"distance_m", "time_s", "date", "activity_id"}]}` |
| (activities with power) | also `"avg_power", "np", "variability", "work_kj", "ftp"` (the FTP used for its load), `"trainer"`; missing on others |
| `icu_athlete_settings` | run fields, plus `"ride": {"found", "ftp", "indoor_ftp", "w_prime", "lthr", "max_hr", "power_zones", "power_zone_names", "hr_zones", "hr_zone_names"}` |
| `icu_power_curve` | `{"type", "efforts": [{"seconds", "watts", "date", "activity_id"}]}` |
| `icu_events` | `{"events": [{"id", "date", "category", "type", "name", "description", "coach_created", "moving_time_s", "load"}]}` |
| `icu_notes_list` | `{"notes": [{"id", "date", "title", "description"}]}` |

Speeds are m/s, distances metres, times seconds, dates `YYYY-MM-DD` in the runner's time zone.

## Writing (only after the runner confirms)

| Tool | Use |
|---|---|
| `icu_create_workout` | a planned workout on a date: `date`, `name`, `description` (prose + workout text), `type` (`Run` by default, `WeightTraining` for strength, `Ride`, `VirtualRide` or `GravelRide` for rides); returns the parsed steps, time and load |
| `icu_update_workout` | change a coach-created planned workout: date, name or description |
| `icu_delete_workout` | remove a coach-created planned workout. Ask first. Refuses anything else |
| `icu_create_race` | add a race or a personal event: name, date, distance, priority A, B or C, `type` (rides, hikes; `Workout` for a multi-sport day), description |
| `icu_note_put` | create or update a calendar note (profile, plan, diary, decisions) |
| `icu_update_thresholds` | run threshold pace, LTHR, max HR; with `sport: "ride"` FTP, indoor FTP, bike LTHR, max HR. After the runner agrees (see "Zones"). HR zones stay as set unless `recalc_hr_zones` |

If the `ride` block, `icu_power_curve` or the `sport` option is missing, the connector is older than this skill: work from HR and effort, and tell the athlete that the connector needs its update.

### Planned runs

Every run goes to intervals.icu as a structured workout, easy runs and strides included, so the
watch shows a target and the strides exist for the analysis. Build the text with
`scripts/icu_workout.py` from the session spec (the same spec format as always):

```bash
python scripts/icu_workout.py week.json --out workouts.json    # every run of a week
```

Each entry has `date`, `name` and `description`; pass exactly those to `icu_create_workout`.
Check what the tool returns (steps, time) against the script's totals; if they differ, fix the
text or delete the event and say so.

Workout text rules (the script follows them; keep them when you edit by hand):
- `m` means minutes; distances use `km` (`0.4km` for 400 m). Seconds as `75s`.
- Step lines start with `- `. A header line ending in `Nx` ("Main Set 6x") repeats the block below it.
- Targets: absolute pace ranges (`4:10-4:15/km Pace`), `% LTHR` for heart rate, `%` for power.
  Absolute paces are the default because they survive a threshold that differs between the coach
  and the app.
- No step names in step lines: digits in a label can be read as a duration.
- The coach's prose goes before the workout text, never with lines ending in `Nx` or starting
  with `- `.

intervals.icu uploads planned workouts to Garmin Connect about a week ahead; the watch gets them
on its next sync. Two settings must be on in intervals.icu, or nothing useful reaches the watch:
uploading planned workouts to Garmin Connect, and a run threshold pace (without it, pace targets
arrive as "No Target"). If the runner reports a pace workout without pace alerts on the watch,
rebuild those steps with HR targets (`"metric": "hr"`) and tell them why.

### Duplicates and existing plans

Before writing, list `icu_events` for the target dates. If something is already planned there,
show it and ask: replace (delete + create), keep, or merge. Never modify or delete an event the
coach didn't create (`coach_created` false) or a day that already has a completed run.

## Profile, plan and diary (notes)

| Note title | Holds |
|---|---|
| `Running coach profile` | the profile (`onboarding.md`) |
| `Running coach plan` | the season plan in words (`season.md`) |
| `Running coach plan.json` | `plan.json` from `season_plan.py`, as the note's text |
| `Running coach trial log` | entries for the intervals.icu trial, when the runner asked for one |
| `Running coach ride plan` (+ `.json`) | the long-ride plan from `ride_season.py` |
| `Route: <name>` | a course for a goal: distance, climbs, recovery stretches, demands |
| pain and illness notes | `health_log.py note` output, on the day it happened |

Find notes with `icu_notes_list` over the last 365 days. Always pass `oldest` (today minus 365 days)
and `newest` (today): without dates the tool returns only the last 120 days. Use `title_contains`
(`Running coach`, `Route:`) to keep the result short. On every update also move the profile
and plan notes to today's date, so they stay inside that window. Before planning toward an event or a
long ride, look for its `Route:` note. Keep these titles exactly, in
every language, so they can be found. Ask before the first save.

## Zones

- **Read**: `icu_athlete_settings` → `zones.py show --threshold-pace … --lthr …` for the table.
- **Write, after the runner's yes** (`methodology.md` "Keeping the zones current"):
  `icu_update_thresholds` with the new threshold pace ("4:16"), LTHR and max HR. Then read
  `icu_athlete_settings` again and check the values before saying it's done. Planned workouts
  written with absolute paces keep their old paces; offer to rebuild the coming week.
- **The watch.** intervals.icu zones don't sync to the watch by themselves. After a change, tell the
  runner which values to set in Garmin Connect (LTHR, threshold pace, max and resting HR), so the
  watch's alerts and time-in-zone match. If the watch detects thresholds automatically, its new
  values are evidence for `zones.py suggest` (`device`), not a silent change.
