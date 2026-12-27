#!/usr/bin/env python3
"""Turn the coach's session spec into intervals.icu workout text, ready for icu_create_workout.

intervals.icu parses a workout from the plain text in a calendar event's description and
uploads it to Garmin Connect as a structured workout. This script writes that text from the same
compact spec the coach has always used (it was tp_structure.py's input), so the coaching side
does not change.

Usage:
  icu_workout.py spec.json [--out workout.json] [--targets absolute|percent]
  icu_workout.py week.json [--out workouts.json]          # every run of a week in one go

Targets (--targets, default absolute):
  absolute  pace steps get an absolute pace range, e.g. "4:10-4:15/km Pace", computed from
            "pct" and the spec's threshold_pace (pct is % of threshold SPEED: faster = higher,
            the same convention as paces.py). This avoids any doubt about how intervals.icu
            defines "% Pace" and survives a threshold that differs between the coach and the app.
  percent   "98-100% Pace" (pace), "95-100% LTHR" (hr), "88-92%" (power, % of FTP).
Heart-rate steps always use % LTHR. Power steps always use % of FTP.

Spec (unchanged from the old tp_structure.py):
{
  "threshold_pace": "4:10",        # needed for pace targets and for km <-> time estimates
  "unit": "km",                    # km | time: only affects how totals are estimated
  "metric": "pace",                # pace | hr | power
  "steps": [
    {"name": "Warm-up 12 min", "minutes": 12, "pct": [68, 76], "class": "warmUp", "pace": "6:00"},
    {"repeat": 6, "steps": [
      {"name": "1 km at 4:10-4:15", "km": 1, "pct": [98, 100]},
      {"name": "Jog 75 s", "seconds": 75, "pct": [55, 66], "class": "rest", "pace": "6:40"}
    ]},
    {"name": "Cool-down 2 km", "km": 2, "pct": [62, 70], "class": "coolDown", "pace": "6:10"}
  ]
}
Week file: the shared fields plus "sessions", each with date, title, description and its own
steps; a session may override unit, metric or threshold_pace.

Output per run: {date, type: "Run", name, description, workout_text, moving_time_s,
distance_km, steps}. Pass date, name and description to icu_create_workout. The description is
the coach's prose, a blank line, then the workout text; intervals.icu reads the step lines.

Rides: "sport": "ride" (outdoor), "indoor_ride" or "gravel_ride" for a session or the whole week, with "metric": "power"
(% of FTP) or "hr" (% of the bike's LTHR). Give ride steps in minutes or seconds. "cadence": [85, 95] on a step adds
"85-95rpm". Output type is then Ride, VirtualRide or GravelRide.
Targets off: "targets": "none" (session, week or --targets none) writes steps with their length only, for athletes who
don't want intensity alerts on the watch; put the targets in the description. "pct" may then be left out.

Text rules this script follows (see references/intervals.md): "m" means minutes and distances
use "km"; step lines start with "- "; a block header ending in "Nx" repeats the block; step
names stay out of the step lines, because digits in a label can be read as a duration.
"""
import argparse
import json
import re
import sys

CLASSES = {"warmUp", "active", "rest", "coolDown", "other"}
METRICS = ("pace", "hr", "power")
SHARED = ("threshold_pace", "unit", "metric", "lthr", "sport", "targets")
TYPES = {"run": "Run", "trail_run": "TrailRun", "treadmill": "VirtualRun", "ride": "Ride", "indoor_ride": "VirtualRide",
         "gravel_ride": "GravelRide"}


def parse_pace(text):
    m = re.fullmatch(r"\s*(\d+):(\d{1,2})\s*", str(text))
    if not m:
        raise ValueError(f"not a pace: {text!r} (expected m:ss)")
    return int(m.group(1)) * 60 + int(m.group(2))


def fmt_pace(sec):
    sec = int(round(sec))
    return f"{sec // 60}:{sec % 60:02d}"


def is_ride(spec):
    return "ride" in spec.get("sport", "run")


def step_pace(step, spec):
    """Expected seconds per km for a step, or None if it can't be known."""
    if step.get("pace"):
        return parse_pace(step["pace"])
    if spec["metric"] == "pace" and spec.get("threshold_pace") and step.get("pct"):
        lo, hi = step["pct"]
        return parse_pace(spec["threshold_pace"]) / ((lo + hi) / 200.0)
    return None


def lengths(step, spec):
    """(metres or None, seconds or None), converting where a pace is known."""
    metres = seconds = None
    if step.get("km") is not None:
        metres = float(step["km"]) * 1000
    elif step.get("m") is not None:
        metres = float(step["m"])
    if step.get("seconds") is not None:
        seconds = float(step["seconds"])
    elif step.get("minutes") is not None:
        seconds = float(step["minutes"]) * 60
    if metres is None and seconds is None:
        raise ValueError(f"step {step.get('name')!r} needs km, m, seconds or minutes")
    pace = step_pace(step, spec)
    if metres is None and pace:
        metres = seconds / pace * 1000
    if seconds is None and pace:
        seconds = metres / 1000 * pace
    return metres, seconds


def check_step(step, targets="absolute"):
    name = step.get("name", "")
    if not 1 <= len(name) <= 100:
        raise ValueError(f"step name must be 1-100 characters: {name!r}")
    lo, hi = step.get("pct") or [None, None]
    if targets == "none" and lo is None:
        lo, hi = 1, 1
    if lo is None or hi is None or lo > hi or lo <= 0:
        raise ValueError(f"step {name!r} needs pct [min, max] with 0 < min <= max")
    cls = step.get("class", "active")
    if cls not in CLASSES:
        raise ValueError(f"step {name!r}: class must be one of {sorted(CLASSES)}")
    return cls


def length_text(step):
    """The step's own length, in the unit it was written in."""
    if step.get("km") is not None or step.get("m") is not None:
        metres = float(step["km"]) * 1000 if step.get("km") is not None else float(step["m"])
        km = round(metres / 1000, 3)
        return f"{km:g}km"
    seconds = float(step["seconds"]) if step.get("seconds") is not None else float(step["minutes"]) * 60
    seconds = int(round(seconds))
    if seconds % 60 == 0:
        return f"{seconds // 60}m"
    return f"{seconds}s"


def target_text(step, spec, targets):
    if targets == "none":
        return ""
    lo, hi = step["pct"]
    metric = spec["metric"]
    if metric == "hr":
        return f"{lo:g}-{hi:g}% LTHR"
    if metric == "power":
        return f"{lo:g}-{hi:g}%"
    if targets == "percent":
        return f"{lo:g}-{hi:g}% Pace"
    if not spec.get("threshold_pace"):
        raise ValueError("absolute pace targets need threshold_pace in the spec (or use --targets percent)")
    thr = parse_pace(spec["threshold_pace"])
    fast, slow = thr / (hi / 100.0), thr / (lo / 100.0)
    if fmt_pace(fast) == fmt_pace(slow):
        return f"{fmt_pace(fast)}/km Pace"
    return f"{fmt_pace(fast)}-{fmt_pace(slow)}/km Pace"


def build(spec, targets="absolute"):
    targets = spec.get("targets") or targets
    if spec.get("sport", "run") not in TYPES:
        raise ValueError(f"sport must be one of {sorted(TYPES)}")
    spec.setdefault("metric", "power" if is_ride(spec) else "pace")
    if is_ride(spec) and spec["metric"] == "pace":
        raise ValueError("a ride needs metric power or hr, not pace")
    spec.setdefault("unit", "km")
    if spec["metric"] not in METRICS:
        raise ValueError(f"metric must be one of {list(METRICS)}")
    if spec["unit"] not in ("km", "time"):
        raise ValueError("unit must be km or time")
    if targets not in ("absolute", "percent", "none"):
        raise ValueError("targets must be absolute, percent or none")
    if not spec.get("steps"):
        raise ValueError("a ride needs steps: an easy or long ride is one step" if is_ride(spec) else
                         "a run needs steps: an easy or long run is one step, strides are a repeat")

    blocks, total_s, total_m, missing_distance, count = [], 0.0, 0.0, False, 0

    def one(step):
        nonlocal missing_distance
        check_step(step, targets)
        metres, seconds = lengths(step, spec)
        if seconds is None:
            raise ValueError(f"step {step['name']!r} is in km; add \"pace\" to estimate its time")
        if metres is None:
            missing_distance = True
        cadence = "{:g}-{:g}rpm".format(*step["cadence"]) if step.get("cadence") else ""
        parts = [length_text(step), target_text(step, spec, targets), cadence]
        return "- " + " ".join(x for x in parts if x), metres or 0.0, seconds

    for block in spec["steps"]:
        if "repeat" in block:
            reps = int(block["repeat"])
            if reps < 1:
                raise ValueError("repeat must be >= 1")
            if not block.get("steps"):
                raise ValueError("a repeat needs steps")
            built = [one(s) for s in block["steps"]]
            blocks.append([f"Main Set {reps}x"] + [b[0] for b in built])
            total_m += reps * sum(b[1] for b in built)
            total_s += reps * sum(b[2] for b in built)
            count += reps * len(built)
        else:
            line, metres, seconds = one(block)
            header = {"warmUp": "Warmup", "coolDown": "Cooldown"}.get(block.get("class", "active"))
            blocks.append(([header] if header else []) + [line])
            total_m += metres
            total_s += seconds
            count += 1

    text = "\n\n".join("\n".join(b) for b in blocks)
    return {"workout_text": text, "moving_time_s": int(round(total_s)),
            "distance_km": None if missing_distance else round(total_m / 1000, 1), "steps": count}


def build_week(week, targets="absolute"):
    sessions = week.get("sessions")
    if not sessions:
        raise ValueError("week file needs a non-empty \"sessions\" list")
    out = []
    for i, ses in enumerate(sessions, 1):
        label = f"session {i} ({ses.get('date', '?')} {ses.get('title', '')!r})"
        for key in ("date", "title"):
            if not ses.get(key):
                raise ValueError(f"{label} needs {key!r}")
        spec = {k: ses.get(k, week.get(k)) for k in SHARED if ses.get(k, week.get(k)) is not None}
        spec["steps"] = ses.get("steps")
        try:
            out.append(session(ses, spec, targets))
        except ValueError as e:
            raise ValueError(f"{label}: {e}") from None
    return {"workouts": out}


def session(ses, spec, targets):
    built = build(spec, targets)
    prose = (ses.get("description") or "").strip()
    for line in prose.splitlines():
        if re.search(r"\b\d+\s*x\s*$", line.strip(), re.I) or line.strip().startswith("- "):
            raise ValueError("description prose must not contain lines that end in 'Nx' or start with '- ': "
                             "intervals.icu would read them as workout steps")
    description = (prose + "\n\n" if prose else "") + built["workout_text"]
    return {"date": ses["date"], "type": TYPES[spec.get("sport", "run")], "name": ses["title"], "description": description,
            **built}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("spec")
    ap.add_argument("--out", help="write the result here instead of stdout")
    ap.add_argument("--targets", choices=("absolute", "percent", "none"), default="absolute")
    args = ap.parse_args()
    with open(args.spec) as f:
        spec = json.load(f)
    try:
        if "sessions" in spec:
            result = build_week(spec, args.targets)
        else:
            result = build(spec, args.targets)
    except ValueError as e:
        sys.exit(f"error: {e}")
    text = json.dumps(result, ensure_ascii=False, indent=1)
    if args.out:
        with open(args.out, "w") as f:
            f.write(text)
        for w in result.get("workouts", [result]):
            km = w["distance_km"] if w["distance_km"] is not None else "?"
            head = f"{w['date']} {w['name']}: " if "date" in w else f"wrote {args.out}: "
            print(f"{head}{w['steps']} steps, {round(w['moving_time_s'] / 60)} min, {km} km")
        if "workouts" in result:
            print(f"wrote {args.out}: {len(result['workouts'])} "
                  + ("runs" if all("Run" in w["type"] for w in result["workouts"]) else "workouts"))
    else:
        print(text)


if __name__ == "__main__":
    main()
