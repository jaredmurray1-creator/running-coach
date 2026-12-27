#!/usr/bin/env python3
"""Convert intervals.icu connector output into the inputs the coach's scripts already read.

Save a tool result to a file (the JSON the icu_ tool returned), then:

  icu_io.py wellness wellness.json   > metrics.json    # -> readiness.py
  icu_io.py history  activities.json > history.json    # -> check_week.py "history"
  icu_io.py weeks    activities.json [--sport ride] > weeks.json      # -> history_summary.py --weeks
  icu_io.py fitness  fitness.json [--activities activities.json] > fit.json
                                                       # -> history_summary.py --fitness
  icu_io.py analysis activity.json [--streams streams.json] > analysis.json
                                                       # -> analyze_session.py
  icu_io.py peaks    pace_curve.json > results.json    # -> forecast.py "results" (efforts)

Inputs are the connector's compact shapes (references/intervals.md "Tool outputs"):
  icu_wellness          {"days": [{"date", "hrv", "resting_hr", "sleep_s", ...}]}
  icu_list_activities   {"activities": [{"id", "date", "type", "distance_m", "moving_s", ...}]}
  icu_fitness           {"days": [{"date", "ctl", "atl", "form", "ramp_rate"}]}
  icu_get_activity      {"activity": {...}, "intervals": [{"type", "start_s", "end_s", ...}]}
  icu_activity_streams  {"columns": ["t", "dist_m", "hr", "speed", "gap_speed", ...], "rows": [[...]]}
  icu_pace_curve        {"efforts": [{"distance_m", "time_s", "date", "activity_id"}]}
A file holding only the list (without the wrapping key) is accepted too.

history gives every activity: runs as before; other sports as "type": "cross" with their "sport", so they
never count as running but do count in check_week.py's "All sports" part. weeks takes --sport ride|hike|swim|all.

Running activities are types Run, TrailRun and VirtualRun (and anything with "Run" in it).
Location data is never read or written. Standard library only.
"""
import argparse
import json
import sys
from collections import OrderedDict
from datetime import date, timedelta

RUN_TYPES = ("Run", "TrailRun", "VirtualRun", "Treadmill")


def load(path, key):
    with open(path) as f:
        data = json.load(f)
    if isinstance(data, dict):
        if key in data:
            return data[key]
        if "result" in data and isinstance(data["result"], dict) and key in data["result"]:
            return data["result"][key]
    if isinstance(data, list):
        return data
    raise SystemExit(f"error: {path} has no {key!r} list")


def is_run(a):
    t = a.get("type") or ""
    return t in RUN_TYPES or "Run" in t


def num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def wellness(args):
    out = []
    for d in load(args.input, "days"):
        row = {"date": d["date"][:10]}
        if num(d.get("hrv")):
            row["hrv"] = float(d["hrv"])
        if num(d.get("resting_hr")):
            row["rhr"] = float(d["resting_hr"])
        if num(d.get("sleep_s")):
            row["sleep_h"] = round(d["sleep_s"] / 3600, 2)
        out.append(row)
    return out


def history(args):
    out = []
    for a in load(args.input, "activities"):
        if not is_run(a):
            other = {"date": a["date"][:10], "minutes": round((a.get("moving_s") or 0) / 60),
                     "km": round((a.get("distance_m") or 0) / 1000, 1), "type": "cross", "sport": a.get("type") or "Workout"}
            if num(a.get("load")) is not None:
                other["load"] = a["load"]
            out.append(other)
            continue
        row = {"date": a["date"][:10], "minutes": round((a.get("moving_s") or 0) / 60, 1),
               "km": round((a.get("distance_m") or 0) / 1000, 2)}
        if num(a.get("load")) is not None:
            row["load"] = a["load"]
        if a.get("is_race"):
            row["type"] = "race"
        out.append(row)
    return out


def week_start(iso):
    d = date.fromisoformat(iso[:10])
    return (d - timedelta(days=d.weekday())).isoformat()


def in_sport(a, sport):
    if sport == "run":
        return is_run(a)
    from check_week import sport_of
    found = sport_of({"sport": a.get("type") or "Workout"})
    return found in ("run", "ride", "hike", "swim", "other") if sport == "all" else found == sport


def weeks(args):
    agg = OrderedDict()
    for a in sorted(load(args.input, "activities"), key=lambda a: a["date"]):
        if not in_sport(a, args.sport):
            continue
        w = agg.setdefault(week_start(a["date"]), {"week_start": week_start(a["date"]),
                                                   "minutes": 0, "km": 0, "long_min": 0})
        mins = (a.get("moving_s") or 0) / 60
        w["minutes"] += mins
        w["km"] += (a.get("distance_m") or 0) / 1000
        w["long_min"] = max(w["long_min"], mins)
    return [{k: (round(v, 1) if isinstance(v, float) else v) for k, v in w.items()} for w in agg.values()]


def fitness(args):
    loads = {}
    if args.activities:
        for a in load(args.activities, "activities"):
            if num(a.get("load")):
                loads[a["date"][:10]] = loads.get(a["date"][:10], 0) + a["load"]
    out = []
    for d in load(args.input, "days"):
        if not num(d.get("ctl")):
            continue
        day = d["date"][:10]
        row = {"date": day, "ctl": float(d["ctl"]), "atl": float(d.get("atl") or 0),
               "tsb": float(d["form"]) if num(d.get("form")) else float(d["ctl"]) - float(d.get("atl") or 0)}
        row["tss"] = round(loads.get(day, 0), 1) if args.activities else None
        out.append(row)
    return {"daily_data": out}


def speed_to_spk(speed):
    """m/s -> seconds per km, or None."""
    return 1000 / speed if speed and speed > 0 else None


INTENSITY = {"WORK": "Active", "RECOVERY": "Rest", "REST": "Rest", "WARMUP": "Warmup",
             "COOLDOWN": "Cooldown"}


def analysis(args):
    with open(args.input) as f:
        data = json.load(f)
    act = data.get("activity", {})
    intervals = data.get("intervals") or []
    laps = []
    for i, iv in enumerate(intervals):
        dist_km = (iv.get("distance_m") or 0) / 1000
        secs = iv.get("moving_s") or ((iv.get("end_s") or 0) - (iv.get("start_s") or 0))
        pace = speed_to_spk(iv.get("avg_speed")) or (secs / dist_km if dist_km else None)
        lap = {"Intensity": INTENSITY.get((iv.get("type") or "").upper(), "Interval"),
               "TotalDistance": round(dist_km, 3), "TotalTimerTime": secs,
               "AveragePace": pace, "NormalizedGradedPace": speed_to_spk(iv.get("gap_speed")) or pace,
               "AverageHeartRate": iv.get("avg_hr"), "MaximumHeartRate": iv.get("max_hr") or 0,
               "MinimumHeartRate": iv.get("min_hr"), "AveragePower": iv.get("avg_power"),
               "startOffsetSeconds": iv.get("start_s"), "stopOffsetSeconds": iv.get("end_s")}
        if iv.get("group") is not None and lap["Intensity"] == "Active":
            lap["WorkoutStepIndex"] = iv["group"]
        laps.append({k: v for k, v in lap.items() if v is not None})
    series = []
    if args.streams:
        with open(args.streams) as f:
            s = json.load(f)
        cols = s.get("columns", [])
        idx = {c: cols.index(c) for c in cols}
        for r in s.get("rows", []):
            t = r[idx["t"]] if "t" in idx else None
            hr = r[idx["hr"]] if "hr" in idx else None
            spd = None
            for key in ("gap_speed", "speed"):
                if key in idx and r[idx[key]]:
                    spd = r[idx[key]]
                    break
            if t is None or not hr or not spd:
                continue
            point = {"time": t, "HeartRate": hr, "NGP": round(1000 / spd / 60, 4)}
            if "power" in idx and r[idx["power"]]:
                point["Power"] = r[idx["power"]]
            series.append(point)
    gap = speed_to_spk(act.get("gap_speed")) or (speed_to_spk(act.get("avg_speed")))
    totals = {"Duration": act.get("moving_s"), "Distance": round((act.get("distance_m") or 0) / 1000, 3),
              "NGP": round(gap / 60, 4) if gap else None, "Avg heart rate": act.get("avg_hr"),
              "El. Gain": act.get("elev_gain_m")}
    out = {"totals": {k: v for k, v in totals.items() if v is not None}, "lapData": laps, "data": series}
    if act.get("start_local"):
        out["startTimestamp"] = act["start_local"]
    return out


def peaks(args):
    out = []
    for e in load(args.input, "efforts"):
        if not num(e.get("distance_m")) or not num(e.get("time_s")):
            continue
        secs = int(round(e["time_s"]))
        h, rem = divmod(secs, 3600)
        m, s = divmod(rem, 60)
        out.append({"date": (e.get("date") or "")[:10], "km": round(e["distance_m"] / 1000, 4),
                    "time": f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}", "kind": "effort"})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("wellness", "history", "peaks"):
        sub.add_parser(name).add_argument("input")
    p = sub.add_parser("weeks")
    p.add_argument("input")
    p.add_argument("--sport", choices=("run", "ride", "hike", "swim", "all"), default="run")
    p = sub.add_parser("fitness")
    p.add_argument("input")
    p.add_argument("--activities")
    p = sub.add_parser("analysis")
    p.add_argument("input")
    p.add_argument("--streams")
    args = ap.parse_args()
    result = {"wellness": wellness, "history": history, "weeks": weeks, "fitness": fitness,
              "analysis": analysis, "peaks": peaks}[args.cmd](args)
    json.dump(result, sys.stdout, ensure_ascii=False, indent=1)
    print()


if __name__ == "__main__":
    main()
