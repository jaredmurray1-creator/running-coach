# Endurance Coach for Claude, intervals.icu edition

A fork of [tomasstankovic/running-coach](https://github.com/tomasstankovic/running-coach) (v0.17.1)
that works from [intervals.icu](https://intervals.icu) instead of TrainingPeaks, so it runs in every
Claude app, web and mobile included. The coaching logic, rules and scripts are the upstream's;
this fork changes the data layer and adds a cycling module. The upstream README is in
[`docs/archive/README-upstream.md`](docs/archive/README-upstream.md).

## What it does

- Reads your Garmin data through intervals.icu: activities with intervals and streams, HRV,
  resting HR, sleep, fitness and fatigue (CTL/ATL), pace curves, thresholds and zones.
- Plans seasons and weeks, runs HRV check-ins, analyses sessions, predicts races, keeps a pain and
  illness diary.
- Writes structured workouts to your intervals.icu calendar after you confirm them; intervals.icu
  sends them on to your Garmin watch.
- Coaches cycling with the same structure: power, HR or effort zones, ride workouts and analysis, a season plan toward a long ride,
  and a ride plan from a course. Checks load, hard days and rest across all sports in one week.
- Keeps your profile, season plan and diary as intervals.icu notes, so you can read them in the
  intervals.icu web app too.

## Setup

1. **intervals.icu**: create an account, link Garmin Connect (tick all activity and wellness
   fields, import old data), set your run threshold pace, LTHR, max and resting HR, and turn on
   uploading planned workouts to Garmin Connect. A threshold pace is required, or pace targets
   arrive on the watch as "No Target".
2. **Connector**: deploy the intervals.icu MCP connector (a Cloudflare Worker; see its repo's
   `docs/runbook.md`) and add it in claude.ai under Settings > Connectors. Set its write tools to
   ask before running.
3. **Install the coach**, either way:
   - **Plugin**: Customize > Plugins > Add marketplace, enter this repo (`<owner>/running-coach`),
     then add "Endurance Coach (intervals.icu)".
   - **Skill zip**: turn on code execution (Settings > Capabilities), download
     `icu-running-coach.zip` from the latest release, and upload it in Customize > Skills.
     Re-upload it for each new version.

Then ask, for example, "should I run today?" or "plan my next week".

## What's in the repo

- `skills/icu-running-coach/`: the skill (`SKILL.md`, `references/`, `scripts/`, `assets/`, `evals/`).
  - `references/intervals.md`: the connector's tools, their output shapes, the workout text rules.
  - `scripts/icu_workout.py`: session spec to intervals.icu workout text.
  - `scripts/icu_io.py`: connector results to the inputs of the other scripts.
- `docs/archive/`: the removed TrainingPeaks and Strava files and a summary of the TrainingPeaks
  integration (`trainingpeaks-integration.md`).
- `tests/`: `python3 tests/check_skill.py` and `python3 -m unittest discover -s tests`.

## Releases

Pushing a new version in `.claude-plugin/plugin.json` to `main` (with a matching `## <version>`
section in `CHANGELOG.md` and `references/whats-new.md`) creates a GitHub release with
`icu-running-coach.zip` attached.

## Known limits

- Garmin's own readings such as Training Readiness, Training Status and Recovery Time mostly
  don't reach intervals.icu through Garmin's sync; the coach's `readiness.py` covers readiness.
- Garmin changed its partner terms in October 2026, and intervals.icu has said it may have to
  block Garmin-sourced data in its API. If that happens, the connector stops seeing Garmin data
  until the data is uploaded to intervals.icu as your own files.
- Eval fixtures (`evals/*/files`) are still in the upstream TrainingPeaks shapes, which the
  scripts accept; the prompts and graders now name intervals.icu.

## License

MIT, as upstream. Original work by Tomas Stankovic.
