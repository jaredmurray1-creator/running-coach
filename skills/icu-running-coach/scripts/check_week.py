#!/usr/bin/env python3
"""Check a planned training week against load-progression rules.

Input is one JSON file:

{
  "week_role": "build",            # base | build | peak | deload | taper | race | return
  "today": "2026-10-31",           # optional, defaults to today's date
  "cautious": false,               # novice, or injured in the last 12 months: +10 % weekly limit
  "days": ["tue", "thu", "sat", "sun"],  # the days the runner confirmed for THIS week
  "history": [ ...workouts... ],   # last 4-8 weeks of workouts, raw tool output is fine
  "history_weeks": [ ... ],        # OR weekly totals when there is no per-run data
  "plan":    [ ...workouts... ]    # the week being planned (Mon-Sun)
}

Workout shapes accepted in "history" and "plan" (tool output can be pasted as-is):
  simple:          date, minutes (or hours), km
  TrainingPeaks:   date, duration_actual / duration_planned (hours),
                   distance_actual_km / distance_planned_km, sport
  Strava:          start_date_local, moving_time (s), distance (m), sport_type
"history" may also be the raw tool response ({"workouts": [...]} or {"activities": [...]}).
TrainingPeaks workouts that were planned but never done (no duration_actual) are ignored,
except those still ahead of "today" in the current week, which count as planned volume.

"history_weeks" items: {"week_start": "2026-10-19", "minutes": 190, "km": 32, "long_min": 85}
(use this for runners without connected data: build it from what they told you).

Plan workouts carry "type": rest | recovery | easy | long | strides | tempo | threshold |
intervals | hills | race | cross | strength. Optional "quality_minutes" is the time spent at
X/Z3 or harder (defaults to a rough estimate per type). Strength and cross-training don't count
as running volume.

"days" are the running days the runner agreed to for this week (their template, or this week's
exception). A run on any other day is a FAIL; strength and cross-training are not checked.
Without "days" the check WARNs, because the days were then never confirmed.

Checks (references/methodology.md §4, references/sources.md):
  - every run vs the longest run of the previous 30 days: > +10 % is a FAIL (Frandsen 2025);
    prints the longest allowed run for the week; races are exempt but reported; runs done in
    the two weeks before the plan that broke the rule are flagged for the review
  - weekly volume: OK <= +15 %, WARN to +20 %, FAIL above +20 % or +30 % over two weeks
    (+10 % when "cautious"); small absolute steps (<= 30 min) are fine at low volume
  - deload rhythm, long-run share, hard days, strength placement, intensity share, rest days

Other sports. Give rides, hikes and swims a "sport" ("Ride", "VirtualRide", "Hike", "Swim", "RockClimbing") besides
their "type", and "load" when it is known (intervals.icu's for history, an estimate per type otherwise).
Riding never counts as running volume. As soon as the plan or the last weeks hold another endurance
sport, an "All sports" part follows (coaching practice, not research, see bike-methodology.md §4-5):
  - combined load against the highest of the last 3 weeks: OK <= +15 %, WARN to +30 %, FAIL above
  - weekly riding and the longest ride against the last 6 weeks; the first rides back stay short
  - long days and hard days next to each other across sports ("planned_back_to_back": true when intended)
  - full rest days across all sports
Hard days are counted across all sports in either case. Optional "ride_days" works like "days" for rides.

Output: one line per check, prefixed OK / WARN / FAIL. Exit code 1 if any FAIL.
"""
import json
import sys
from collections import defaultdict
from datetime import date, timedelta

SPIKE_TOLERANCE_KM, SPIKE_TOLERANCE_MIN = 0.3, 3  # rounding slack on the +10 % single-run rule
HARD_TYPES = {"tempo", "threshold", "intervals", "hills", "race"}
SESSION_TYPES = HARD_TYPES | {"easy", "recovery", "long", "strides", "rest", "cross", "strength"}
NON_RUN_TYPES = {"rest", "cross", "strength"}
# estimated load per hour when a session has none (practice; 100 = an hour at threshold)
LOAD_PER_HOUR = {"recovery": 35, "easy": 50, "long": 50, "strides": 52, "tempo": 65, "threshold": 70, "intervals": 70,
                 "hills": 68, "race": 80, "cross": 45, "strength": 20, "rest": 0}
RIDE_BACK_MAX_MIN = 75          # first rides after 6 weeks off the bike
LONG_DAY_MIN = {"ride": 150, "hike": 180, "swim": 75}
TP_STATUS = {"completed", "planned"}
# Rough share of a session spent at X/Z3 or harder when quality_minutes is missing.
DAY_NAMES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
DAY_ALIASES = {"po": "mon", "ut": "tue", "st": "wed", "str": "wed", "stv": "thu", "št": "thu",
               "pi": "fri", "pia": "fri", "so": "sat", "ne": "sun"}
DEFAULT_QUALITY_SHARE = {"tempo": 0.4, "threshold": 0.4, "intervals": 0.3, "hills": 0.2, "race": 0.8, "strides": 0.03}


def minutes(w):
    if w.get("minutes") is not None:
        return float(w["minutes"])
    if w.get("hours") is not None:
        return float(w["hours"]) * 60
    for key in ("duration_actual", "duration_planned"):
        if w.get(key):
            return float(w[key]) * 60
    for key in ("moving_time", "elapsed_time"):  # Strava, seconds
        if w.get(key):
            return float(w[key]) / 60
    return 0.0


def km(w):
    if w.get("km") is not None:
        return float(w["km"])
    for key in ("distance_actual_km", "distance_planned_km", "distance_km"):
        if w.get(key):
            return float(w[key])
    if w.get("distance"):  # Strava, metres
        return float(w["distance"]) / 1000
    return 0.0


def is_run(w):
    kind = w.get("type")
    if kind in NON_RUN_TYPES:
        return False
    sport = w.get("sport") or w.get("sport_type")
    if sport is None and kind not in (None, *SESSION_TYPES, *TP_STATUS):
        sport = kind  # Strava's older "type" field ("Run", "Ride", ...)
    return sport is None or "Run" in str(sport)


def sport_of(w):
    """run | ride | hike | swim | strength | climb | rest | other, from "sport" (or intervals.icu's type)."""
    if w.get("type") == "rest":
        return "rest"
    if is_run(w):
        return "run"
    name = str(w.get("sport") or w.get("sport_type") or w.get("type") or "").lower()
    if name in ("cross", ""):
        return "other"
    for key, sport in (("ride", "ride"), ("cycl", "ride"), ("bike", "ride"), ("hike", "hike"), ("walk", "hike"), ("swim", "swim"),
                       ("climb", "climb"), ("weight", "strength"), ("strength", "strength"), ("run", "run")):
        if key in name:
            return sport
    return "other"


def load_of(w):
    """(load, estimated?)"""
    if w.get("load") is not None:
        return float(w["load"]), False
    kind = w.get("type") if w.get("type") in LOAD_PER_HOUR else "strength" if sport_of(w) == "strength" else "easy"
    return minutes(w) / 60 * LOAD_PER_HOUR[kind], True


def monday(d):
    return d - timedelta(days=d.weekday())


def workout_date(w):
    for key in ("date", "start_date_local", "start_date"):
        if w.get(key):
            return date.fromisoformat(str(w[key])[:10])
    raise ValueError(f"workout without a date: {w}")


def day_key(name):
    """'Tue', 'tuesday', 'ut', 'štvrtok' -> 'tue'."""
    n = str(name).strip().lower()
    if n[:3] in DAY_NAMES:
        return n[:3]
    for alias in sorted(DAY_ALIASES, key=len, reverse=True):
        if n.startswith(alias):
            return DAY_ALIASES[alias]
    raise ValueError(f"unknown day in \"days\": {name!r} (use mon, tue, ... sun)")


def day_checks(data, runs, report):
    if not data.get("days"):
        report("WARN", "no \"days\" given: confirm this week's training days with the runner "
                       "(their template, or what they said for this week) and pass them")
        return
    allowed = {day_key(d) for d in data["days"]}
    order = ", ".join(d for d in DAY_NAMES if d in allowed)
    off = sorted({workout_date(w) for w in runs if DAY_NAMES[workout_date(w).weekday()] not in allowed})
    for d in off:
        report("FAIL", f"run on {DAY_NAMES[d.weekday()]} {d}, which is not one of this week's "
                       f"training days ({order}); move it or ask the runner")
    if not off:
        report("OK", f"all runs on this week's training days ({order})")


def counts_as_done(w, today):
    """A TrainingPeaks workout without actual data was skipped, unless it's still ahead."""
    if "duration_actual" in w and not w.get("duration_actual"):
        return workout_date(w) >= today
    return True


def weekly_history(data, plan_start, today):
    weeks = defaultdict(lambda: {"min": 0.0, "km": 0.0, "long": 0.0})
    for wk in data.get("history_weeks", []):
        start = monday(date.fromisoformat(wk["week_start"][:10]))
        weeks[start] = {"min": float(wk.get("minutes", 0)), "km": float(wk.get("km", 0)),
                        "long": float(wk.get("long_min", 0))}

    history = data.get("history", [])
    if isinstance(history, dict):  # raw tool output
        history = history.get("workouts") or history.get("activities") or []
    for w in history:
        if not is_run(w) or not counts_as_done(w, today):
            continue
        start = monday(workout_date(w))
        if start >= plan_start:
            continue
        wk = weeks[start]
        wk["min"] += minutes(w)
        wk["km"] += km(w)
        wk["long"] = max(wk["long"], minutes(w))

    if not weeks:
        return []
    # weeks without any run (illness, post-race rest) are real data points: keep them as zeros
    start = min(weeks)
    while start < plan_start:
        weeks[start]  # defaultdict creates the empty week
        start += timedelta(days=7)
    return [weeks[k] | {"start": k} for k in sorted(weeks) if k < plan_start]


def done_runs(data, before, today):
    """(date, km, minutes) of completed runs before `before`, from per-run history."""
    history = data.get("history", [])
    if isinstance(history, dict):
        history = history.get("workouts") or history.get("activities") or []
    out = []
    for w in history:
        if is_run(w) and counts_as_done(w, today) and workout_date(w) < before:
            out.append((workout_date(w), km(w), minutes(w)))
    return out


def spike_checks(data, plan, plan_start, prior, today, report):
    """Each planned run vs the longest run of the 30 days before it (planned ones included)."""
    runs = done_runs(data, plan_start, today)
    by_km = bool(runs) and all(r[1] > 0 for r in runs)
    unit = "km" if by_km else "min"
    if not runs:
        if prior:  # weekly totals only: compare with the longest run of the last 4 weeks
            ref = max(p["long"] for p in prior[-4:])
            longest = max((minutes(w) for w in plan if is_run(w)), default=0)
            print(f"Longest allowed run this week: ~{ref * 1.10:.0f} min (30-day rule, from weekly totals)")
            if ref and longest > ref * 1.10 + SPIKE_TOLERANCE_MIN:
                report("FAIL", f"longest run {longest:.0f} min is {longest / ref * 100 - 100:.0f} % above the "
                               f"recent longest ({ref:.0f} min); keep each run within +10 %")
        return

    # unplanned spikes in the last two weeks of real running (review mode)
    for i, (d, k, m) in enumerate(runs):
        if (plan_start - d).days > 14:
            continue
        window = [r for r in runs if 0 < (d - r[0]).days <= 30]
        if window:
            val, ref = (k, max(r[1] for r in window)) if by_km else (m, max(r[2] for r in window))
            if ref and val > ref * 1.10 + (SPIKE_TOLERANCE_KM if by_km else SPIKE_TOLERANCE_MIN):
                report("WARN", f"done {d}: {val:.0f} {unit} was {val / ref * 100 - 100:.0f} % longer than the "
                               f"30-day longest ({ref:.0f} {unit}); a race or an unplanned spike? Mention it "
                               f"in the review and keep the next weeks within the new reference")

    tol = SPIKE_TOLERANCE_KM if by_km else SPIKE_TOLERANCE_MIN
    # the reference moves as old runs leave the 30-day window: show it day by day
    allowed, last = [], None
    for i in range(7):
        d = plan_start + timedelta(days=i)
        window = [(r[1] if by_km else r[2]) for r in runs if 0 < (d - r[0]).days <= 30]
        if window and max(window) != last:
            last = max(window)
            allowed.append(f"{last * 1.10:.1f} {unit} from {d.strftime('%d.%m')}")
    if allowed:
        print("Longest allowed run (30-day longest + 10 %, before this week's runs): " + ", ".join(allowed))
    seen = list(runs)
    flagged = False
    for w in sorted((w for w in plan if is_run(w)), key=workout_date):
        d = workout_date(w)
        window = [r for r in seen if 0 < (d - r[0]).days <= 30]
        val = km(w) if by_km else minutes(w)
        if window:
            ref = max((r[1] if by_km else r[2]) for r in window)
            over = val / ref * 100 - 100 if ref else 0
            if w.get("type") == "race":
                report("OK", f"{d}: race is {over:+.0f} % vs the 30-day longest run ({ref:.0f} {unit}); races are "
                             f"exempt, but aim for a half marathon <= ~+20 % (see methodology §5)")
            elif ref and val > ref * 1.10 + tol:
                report("FAIL", f"{d}: {val:.0f} {unit} is {over:.0f} % longer than the longest run "
                               f"of the last 30 days ({ref:.0f} {unit}); keep every run within +10 %")
                flagged = True
        seen.append((d, km(w), minutes(w)))
    if not flagged:
        report("OK", "no run is more than 10 % longer than the longest of the previous 30 days")


def history_list(data):
    history = data.get("history", [])
    if isinstance(history, dict):
        history = history.get("workouts") or history.get("activities") or []
    return history


def all_sports_checks(data, plan, plan_start, today, role, report):
    """Combined load, riding progression and long days across sports. Silent for a runner who only runs."""
    since = plan_start - timedelta(days=42)
    done = [w for w in history_list(data) if counts_as_done(w, today) and since <= workout_date(w) < plan_start]
    endurance = ("ride", "hike", "swim")
    if not any(sport_of(w) in endurance for w in plan + done):
        return
    # combined load
    weeks = {plan_start - timedelta(days=7 * k): 0.0 for k in range(1, 4)}
    guessed = False
    for w in done:
        wk = monday(workout_date(w))
        if wk in weeks:
            value, est = load_of(w)
            weeks[wk] += value
            guessed = guessed or (est and value > 0)
    planned = sum(load_of(w)[0] for w in plan)
    by_sport = defaultdict(float)
    for w in plan:
        if sport_of(w) != "rest":
            by_sport[sport_of(w)] += minutes(w)
    report("OK", "all sports this week: " + ", ".join(f"{k} {v:.0f} min" for k, v in sorted(by_sport.items(), key=lambda x: -x[1]))
           + f"; combined load ~{planned:.0f}")
    ref = max(weeks.values())
    if ref > 0:
        change = planned / ref * 100 - 100
        text = f"combined load {change:+.0f} % vs the highest of the last 3 weeks (~{ref:.0f})" + (", partly estimated" if guessed else "")
        if role in ("deload", "taper"):
            report("WARN" if change > -15 else "OK", text + (f"; a {role} week should drop all sports, not only running" if change > -15 else ""))
        elif change > 30 and planned - ref > 60:
            report("FAIL", text + "; keep it within about +15 % (hard limit +30 %)")
        elif change > 15 and planned - ref > 40:
            report("WARN", text + "; +15 % is the usual ceiling")
        else:
            report("OK", text)
    else:
        report("WARN", "no load in the last 3 weeks: start with short, easy sessions in every sport")
    # riding progression
    rides = [w for w in plan if sport_of(w) == "ride" and w.get("type") != "race"]
    old = [w for w in done if sport_of(w) == "ride"]
    if rides:
        longest = max(minutes(w) for w in rides)
        if not old:
            report("WARN" if longest > RIDE_BACK_MAX_MIN else "OK",
                   f"first riding in 6 weeks: longest ride {longest:.0f} min (start with 30-{RIDE_BACK_MAX_MIN} min, easy)")
        else:
            best = max(minutes(w) for w in old)
            allowed = max(best * 1.2, best + 30)
            over = longest - allowed
            report("FAIL" if longest > max(best * 1.5, best + 60) + 5 else "WARN" if over > 5 else "OK",
                   f"longest ride {longest:.0f} min vs {best:.0f} min in the last 6 weeks (allowed ~{allowed:.0f} min: +20 % or +30 min)")
            per_week = defaultdict(float)
            for w in old:
                per_week[monday(workout_date(w))] += minutes(w)
            peak, total = max(per_week.values()), sum(minutes(w) for w in rides)
            if role not in ("deload", "taper"):
                report("WARN" if total > max(peak * 1.25, peak + 60) else "OK", f"weekly riding {total:.0f} min vs {peak:.0f} min at most in the last 6 weeks")
        if data.get("ride_days"):
            allowed_days = {day_key(d) for d in data["ride_days"]}
            off = sorted({DAY_NAMES[workout_date(w).weekday()] for w in rides} - allowed_days)
            if off:
                report("FAIL", f"ride on {', '.join(off)}, which is not one of this week's riding days")
    # long days next to long or hard days, across sports
    big, hard = {}, {}
    for w in plan:
        sport, d = sport_of(w), workout_date(w)
        if w.get("type") == "long" or minutes(w) >= LONG_DAY_MIN.get(sport, 10 ** 6):
            big[d] = sport
        if w.get("type") in HARD_TYPES:
            hard[d] = sport
    for d, sport in sorted(big.items()):
        for near, label in ((d + timedelta(days=1), "after"), (d - timedelta(days=1), "before")):
            if near in big and near > d and {sport, big[near]} != {"run"}:
                planned_pair = data.get("planned_back_to_back")
                report("OK" if planned_pair else "WARN", f"long {sport} {d} and long {big[near]} {near} are back to back"
                       + (" (planned)" if planned_pair else "; intended? Say so, or separate them"))
            if near in hard and near not in big and {sport, hard[near]} != {"run"}:
                report("WARN", f"long {sport} {d} is the day {'before' if label == 'after' else 'after'} a hard {hard[near]} session")
    active = {workout_date(w) for w in plan if sport_of(w) not in ("rest", "strength") and w.get("type") != "recovery"}
    report("WARN" if len(active) > 6 else "OK", f"{7 - len(active)} day(s) without endurance training in any sport")


def main(path):
    with open(path) as f:
        data = json.load(f)
    role = data.get("week_role", "build")
    today = date.fromisoformat(data["today"]) if data.get("today") else date.today()
    plan = data["plan"]
    plan_start = monday(min(workout_date(w) for w in plan))
    prior = weekly_history(data, plan_start, today)
    results = []

    def report(level, msg):
        results.append((level, msg))

    # ---- plan totals --------------------------------------------------------
    runs = [w for w in plan if is_run(w)]
    total_min = sum(minutes(w) for w in runs)
    total_km = sum(km(w) for w in runs)
    long_min = max((minutes(w) for w in runs), default=0)
    long_km = max((km(w) for w in runs), default=0)

    print(f"Planned week from {plan_start}: {len(runs)} runs, {total_km:.1f} km, "
          f"{total_min:.0f} min, longest {long_min:.0f} min / {long_km:.1f} km  (role: {role})")
    if prior:
        print("Previous weeks: " + ", ".join(
            f"{p['start'].strftime('%d.%m')} {p['km']:.0f} km/{p['min']:.0f} min" for p in prior[-6:]))
    print()

    # ---- training days -------------------------------------------------------
    day_checks(data, runs, report)

    # ---- volume progression ----------------------------------------------
    if prior:
        last = prior[-1]
        recent = prior[-3:]
        avg3 = sum(p["min"] for p in recent) / len(recent)
        base = max(last["min"], 1)
        change = (total_min - base) / base * 100
        change_avg = (total_min - avg3) / max(avg3, 1) * 100
        if role in ("deload", "taper", "race", "return"):
            if total_min > base * 0.9 and role in ("deload", "taper"):
                report("WARN", f"{role} week but volume is {change:+.0f} % vs last week; aim for −20 to −40 %")
            else:
                report("OK", f"{role} week volume {change:+.0f} % vs last week")
        else:
            # small absolute jumps (<= 30 min) are fine at low volume (< 4 h a week)
            small = total_min - base <= 30 and base < 240
            # coming back from a lighter week: compare with the last normal week instead
            reference = max(p["min"] for p in recent)
            if last["min"] < 0.85 * reference:
                base_ref = reference
                change_ref = (total_min - base_ref) / max(base_ref, 1) * 100
                note = f" (last week was lighter; {change_ref:+.0f} % vs the {base_ref:.0f}-min week before)"
                change, small = change_ref, total_min - base_ref <= 30 and base_ref < 240
            else:
                note = ""
            cautious = bool(data.get("cautious"))
            warn_at, fail_at = (10, 15) if cautious else (15, 20)
            two_weeks = (total_min - prior[-2]["min"]) / max(prior[-2]["min"], 1) * 100 if len(prior) >= 2 else 0
            if change > fail_at and not small:
                report("FAIL", f"volume {change:+.0f} % ({base:.0f} → {total_min:.0f} min){note}; "
                               f"keep ≤ +{warn_at} % (hard limit +{fail_at} %)")
            elif two_weeks > 30 and not small and not note:
                report("FAIL", f"volume {two_weeks:+.0f} % over two weeks; keep two-week growth ≤ +30 %")
            elif change > warn_at and not small:
                report("WARN", f"volume {change:+.0f} %{note}; +{warn_at} % is the usual ceiling")
            else:
                report("OK", f"volume {change:+.0f} %{note}, {change_avg:+.0f} % vs 3-week average")

        # deload rhythm: three weeks of rising load in a row, with no lighter week
        if role in ("build", "peak", "base") and len(prior) >= 3:
            last3 = [p["min"] for p in prior[-3:]]
            peak_before = max(p["min"] for p in prior[:-3]) if len(prior) > 3 else 0
            no_lighter = min(last3) >= 0.85 * max(max(last3), peak_before)
            rising = last3[-1] >= 1.05 * last3[0] and total_min >= last3[-1]
            if no_lighter and rising:
                report("WARN", "3 weeks of rising load without a lighter week; consider making this a deload")

    else:
        report("WARN", "no history given; cannot check progression (pass history or history_weeks)")

    # ---- single-run spikes ---------------------------------------------------
    spike_checks(data, plan, plan_start, prior, today, report)

    # ---- long run share ------------------------------------------------------
    if total_min > 0 and role not in ("race", "taper"):
        share = long_min / total_min * 100
        limit = 45 if len(runs) <= 4 else (40 if total_min < 300 else 35)
        report("WARN" if share > limit else "OK", f"long run is {share:.0f} % of weekly time (limit ~{limit} % for {len(runs)} runs)")

    # ---- hard days -----------------------------------------------------------
    hard_dates = sorted({workout_date(w) for w in plan if w.get("type") in HARD_TYPES})
    max_hard = 3 if role == "peak" else 2
    if role in ("deload", "return"):
        max_hard = 1
    report("WARN" if len(hard_dates) > max_hard else "OK",
           f"{len(hard_dates)} hard days (max {max_hard} for a {role} week)")
    for a, b in zip(hard_dates, hard_dates[1:]):
        if (b - a).days == 1:
            report("FAIL", f"hard days back to back: {a} and {b}")
    long_dates = [workout_date(w) for w in plan if w.get("type") == "long"]
    run_hard = {workout_date(w) for w in runs if w.get("type") in HARD_TYPES}
    for ld in [workout_date(w) for w in runs if w.get("type") == "long"]:
        for hd in sorted(run_hard):
            if abs((ld - hd).days) == 1:
                report("WARN", f"long run {ld} is next to a hard day {hd}")

    # ---- strength placement --------------------------------------------------
    key_days = set(hard_dates) | set(long_dates)
    for w in plan:
        if w.get("type") == "strength":
            d = workout_date(w)
            if d + timedelta(days=1) in key_days:
                report("WARN", f"strength on {d} is the day before a hard session or long run")

    # ---- intensity distribution ---------------------------------------------
    quality = 0.0
    for w in runs:
        if w.get("quality_minutes") is not None:
            quality += float(w["quality_minutes"])
        else:
            quality += minutes(w) * DEFAULT_QUALITY_SHARE.get(w.get("type"), 0)
    if total_min > 0:
        q_share = quality / total_min * 100
        report("WARN" if q_share > 25 else "OK", f"~{q_share:.0f} % of time at X/Z3 or harder (target ≤ 20 %, warn > 25 %)")

    # ---- rest ----------------------------------------------------------------
    rest_days = 7 - len({workout_date(w) for w in runs})
    report("WARN" if rest_days < 1 else "OK", f"{rest_days} day(s) without running")

    split = len(results)
    all_sports_checks(data, plan, plan_start, today, role, report)

    for i, (level, msg) in enumerate(results):
        if i == split:
            print("\nAll sports")
        print(f"{level:<4}  {msg}")
    return 1 if any(level == "FAIL" for level, _ in results) else 0


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        sys.exit(0 if len(sys.argv) == 2 else 2)
    sys.exit(main(sys.argv[1]))
