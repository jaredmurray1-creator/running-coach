#!/usr/bin/env python3
"""Turn one completed ride into numbers a coach can judge. The cycling counterpart of analyze_session.py.

Usage:
  analyze_ride.py activity.json [--streams streams.json] [--ftp 250] [--lthr 158] [--easy-cap 130]
                  [--weight 80] [--all-up 95] [--json] [--title "Long ride"]

activity.json is icu_get_activity output, streams.json icu_activity_streams (resolution 1000), both as
returned. Works at three levels, whatever the ride has:
  power + HR   normalized power, intensity, variability, load, work (kJ, kJ/kg), power:HR drift, late-ride
               fade, reps, climbs
  HR only      average and maximum HR, time over the easy cap, HR drift; load is the app's HR estimate
  neither      duration, distance and climbing; ask the rider for effort (RPE)
Reps are intervals.icu's WORK intervals of 2 min or more at 88 % of FTP or harder (needs --ftp), grouped by
similar length. Drift skips the first 10 min and coasting. The late-ride fade (rides of 2.5 h or more) compares
power per heartbeat early (to 40 %) and in the last quarter. Hills, wind, heat and low fuel all move these.
--all-up (rider + bike + gear, kg) compares recorded power with the physics on steady 4-10 % climbs. A power meter
that reads far off, or that jumps between seasons, shows up here before its numbers set an FTP.
With 1000 points a long ride is sampled every 10-20 s, so normalized power comes from intervals.icu, not from
the streams. Thresholds are practice-based (references/bike-analysis.md). No location is read or printed.
"""
import argparse
import json
import statistics
import sys

import ride_plan

WARMUP_S = 600
DRIFT_OK, DRIFT_HIGH = 5.0, 10.0
MIN_DRIFT_MIN = 60
FADE_MIN_S = 9000
FADE_OK, FADE_HIGH = 5.0, 10.0
COAST_W = 40
REP_MIN_S, REP_PCT, SAME_REP = 120, 0.88, 0.12
CV_EVEN, CV_UNEVEN, REP_FADE = 3.0, 6.0, 4.0
CLIMB_MIN_GAIN, CLIMB_DIP = 80, 15


def fmt_time(s):
    s = int(round(s))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def load_inputs(activity, streams):
    with open(activity) as f:
        d = json.load(f)
    pts = []
    if streams:
        with open(streams) as f:
            s = json.load(f)
        cols = s.get("columns", [])
        if "t" in cols:
            pts = [dict(zip(cols, r)) for r in s.get("rows", [])]
    return d.get("activity", d), d.get("intervals") or [], pts


def normalized(act):
    """intervals.icu's normalized power; older connectors only gave EF, which is NP per beat."""
    if act.get("np"):
        return act["np"]
    if act.get("efficiency_factor") and act.get("avg_hr") and act.get("avg_power"):
        return act["efficiency_factor"] * act["avg_hr"]
    return None


def pedalling(pts, lo=WARMUP_S, hi=None):
    return [p for p in pts if p.get("hr") and (p.get("power") or 0) >= COAST_W and p["t"] >= lo and (hi is None or p["t"] < hi)]


def per_beat(ps):
    return statistics.mean(p["power"] for p in ps) / statistics.mean(p["hr"] for p in ps)


def drift(pts):
    """(% power per beat lost second half vs. first, HR first, HR second), or None."""
    ps = pedalling(pts)
    if len(ps) < 40:
        return None
    mid = (ps[0]["t"] + ps[-1]["t"]) / 2
    a, b = [p for p in ps if p["t"] < mid], [p for p in ps if p["t"] >= mid]
    if len(a) < 15 or len(b) < 15:
        return None
    return ((per_beat(a) - per_beat(b)) / per_beat(a) * 100, statistics.mean(p["hr"] for p in a),
            statistics.mean(p["hr"] for p in b))


def hr_drift(pts):
    ps = [p for p in pts if p.get("hr") and p["t"] >= WARMUP_S]
    if len(ps) < 40:
        return None
    mid = (ps[0]["t"] + ps[-1]["t"]) / 2
    a = statistics.mean(p["hr"] for p in ps if p["t"] < mid)
    b = statistics.mean(p["hr"] for p in ps if p["t"] >= mid)
    return (b - a) / a * 100, a, b


def fade(pts):
    if not pts or pts[-1]["t"] < FADE_MIN_S:
        return None
    end = pts[-1]["t"]
    a = pedalling(pts, WARMUP_S, WARMUP_S + (end - WARMUP_S) * 0.4)
    b = pedalling(pts, end * 0.75)
    if len(a) < 15 or len(b) < 15:
        return None
    pw = lambda ps: statistics.mean(p["power"] for p in ps)
    hr = lambda ps: statistics.mean(p["hr"] for p in ps)
    return (per_beat(a) - per_beat(b)) / per_beat(a) * 100, pw(a), hr(a), pw(b), hr(b)


def reps(intervals, ftp):
    if not ftp:
        return []
    work = [i for i in intervals if (i.get("type") or "").upper() == "WORK" and (i.get("moving_s") or 0) >= REP_MIN_S
            and (i.get("avg_power") or 0) >= REP_PCT * ftp]
    groups = []
    for w in work:
        for g in groups:
            if abs(w["moving_s"] - g[0]["moving_s"]) <= SAME_REP * g[0]["moving_s"]:
                g.append(w)
                break
        else:
            groups.append([w])
    return groups


def climbs(pts):
    """Climbs of 80 m or more: (gain m, km, seconds, watts, HR). A dip of up to 15 m stays inside a climb."""
    ps = [p for p in pts if p.get("alt") is not None and p.get("dist_m") is not None]
    out, i = [], 0
    while i < len(ps) - 1:
        low, top, j = i, i, i + 1
        while j < len(ps):
            if ps[j]["alt"] < ps[low]["alt"] and top == low:
                low = top = j
            elif ps[j]["alt"] > ps[top]["alt"]:
                top = j
            elif ps[top]["alt"] - ps[j]["alt"] > CLIMB_DIP:
                break
            j += 1
        gain = ps[top]["alt"] - ps[low]["alt"]
        if gain >= CLIMB_MIN_GAIN:
            seg = ps[low:top + 1]
            pw = [p["power"] for p in seg if p.get("power") is not None]
            hr = [p["hr"] for p in seg if p.get("hr")]
            out.append((gain, (ps[top]["dist_m"] - ps[low]["dist_m"]) / 1000, ps[top]["t"] - ps[low]["t"],
                        statistics.mean(pw) if pw else None, statistics.mean(hr) if hr else None))
        i = max(j, top + 1)
    return out


def power_check(pts, all_up):
    """(windows, recorded/model on road tyres, on gravel) over ~150 s windows of steady 4-10 % climbing, or None."""
    ps = [p for p in pts if p.get("alt") is not None and p.get("dist_m") is not None and p.get("power") is not None]
    ratios, i = {"road": [], "gravel": []}, 0
    gap = statistics.median(b["t"] - a["t"] for a, b in zip(ps, ps[1:])) if len(ps) > 1 else 0
    while i < len(ps) - 1:
        j = i
        while j < len(ps) - 1 and ps[j]["t"] - ps[i]["t"] < 150:
            j += 1
        seg = ps[i:j + 1]
        dt, dd, dh = seg[-1]["t"] - seg[0]["t"], seg[-1]["dist_m"] - seg[0]["dist_m"], seg[-1]["alt"] - seg[0]["alt"]
        steady = max(b["t"] - a["t"] for a, b in zip(seg, seg[1:])) <= 1.6 * gap and min(p.get("speed") or 0 for p in seg) > 1.5
        if dt >= 140 and dd > 200 and steady and 0.04 <= dh / dd <= 0.10:
            v, rho = dd / dt, ride_plan.air_density(seg[0]["alt"], 20)
            for surface in ratios:
                need = v * (all_up * ride_plan.G * (dh / dd + ride_plan.CRR[surface])
                            + 0.5 * rho * ride_plan.CDA["hoods"] * v * v) / ride_plan.DRIVE
                ratios[surface].append(statistics.mean(p["power"] for p in seg) / need)
        i = max(j, i + 1)
    n = len(ratios["road"])
    return (n, statistics.median(ratios["road"]), statistics.median(ratios["gravel"])) if n >= 5 else None


def verdict(v, ok, high, words):
    return ("OK", words[0]) if v < ok else ("NOTE", words[1]) if v < high else ("NOTE", words[2])


def report(act, intervals, pts, a):
    dur, dist, gain = act.get("moving_s") or 0, (act.get("distance_m") or 0) / 1000, act.get("elev_gain_m") or 0
    power, np_ = act.get("avg_power"), normalized(act)
    indoor = act.get("trainer") or act.get("type") == "VirtualRide"
    print(f"Ride: {fmt_time(dur)}" + (f", {dist:.1f} km" if dist else "") + (f", {gain:.0f} m up" if gain else "")
          + f", avg HR {act.get('avg_hr') or '--'}, max {act.get('max_hr') or '--'}" + (" (indoor)" if indoor else ""))
    if power and np_:
        line = f"power {power:.0f} W average, {np_:.0f} W normalized, variability {np_ / power:.2f}"
        if a.ftp:
            inten = np_ / a.ftp
            line += f", intensity {inten:.2f}, load {inten ** 2 * dur / 36:.0f} at FTP {a.ftp:g} W"
        print(line)
        kj = act.get("work_kj") or power * dur / 1000
        print(f"work {kj:.0f} kJ" + (f" = {kj / a.weight:.0f} kJ/kg" if a.weight else "") + f" (~{kj:.0f} kcal burned)")
        used = act.get("ftp")
        if used and a.ftp and abs(used - a.ftp) / a.ftp > 0.03:
            print(f"NOTE intervals.icu scored this ride with FTP {used:g} W, not {a.ftp:g} W; its load ({act.get('load')}) isn't comparable")
        if a.ftp and np_ > a.ftp and dur > 4200:
            print("NOTE normalized power over FTP for more than 70 min: the FTP is set too low, or the power reads high")
    elif act.get("avg_hr"):
        print(f"no power: judged by heart rate; load {act.get('load') or '--'} is intervals.icu's HR estimate")
    else:
        print("no power and no heart rate: ask how hard it felt (RPE 1-10) and use duration x RPE")
    if a.easy_cap:
        hrs = [p["hr"] for p in pts if p.get("hr")]
        if hrs:
            over = sum(1 for h in hrs if h > a.easy_cap) / len(hrs) * 100
            print(f"{'OK' if over < 10 else 'NOTE'} {over:.0f} % of the ride above the easy cap {a.easy_cap}")
    groups = reps(intervals, a.ftp)
    for n, g in enumerate((g for g in groups if len(g) > 1), 1):
        w = [r["avg_power"] for r in g]
        cv = statistics.pstdev(w) / statistics.mean(w) * 100
        change = (w[-1] - w[0]) / w[0] * 100
        print(f"Reps, kind {n}: {len(g)} x ~{fmt_time(statistics.mean(r['moving_s'] for r in g))}: "
              + ", ".join(f"{x:.0f}" for x in w) + f" W = {statistics.mean(w) / a.ftp * 100:.0f} % FTP; "
              f"last rep max HR {g[-1].get('max_hr') or '--'}")
        label = "even" if cv < CV_EVEN else "acceptable" if cv < CV_UNEVEN else "uneven"
        print(f"{'OK' if cv < CV_UNEVEN else 'NOTE'} power variation {cv:.1f} % ({label}), last vs. first {change:+.1f} %"
              + (": fading" if change < -REP_FADE else ""))
        if a.lthr and statistics.mean(w) > a.ftp and all((r.get("max_hr") or 999) < a.lthr for r in g):
            print("NOTE reps over FTP without reaching the bike LTHR: the FTP may be stale (raise a retest)")
    if groups and all(len(g) == 1 for g in groups):
        print("Hard blocks: " + ", ".join(f"{fmt_time(g[0]['moving_s'])} at {g[0]['avg_power']:.0f} W" for g in groups))
    d = drift(pts) if power else None
    if d:
        tag, words = verdict(d[0], DRIFT_OK, DRIFT_HIGH, ("good aerobic durability", "moderate drift", "large drift"))
        print(f"{tag} power:HR drift {d[0]:.1f} % ({words}); HR {d[1]:.0f} -> {d[2]:.0f}"
              + (f"; {dur / 60:.0f} min is short for this, read it loosely" if dur / 60 < MIN_DRIFT_MIN else ""))
    elif not power:
        h = hr_drift(pts)
        if h:
            print(f"HR {h[1]:.0f} -> {h[2]:.0f} from first to second half ({h[0]:+.1f} %); this only means drift if the "
                  "resistance and cadence stayed the same")
    f = fade(pts) if power else None
    if f:
        tag, words = verdict(f[0], FADE_OK, FADE_HIGH, ("holds well when tired", "moderate fade late",
                                                       "large fade late: look at pacing, fuel and heat first"))
        print(f"{tag} late-ride fade {f[0]:+.1f} % power per beat ({f[1]:.0f} W at {f[2]:.0f} bpm -> {f[3]:.0f} W at {f[4]:.0f} bpm; {words})")
    cs = climbs(pts) if not indoor else []
    if cs:
        print("Climbs:")
        for g_, km, secs, w, hr in cs:
            print(f"  {g_:.0f} m over {km:.1f} km ({g_ / max(km, 0.01) / 10:.1f} %), {fmt_time(secs)}, {g_ / secs * 3600:.0f} m/h"
                  + (f", {w:.0f} W" if w else "") + (f", HR {hr:.0f}" if hr else ""))
    if a.all_up and power and not indoor:
        c = power_check(pts, a.all_up)
        if c:
            off = c[2] > 1.10 or c[1] < 0.90
            print(f"{'NOTE' if off else 'OK'} recorded power is {c[1]:.2f}x (road tyres) to {c[2]:.2f}x (gravel) what the physics gives on "
                  f"{c[0]} steady climbs" + ("; the meter may read off (zero offset, one-sided, wrong crank length) or the weight is wrong: "
                  "don't set an FTP from it" if off else ""))
        else:
            print("no steady 4-10 % climbs long enough to check the power meter")
    if (d or f) and gain and dist and gain / dist >= 10:
        print("note: hilly ride; terrain, heat and stops distort drift and fade, so compare it with similar rides only")


def row(act, intervals, pts, a):
    np_, power, dur = normalized(act), act.get("avg_power"), act.get("moving_s") or 0
    out = {"date": act.get("date"), "sport": "ride", "minutes": round(dur / 60), "km": round((act.get("distance_m") or 0) / 1000, 1),
           "elev_m": act.get("elev_gain_m"), "avg_hr": act.get("avg_hr"), "avg_power": power, "np": round(np_) if np_ else None}
    if np_ and a.ftp:
        out.update(intensity=round(np_ / a.ftp, 2), load=round((np_ / a.ftp) ** 2 * dur / 36))
    main = max((g for g in reps(intervals, a.ftp) if len(g) > 1), key=lambda g: sum(r["moving_s"] for r in g), default=None)
    if main:
        w = [r["avg_power"] for r in main]
        out.update(kind="intervals", reps=len(main), rep_s=round(statistics.mean(r["moving_s"] for r in main)),
                   rep_power=round(statistics.mean(w)), rep_cv=round(statistics.pstdev(w) / statistics.mean(w) * 100, 1))
    else:
        d, f = (drift(pts), fade(pts)) if power else (None, None)
        out.update(kind="steady", drift=round(d[0], 1) if d else None, fade=round(f[0], 1) if f else None)
    if a.title:
        out["title"] = a.title
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("activity")
    ap.add_argument("--streams")
    ap.add_argument("--ftp", type=float)
    ap.add_argument("--lthr", type=int, help="threshold heart rate on the bike, not the running one")
    ap.add_argument("--easy-cap", type=int, help="easy-ride HR cap")
    ap.add_argument("--weight", type=float, help="rider's weight in kg, for kJ/kg")
    ap.add_argument("--all-up", type=float, help="rider + bike + gear in kg: check the power meter on climbs")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--title")
    a = ap.parse_args()
    try:
        act, intervals, pts = load_inputs(a.activity, a.streams)
    except (OSError, ValueError) as e:
        sys.exit(f"error: {e}")
    if a.json:
        print(json.dumps(row(act, intervals, pts, a), ensure_ascii=False))
    else:
        report(act, intervals, pts, a)


if __name__ == "__main__":
    main()
