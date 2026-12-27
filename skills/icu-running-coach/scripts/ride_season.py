#!/usr/bin/env python3
"""Rough season plan toward a long ride: one row per week in hours, with the running kept alongside.
The cycling counterpart of season_plan.py (which plans running races in km).

Usage:
  ride_season.py generate spec.json --out plan.json
  ride_season.py replan plan.json --from 2027-05-03 --current-min 240 [--long-min 120] [--note "flu"] --out plan.json
  ride_season.py actuals plan.json --history history.json [--today 2027-05-10] --out plan.json   # icu_io.py history
  ride_season.py export plan.json                        # markdown table for the plan note

spec.json:
{
  "title": "Autumn long ride", "start": "2027-03-01",
  "event": {"name": "Desert century", "date": "2027-09-25", "hours": 13},   # expected riding hours
  "current": {"ride_min": 90, "long_min": 45},       # a typical recent week on the bike
  "max_week_min": 540,                               # the most riding a normal week allows
  "max_long_min": 360,                               # the longest day available for a ride
  "run_min": 120,                                    # weekly running kept through the plan (0 = none)
  "rhythm": 3,                                       # build weeks before a lighter one: 3 or 2
  "busy": [{"week": "2027-06-21", "factor": 0.6, "note": "travel"}]
}

Rules, all coaching practice (no trial sets a safe growth rate for riding; references/bike-methodology.md §4):
weekly riding grows at most 12 % or 30 min and is spread to peak when the specific phase starts; the long ride
grows at most 20 % or 30 min, stays within ~60 % of the week, and in build and specific weeks alternates full and shorter
(~70 %) so it doesn't crowd out quality; every (rhythm+1)th week is a lighter one at ~65 %; phases run backwards
from the event (base -> build -> specific -> taper). For events over
8 h the specific phase has back-to-back long rides instead of one ever-longer ride. The taper follows
the endurance research: about two weeks, volume cut by 40-60 %, intensity kept [S14, S15].
The table is the spine; each week is still planned and checked on its own.
"""
import argparse
import json
import sys
from datetime import date, timedelta

GROW, GROW_MIN = 1.12, 30
LONG_GROW, LONG_GROW_MIN = 1.20, 30
LIGHT, RECOVERY = 0.65, (0.35, 0.55)
LOAD_PER_H = {"base": 48, "build": 55, "specific": 55, "taper": 55, "event": 55, "recovery": 40}
KEYS = {"base": "endurance riding + 1 tempo", "build": "threshold 3 x 10 -> 3 x 15 min", "specific": "long climbs at event effort",
        "taper": "short event-effort reps, fresh legs", "recovery": "easy spins only"}


def monday(d):
    return d - timedelta(days=d.weekday())


def r5(x):
    return int(round(x / 5) * 5)


def long_target(hours):
    """Longest training ride wanted (min): most of a short event, about half of a very long one."""
    if hours <= 5:
        return hours * 60 * 0.8
    return max(240, min(hours * 60 * 0.55, 420))


def generate(spec, first_n=1):
    start, ev = monday(date.fromisoformat(spec["start"])), spec["event"]
    race = monday(date.fromisoformat(ev["date"]))
    total = (race - start).days // 7 + 1
    if total < 3:
        raise ValueError("fewer than 3 weeks to the event: plan the weeks directly, no season plan")
    hours, warnings = float(ev["hours"]), []
    n_taper = 2                                        # the event week and the week before
    left = total - n_taper
    n_spec = min(6 if hours > 8 else 4, max(left // 3, 1))
    n_build = min(6, (left - n_spec) // 2)
    phases = ["base"] * (left - n_spec - n_build) + ["build"] * n_build + ["specific"] * n_spec
    level, long_ = float(spec["current"]["ride_min"]), float(spec["current"].get("long_min") or spec["current"]["ride_min"] / 2)
    cap, long_cap = float(spec.get("max_week_min", 600)), float(spec.get("max_long_min", 420))
    goal_long, rhythm, run = min(long_target(hours), long_cap), int(spec.get("rhythm", 3)), float(spec.get("run_min", 0))
    busy = {monday(date.fromisoformat(b["week"])): b for b in spec.get("busy", [])}
    grow_weeks = max(1, sum(1 for i, p in enumerate(phases) if p != "specific" and (i + 1) % (rhythm + 1)))
    rate = min(GROW, max(1.0, (cap / level) ** (1 / grow_weeks)))
    long_rate = min(LONG_GROW, max(1.0, (goal_long / long_) ** (1 / grow_weeks)))
    weeks, since, turn = [], 0, 0
    for i, phase in enumerate(phases):
        wk, role, key, note, b2b = start + timedelta(weeks=i), "build", KEYS[phase], "", 0
        if wk in busy:
            role, note, since = "busy", busy[wk].get("note", ""), 0
            mins, lng, key = level * float(busy[wk].get("factor", 0.6)), long_ * 0.6, "one quality ride + a short long ride"
        elif since == rhythm:
            role, since, mins, lng, key = "lighter", 0, level * LIGHT, long_ * 0.6, "short tempo, easy riding"
        else:
            if level < 240 and rate > 1.05:              # percentages say little at low volume: allow +30 min
                level = min(cap, max(level * rate, level + GROW_MIN))
            else:
                level = min(cap, level * (GROW if phase == "specific" else rate))
            long_ = min(goal_long, long_ * (LONG_GROW if phase == "specific" else long_rate) if long_ >= 150
                        else long_ + min(LONG_GROW_MIN, (goal_long - long_) / 2), max(level * (0.67 if phase == "specific" else 0.6), min(level * 0.75, 90)))
            mins, lng, since = level, long_, since + 1
            if phase != "base":
                turn = 1 if phase != phases[i - 1] else turn + 1   # each phase opens with a full long ride
                if turn % 2 == 0:
                    lng = long_ * 0.7
            if phase == "specific" and hours > 8 and turn % 2:
                b2b = min(r5(lng * 0.6), r5(max(0, mins - lng)))
                key = "back-to-back long rides, climbs at event effort"
        weeks.append(row(wk, phase, role, mins, lng, b2b, run, key, note))
    peak = max(w["ride_min"] for w in weeks)
    wk = start + timedelta(weeks=len(phases))
    weeks.append(row(wk, "taper", "taper", peak * 0.5, long_ * 0.4, 0, run * 0.7, KEYS["taper"], ""))
    weeks.append(row(race, "event", "event", peak * 0.2 + hours * 60, hours * 60, 0, run * 0.3, f"A: {ev['name']}", ""))
    for j, f in enumerate(RECOVERY):
        weeks.append(row(race + timedelta(weeks=j + 1), "recovery", "recovery", peak * f, peak * f * 0.4, 0, run * (0.3 + 0.3 * j), KEYS["recovery"], ""))
    for n, w in enumerate(weeks, first_n):
        w["n"] = n
    got = max(w["long_min"] for w in weeks if w["role"] not in ("event",))
    if got < long_target(hours) * 0.95:
        why = "the longest day allowed" if goal_long < long_target(hours) * 0.95 else "too few weeks or too little weekly time"
        warnings.append(f"longest ride reaches {got / 60:.1f} h; ~{long_target(hours) / 60:.1f} h is the usual target for a "
                        f"{hours:g} h event ({why}): add back-to-back days, an earlier start, or accept a slower goal")
    if peak / 60 < min(hours * 0.6, 8):
        warnings.append(f"peak week is {peak / 60:.1f} h of riding, thin for a {hours:g} h event; say so and discuss the goal")
    return {"spec": spec, "weeks": weeks, "changes": [], "warnings": warnings}


def row(wk, phase, role, mins, lng, b2b, run, key, note):
    return {"week_start": wk.isoformat(), "phase": phase, "role": role, "ride_min": r5(mins), "long_min": r5(lng), "second_long_min": b2b,
            "run_min": r5(run), "load": r5(mins / 60 * LOAD_PER_H[phase] + run / 60 * 55), "key": key, "note": note,
            "actual_ride_min": None, "actual_run_min": None, "actual_load": None}


def replan(plan, a):
    frm = monday(date.fromisoformat(a.from_))
    spec = dict(plan["spec"], start=frm.isoformat(), current={"ride_min": a.current_min, "long_min": a.long_min})
    kept = [w for w in plan["weeks"] if date.fromisoformat(w["week_start"]) < frm]
    new = generate(spec, len(kept) + 1)
    new["spec"] = dict(spec, start=plan["spec"]["start"], current=plan["spec"]["current"])
    new["weeks"] = kept + new["weeks"]
    new["changes"] = plan.get("changes", []) + [{"date": date.today().isoformat(), "text": a.note or f"re-planned from {frm}"}]
    return new


def actuals(plan, a):
    from check_week import is_run, minutes, sport_of, workout_date
    with open(a.history) as f:
        hist = json.load(f)
    today = date.fromisoformat(a.today) if a.today else date.today()
    tot = {}
    for w in hist:
        d = workout_date(w)
        if d > today:
            continue
        t = tot.setdefault(monday(d).isoformat(), {"ride": 0, "run": 0, "load": 0})
        t["ride"] += minutes(w) if sport_of(w) == "ride" else 0
        t["run"] += minutes(w) if is_run(w) else 0
        t["load"] += w.get("load") or 0
    for w in plan["weeks"]:
        t = tot.get(w["week_start"])
        if t:
            w.update(actual_ride_min=round(t["ride"]), actual_run_min=round(t["run"]), actual_load=round(t["load"]) or None)
    return plan


def h(m):
    return f"{int(m) // 60}:{int(m) % 60:02d}"


def export(plan):
    ev = plan["spec"]["event"]
    out = [f"# Cycling plan: {plan['spec'].get('title', '')}", f"A: {ev['name']} {ev['date']} (~{ev['hours']:g} h riding)", "",
           "| # | Week | Phase | Role | Ride | Long ride | Run | Load | Key | Actual |", "|---|---|---|---|---|---|---|---|---|---|"]
    for w in plan["weeks"]:
        lng = h(w["long_min"]) + (f" + {h(w['second_long_min'])}" if w["second_long_min"] else "")
        act = f"{h(w['actual_ride_min'])} ride, {h(w['actual_run_min'])} run" if w.get("actual_ride_min") is not None else ""
        out.append(f"| {w['n']} | {w['week_start']} | {w['phase']} | {w['role']} | {h(w['ride_min'])} | {lng} | {h(w['run_min'])} | "
                   f"{w['load']} | {w['key']}{': ' + w['note'] if w['note'] else ''} | {act} |")
    if plan.get("changes"):
        out += ["", "## Changes"] + [f"- {c['date']}: {c['text']}" for c in plan["changes"][-8:]]
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("generate", "replan", "actuals", "export"):
        p = sub.add_parser(name)
        p.add_argument("file")
        if name != "export":
            p.add_argument("--out")
        if name == "replan":
            p.add_argument("--from", dest="from_", required=True)
            p.add_argument("--current-min", type=float, required=True)
            p.add_argument("--long-min", type=float)
            p.add_argument("--note")
        if name == "actuals":
            p.add_argument("--history", required=True)
            p.add_argument("--today")
    a = ap.parse_args()
    try:
        with open(a.file) as f:
            data = json.load(f)
        if a.cmd == "export":
            print(export(data))
            return
        out = {"generate": lambda: generate(data), "replan": lambda: replan(data, a), "actuals": lambda: actuals(data, a)}[a.cmd]()
    except (OSError, ValueError, KeyError) as e:
        sys.exit(f"error: {e}")
    text = json.dumps(out, ensure_ascii=False, indent=1)
    if a.out:
        with open(a.out, "w") as f:
            f.write(text)
    else:
        print(text)
    print(f"{len(out['weeks'])} weeks, peak {h(max(w['ride_min'] for w in out['weeks'] if w['role'] != 'event'))} riding", file=sys.stderr)
    for w in out.get("warnings", []):
        print(f"WARN {w}", file=sys.stderr)


if __name__ == "__main__":
    main()
