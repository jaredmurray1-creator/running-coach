# Reading a completed ride

The riding counterpart of `analysis.md`. Get the data with `icu_get_activity` and `icu_activity_streams` (`resolution` 1000), save both as
returned, and run:

```bash
python scripts/analyze_ride.py activity.json --streams streams.json --ftp 250 --lthr 158 --easy-cap 130 --weight 80
```

Pass only values the profile or intervals.icu holds. Leave `--ftp` out when it's a guess, and never pass the running LTHR.

## What the numbers say

| Number | Read it as |
|---|---|
| Intensity (normalized power ÷ FTP) | < 0.65 easy, 0.65-0.75 endurance, 0.75-0.85 tempo, 0.85-0.95 hard for the time, > 1.0 for an hour+ = wrong FTP |
| Variability (normalized ÷ average) | ≤ 1.05 steady, 1.05-1.15 rolling, higher = surges, hills or a group |
| Power:HR drift | < 5 % good, 5-10 % moderate, > 10 % too hard, too hot, too little fuel or not enough base |
| Late-ride fade (2.5 h+) | < 5 % holds well; more: look at early pacing, food and heat before fitness |
| Work, kJ (≈ kcal) | sizes the food; kJ/kg compares fatigue between riders, though harder work tires more per kJ [B8] |
| Climbs | metres per hour, power and HR per climb: did the last one match the first? |
| Reps | even within ~5 %, last vs. first above −4 % |

Cut-offs are practice. Terrain, wind, drafting, stops and temperature move all of them, so compare a ride with
similar rides of the same rider.

## Without power

Outdoors: duration, climbing, HR against the easy cap, effort. Indoors on a spin bike: HR drift at a fixed resistance and cadence. Ask
for both, since the file doesn't have them. Never turn HR into watts.

## Turning numbers into decisions

- Easy rides above the cap → slow down, or shorten the hilly loop; don't add rides.
- Drift over 10 % on a long ride → keep the length, lower the effort, check food (g/h) and heat; repeat before progressing.
- Large fade after a hard first hour → pacing. After even pacing → more Z2 volume, tempo late in long rides.
- Reps fading or uneven → same session again, one rep fewer or 3 % lower.
- Reps strong with HR under the bike LTHR, twice → raise an FTP retest.
- Back, knee, hand or saddle trouble → `bike-methodology.md` §8 before any training change.

## In the weekly review

Compare planned and actual for rides as for runs, then the "All sports" part of `check_week.py`: combined load, hard days, rest. Say how the riding
affected the runs (easy pace or HR the day after). `analyze_ride.py --json` gives one row per key ride for the record; `ride_season.py actuals` fills
the plan.

## Planning the day itself

`ride_plan.py` puts together the ride plan: sections with power, time and clock, energy, carbohydrate and drink. Its time is a range: check it on a
known climb first (`ride_plan.py climb`), and adjust `position`, `surface` or weight when it's off by more than ~10 %. Pacing [B14]: a little harder uphill
and into the wind (up to ~5-10 %), easier downhill, no surges; on long events hold back for the first third.
