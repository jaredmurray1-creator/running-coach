# The TrainingPeaks integration (upstream v0.17.1), summarized

This fork replaced TrainingPeaks with intervals.icu. This page records what the TrainingPeaks
integration did, so it can be rebuilt, or used as the model for another platform. The original
files are in `docs/archive/trainingpeaks/`: `trainingpeaks.md` (the skill's reference),
`strava.md` and `tp_structure.py`.

## How it connected

- Tools came from the community `trainingpeaks-mcp` server (github.com/JamsusMaximus/trainingpeaks-mcp).
  It ran locally over stdio, authenticated with the runner's TrainingPeaks session cookie, and so
  worked only in Claude Desktop, Claude Code and Cowork, never in claude.ai web or mobile.
- The cookie expired every few weeks: `tp_auth_status`, then `tp_refresh_auth`, then `tp-mcp auth`.
- Tool names were matched on their `tp_…` suffix because clients add prefixes.

## The five jobs TrainingPeaks did

| Job | Tools | Notes |
|---|---|---|
| Data source | `tp_get_athlete_settings`, `tp_get_fitness`, `tp_get_workouts`, `tp_get_workout`, `tp_analyze_workout`, `tp_get_weekly_summary`, `tp_get_metrics`, `tp_get_peaks`, `tp_get_workout_prs`, `tp_get_events`, `tp_get_focus_event`, `tp_get_next_event`, `tp_get_atp` | see quirks below |
| Workout writer | `tp_validate_structure`, `tp_create_workout`, `tp_update_workout`, `tp_delete_workout`, `tp_create_event`, strength: `tp_search_exercises`, `tp_create_strength_workout` | only after the runner's yes |
| Profile and plan store | `tp_list_notes`, `tp_get_note`, `tp_create_note`, `tp_update_note` | notes `Running coach profile`, `Running coach plan` |
| Diary store | the same note tools | one note per pain or illness report, last line `rc: type=…; part=…; score=…` |
| Zone store | `tp_update_speed_zones`, `tp_update_hr_zones`, `tp_update_ftp`, `tp_create_zones`, `tp_get_zone_methods` | thresholds written, TP computed the bands |

## Quirks worth remembering

- Ranges: `tp_get_workouts` and `tp_list_notes` took at most 90 days per call, so the profile note's
  date was moved to today on every update to stay findable.
- Units: workout durations in **hours**; speeds in m/s (`pace = 1000 / speed`); best efforts as
  `speed5K`, `speed10K`, `speedHalfMarathon`, `speedMarathon` values in m/s.
- Intensity: `percentOfThresholdPace` is % of threshold **speed** (faster = higher). The most
  common error, always converted with `paces.py`.
- `tp_get_workouts` has no elevation; `tp_get_workout` (`metrics.elevation_gain`) was the only source.
- Strength workouts live in a separate API and don't appear in `tp_get_workouts`.
- `tp_analyze_workout` saved a 1,000-point series with GPS positions to a `data_file`; the skill
  passed it to `analyze_session.py` and never copied it anywhere.
- `tp_get_athlete_settings` returned personal data (email, phone, calendar keys); only the zone
  blocks were saved to files.
- `tp_get_atp` read the runner's Annual Training Plan (weekly TSS targets, periods); the MCP could
  not write it. The skill asked whether to respect or ignore it.

## Write rules

- Nothing written before a clear yes.
- Before writing, list the target days; if something is planned, ask: replace, keep or merge.
- Never modify a workout with actual data (`duration_actual` set); never delete completed ones.
- Every run written as a structured workout (easy runs and strides too), built by `tp_structure.py`
  from the session spec, validated with `tp_validate_structure` (which also gave `tss_planned`),
  then created with `duration_minutes` and `distance_km` passed explicitly.
- Zones changed only after the runner agreed, then re-read to confirm, and the runner told which
  values to set on the watch.

## The structure spec

The spec format (threshold_pace, unit, metric, steps with km/m/seconds/minutes, pct, class, pace,
repeat blocks; or a week with sessions) is unchanged in this fork. `tp_structure.py` turned it into
TrainingPeaks' native `structured_workout` (each step in its own unit, a polyline for the chart)
plus a time-based `structure` for validation. `icu_workout.py` now turns the same spec into
intervals.icu workout text.

## Mapping to intervals.icu

| TrainingPeaks | intervals.icu (this fork) | Status |
|---|---|---|
| `tp_get_athlete_settings` | `icu_athlete_settings` | built |
| `tp_get_fitness` (CTL/ATL/TSB) | `icu_fitness` (CTL/ATL/form) | built |
| `tp_get_metrics` | `icu_wellness` | built |
| `tp_get_workouts` (completed) | `icu_list_activities` | built |
| `tp_get_workouts` (planned), `tp_get_events` | `icu_events` | built |
| `tp_get_workout`, `tp_analyze_workout` | `icu_get_activity`, `icu_activity_streams` + `icu_io.py analysis` | built |
| `tp_get_peaks` | `icu_pace_curve` + `icu_io.py peaks` | built |
| `tp_create_workout`, `tp_update_workout`, `tp_delete_workout` | `icu_create_workout`, `icu_update_workout`, `icu_delete_workout` | built |
| `tp_create_event` | `icu_create_race` | built |
| notes | `icu_notes_list`, `icu_note_get`, `icu_note_put` | built |
| zone updates | `icu_update_thresholds` | built |
| `tp_get_atp` | none; existing planned workouts are listed and the runner decides | n/a |
| strength API | `WeightTraining` workout with a text description | partial |
| `tp_add_workout_comment` | a note on the day | changed |
