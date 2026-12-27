# Ride library

The riding counterpart of `workouts.md`; the description style there applies (purpose, warm-up, main set, cool-down, how it should
feel, what to do on a bad day). Give every ride in **time**. Percentages are % FTP; without power use the HR or effort column of
`bike-methodology.md` §1.

## Structure format

Same week file as runs (`icu_workout.py`), with a sport per session:

```json
{"metric": "power", "sessions": [
  {"date": "2027-04-06", "title": "Threshold 3 x 10", "sport": "indoor_ride", "description": "…",
   "steps": [
     {"name": "Warm-up", "minutes": 15, "pct": [50, 70], "class": "warmUp"},
     {"repeat": 3, "steps": [
       {"name": "10 min", "minutes": 10, "pct": [92, 98], "cadence": [80, 90]},
       {"name": "Easy", "minutes": 5, "pct": [45, 55], "class": "rest"}]},
     {"name": "Cool-down", "minutes": 10, "pct": [45, 55], "class": "coolDown"}]}]}
```

- `sport`: `ride` (outdoor), `gravel_ride`, `indoor_ride`. Pass the output's `type` to `icu_create_workout`.
- `metric`: `power` (needs an FTP in intervals.icu, or the watch shows no target), or `hr` (% of the **bike** LTHR set there).
- `"targets": "none"` for athletes who don't want alerts on the watch: steps carry only their length, and the targets go in the
  description. Check the profile's preferences first.
- An easy or long ride is one step, or warm-up / main / cool-down if the profile asks for it.

## Easy and long

| Ride | Content | Notes |
|---|---|---|
| Recovery spin | 20-40 min Z1 | optional; skip it when tired |
| Endurance | 45-120 min Z2 | the default ride; HR under the easy cap |
| Endurance + cadence | 60 min Z2 with 5 × 3 min at 95-105 rpm | light on the legs, good after strength |
| Long ride | from 90 min, Z2, climbs up to low Z3 | food from 30 min on; last hour no harder than the first |
| Long with tempo | 2.5 h+, 2-3 × 20 min Z3 in the second half | trains the late-ride fade |
| Back-to-back | long day, then 50-60 % of it the next day in Z2 | specific phase only; counts as the week's stress |

## Tempo and threshold

| Ride | Progression | Target |
|---|---|---|
| Tempo | 2 × 15 → 2 × 20 → 3 × 20 min, 5 min easy | 80-88 % |
| Threshold | 3 × 8 → 3 × 10 → 4 × 10 → 3 × 15 min, 4-5 min easy | 92-100 % |
| Long threshold | 4 × 8 min, 3-4 min easy [B5] | the hardest effort you can hold evenly for all four |
| Climbing strength | 4-6 × 6 min at 55-65 rpm, seated | 80-88 %; not with knee pain |

## VO2max

| Ride | Progression | Target |
|---|---|---|
| Classic | 4 × 3 → 5 × 3 → 5 × 4 min, equal rest | 108-118 % |
| 30/15 | 2-3 sets of 8-12 × (30 s hard / 15 s easy), 3-4 min between sets [B6] | hard = ~115-125 % |

Short reps are steered by power or effort: HR lags.

## Tests

- **20 min**: 15 min warm-up with 3 × 1 min brisk, 5 min hard, 10 min easy, then 20 min as hard as can be held evenly. FTP ≈ 95 %.
  The average HR of the last 20 min of a 30-min version gives the bike LTHR.
- **Ramp** (smart trainer): +20 W a minute until you can't. FTP ≈ 75 % of the best minute. Shorter, and rougher for riders with a big sprint.
- **HR drift check** without a test: 60-90 min steady on the trainer; under ~5 % drift means the effort was aerobic.

## Event-specific

- Climbs at planned event power, with the event's gearing: 1 × 30 → 2 × 40 min.
- Dress rehearsal 3-4 weeks out: 50-60 % of the event, same start time, bike, lights, bags and food.
- Fuelling practice: `workouts.md` "Fuelling practice" applies; most riders tolerate more on the bike than running (practice).
