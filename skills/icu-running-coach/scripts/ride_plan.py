#!/usr/bin/env python3
"""Plan a long ride or event: time and power by section, energy, fuel and drink. The cycling
counterpart of race_plan.py.

Usage:
  ride_plan.py ride.json                                   # full plan
  ride_plan.py climb --gain 1500 --km 19 --watts 190 --kg 100 [--start-elev 1100]   # one climb

ride.json:
{
  "title": "Desert century", "start": "2027-09-25T20:00", "units": "mi",      # mi | km
  "rider_kg": 80, "bike_kg": 10, "gear_kg": 3,
  "ftp": 250, "ftp_elev_m": 0,          # FTP and the elevation it was tested at
  "acclimatized": false,                # several weeks at the course's altitude
  "surface": "road",                    # road | mixed | gravel (rolling resistance)
  "position": "hoods",                  # hoods | drops | aero
  "intensity": 0.65,                    # average share of FTP; left out = from the duration table
  "climb_push": 1.08,                   # power on climbs vs. the flat (1.0-1.10)
  "headwind_ms": 0, "temp_c": 25,
  "stop_min_per_hour": 4, "time_limit_h": 14,
  "gut_g_per_h": 60,                    # the most carbohydrate tolerated in training
  "gpx": "course.gpx",                  # a course file, or:
  "sections": [{"name": "First pass", "km": 27, "gain_m": 1500, "loss_m": 0, "start_elev_m": 0}]
}

The speed model is gravity + rolling + air resistance (Martin et al. 1998 [B12]); on measured rides it
is accurate to a few percent when the drag, tyres and wind are known, and here they are typical
values. So read the time as a range. Sustainable intensity by duration is coaching practice, not
research. The loss of aerobic power with altitude uses published equations [B13]. Position and
surface values are typical figures. GPX track points are read for distance and elevation only; no
coordinates are printed. Standard library only.
"""
import argparse
import json
import math
import os
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta

G, DRIVE = 9.81, 0.975
CRR = {"road": 0.005, "mixed": 0.008, "gravel": 0.012}
CDA = {"hoods": 0.38, "drops": 0.34, "aero": 0.28}
MAX_SPEED = {"road": 15.5, "mixed": 13.0, "gravel": 10.0}      # m/s on descents, brakes included
# moving hours -> share of FTP a trained amateur can plan on (practice; long events are ridden easier than they feel)
SUSTAIN = [(1, 0.95), (2, 0.86), (3, 0.80), (4, 0.76), (6, 0.70), (8, 0.66), (12, 0.60), (16, 0.56), (24, 0.50)]
MI = 1.609344


def aero_loss(elev_m, acclimatized):
    """Share of sea-level aerobic power left at an elevation [B13]."""
    x = max(0.0, elev_m) / 1000
    y = -1.12 * x * x - 1.90 * x + 99.9 if acclimatized else 0.178 * x ** 3 - 1.43 * x * x - 4.07 * x + 100
    return min(y, 100.0) / 100


def air_density(elev_m, temp_c):
    return 1.225 * math.exp(-max(elev_m, -100) / 8500) * 288.15 / (273.15 + temp_c)


def speed(watts, kg, grade, crr, cda, rho, wind=0.0, cap=15.5):
    """Steady speed (m/s) at a power on a gradient (rise over run)."""
    th = math.atan(grade)
    slope = kg * G * (math.sin(th) + crr * math.cos(th))

    def need(v):
        air = v + wind
        return v * (slope + 0.5 * rho * cda * air * abs(air)) / DRIVE

    lo, hi = 0.3, cap
    if need(hi) <= watts:
        return hi
    for _ in range(50):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if need(mid) < watts else (lo, mid)
    return lo


def sustain(hours):
    if hours <= SUSTAIN[0][0]:
        return SUSTAIN[0][1]
    for (h0, s0), (h1, s1) in zip(SUSTAIN, SUSTAIN[1:]):
        if hours <= h1:
            return s0 + (s1 - s0) * (hours - h0) / (h1 - h0)
    return SUSTAIN[-1][1]


def read_gpx(path):
    pts = []
    for el in ET.parse(path).getroot().iter():
        if el.tag.rsplit("}", 1)[-1] in ("trkpt", "rtept"):
            ele = next((float(c.text) for c in el if c.tag.rsplit("}", 1)[-1] == "ele" and c.text), None)
            pts.append((float(el.get("lat")), float(el.get("lon")), ele))
    if len(pts) < 2 or any(p[2] is None for p in pts):
        raise ValueError("the GPX needs track points with elevation")
    dist, prof = 0.0, [(0.0, pts[0][2])]
    for a, b in zip(pts, pts[1:]):
        la1, la2 = math.radians(a[0]), math.radians(b[0])
        h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin(math.radians(b[1] - a[1]) / 2) ** 2
        dist += 2 * 6371000 * math.asin(math.sqrt(h))
        prof.append((dist, b[2]))
    return resample(prof)


def resample(prof, step=200.0):
    """Even steps, elevation smoothed over 600 m, so GPS noise doesn't add climbing."""
    total, out, i = prof[-1][0], [], 0
    n = max(2, int(total // step) + 1)
    for k in range(n + 1):
        d = min(k * step, total)
        while i < len(prof) - 2 and prof[i + 1][0] < d:
            i += 1
        (d0, e0), (d1, e1) = prof[i], prof[i + 1]
        out.append((d, e0 if d1 == d0 else e0 + (e1 - e0) * (d - d0) / (d1 - d0)))
        if d >= total:
            break
    return [(d, sum(e for _, e in out[max(0, j - 1):j + 2]) / len(out[max(0, j - 1):j + 2])) for j, (d, _) in enumerate(out)]


def pieces_from_profile(prof, chunk_m):
    """(section index, metres, grade, elevation) for each step; sections are equal distances."""
    return [(int(d0 // chunk_m), d1 - d0, (e1 - e0) / (d1 - d0), (e0 + e1) / 2)
            for (d0, e0), (d1, e1) in zip(prof, prof[1:]) if d1 > d0]


def pieces_from_sections(sections):
    """Split each section into its climbing, descending and flat part (6 % grades unless it is steeper)."""
    out = []
    for i, s in enumerate(sections):
        m, up, down = s["km"] * 1000, float(s.get("gain_m", 0)), float(s.get("loss_m", 0))
        e = float(s.get("start_elev_m", 0))
        if up + down > 0:
            net = max((up + down) / m, 0.0)
            grade = max(net, min(0.06, max(net * 1.3, 0.03)))
            up_m, down_m = up / grade, down / grade
        else:
            grade = up_m = down_m = 0.0
        flat = max(0.0, m - up_m - down_m)
        if flat:
            out.append((i, flat, 0.0, e))
        for k in range(10 if up_m else 0):
            out.append((i, up_m / 10, grade, e + up * (k + 0.5) / 10))
        for k in range(10 if down_m else 0):
            out.append((i, down_m / 10, -grade, e + up - down * (k + 0.5) / 10))
    return out


def simulate(pieces, spec, share, power_scale=1.0):
    kg = spec["rider_kg"] + spec.get("bike_kg", 10) + spec.get("gear_kg", 0)
    surface = spec.get("surface", "road")
    crr, cda = CRR[surface], CDA[spec.get("position", "hoods")]
    base = aero_loss(spec.get("ftp_elev_m", 0), spec.get("acclimatized", False))
    push = float(spec.get("climb_push", 1.08))
    out = {}
    for idx, m, grade, elev in pieces:
        alt = min(1.0, aero_loss(elev, spec.get("acclimatized", False)) / base)
        want = spec["ftp"] * share * power_scale * alt * (push if grade > 0.03 else 0.4 if grade < -0.025 else 1.0)
        v = speed(want, kg, grade, crr, cda, air_density(elev, spec.get("temp_c", 20)), spec.get("headwind_ms", 0), MAX_SPEED[surface])
        s = out.setdefault(idx, {"m": 0.0, "s": 0.0, "up": 0.0, "j": 0.0, "climb_w": [], "slow": 99.0})
        s["m"] += m
        s["s"] += m / v
        s["up"] += max(0.0, grade * m)
        s["j"] += want * m / v
        s["slow"] = min(s["slow"], v)
        if grade > 0.03:
            s["climb_w"].append((want, m / v))
    return out


def hhmm(sec):
    return f"{int(sec // 3600)}:{int(sec % 3600 // 60):02d}"


def fuel_target(hours):
    return (0, 30) if hours < 1.25 else (30, 60) if hours < 2.5 else (60, 90)


def plan(spec, base_dir="."):
    mi = spec.get("units", "km") == "mi"
    unit, per = ("mi", MI) if mi else ("km", 1.0)
    if spec.get("gpx"):
        path = spec["gpx"] if os.path.isabs(spec["gpx"]) else os.path.join(base_dir, spec["gpx"])
        prof = read_gpx(path)
        total_km = prof[-1][0] / 1000
        chunk = 10 * per if total_km > 60 * per else 5 * per
        pieces = pieces_from_profile(prof, chunk * 1000)
        names = {}
    elif spec.get("sections"):
        pieces = pieces_from_sections(spec["sections"])
        names = {i: s.get("name", f"section {i + 1}") for i, s in enumerate(spec["sections"])}
        chunk = None
    else:
        raise ValueError("give a gpx or sections")
    share = spec.get("intensity")
    if share is None:
        share = 0.65
        for _ in range(12):
            share = sustain(sum(s["s"] for s in simulate(pieces, spec, share).values()) / 3600)
    mid = simulate(pieces, spec, share)
    moving = sum(s["s"] for s in mid.values())
    fast = sum(s["s"] for s in simulate(pieces, spec, share, 1.07).values())
    slow = sum(s["s"] for s in simulate(pieces, spec, share, 0.88).values())
    stop = spec.get("stop_min_per_hour", 4) / 60
    limit_share = sustain(moving / 3600)
    lines = [f"# {spec.get('title', 'Ride plan')}"]
    dist, up = sum(s["m"] for s in mid.values()) / 1000, sum(s["up"] for s in mid.values())
    climb = f"{up * 3.28084:,.0f} ft" if mi else f"{up:,.0f} m"
    lines.append(f"{dist / per:.0f} {unit}, {climb} of climbing, {share * 100:.0f} % of FTP {spec['ftp']:g} W (before altitude)")
    lines.append(f"Moving time ~{hhmm(moving)} (range {hhmm(fast)}-{hhmm(slow)}); with stops ~{hhmm(moving * (1 + stop))} "
                 f"(up to {hhmm(slow * (1 + stop))})")
    if share > limit_share + 0.03:
        lines.append(f"NOTE {share * 100:.0f} % is above what usually holds for {moving / 3600:.0f} h (~{limit_share * 100:.0f} %): "
                     "expect a fade, or plan easier")
    if spec.get("time_limit_h"):
        lim = spec["time_limit_h"] * 3600
        room = lim - moving * (1 + stop)
        ok = lim >= slow * (1 + stop)
        lines.append(f"{'OK' if ok else 'NOTE'} time limit {spec['time_limit_h']:g} h: "
                     + (f"{hhmm(room)} to spare on the middle estimate" if room >= 0 else f"over by {hhmm(-room)} on the middle estimate")
                     + ("" if ok else "; the slow end misses it"))
    lines += ["", f"| Section | {unit} | Climb | Power (climbs) | {'mph' if mi else 'km/h'} | Time | Elapsed |" , "|---|---|---|---|---|---|---|"]
    t = 0.0
    start = datetime.fromisoformat(spec["start"]) if spec.get("start") else None
    for i in sorted(mid):
        s = mid[i]
        t += s["s"] * (1 + stop)
        w = s["climb_w"]
        cw = f" ({sum(a * b for a, b in w) / sum(b for _, b in w):.0f} W)" if w else ""
        name = names.get(i) or f"{i * chunk / per:.0f}-{min((i + 1) * chunk, dist) / per:.0f} {unit}"
        clock = f", {(start + timedelta(seconds=t)).strftime('%a %H:%M')}" if start else ""
        lines.append(f"| {name} | {s['m'] / 1000 / per:.0f} | {s['up'] * 3.28084:.0f} ft | " .replace(" ft", " ft" if mi else " m")
                     if mi else f"| {name} | {s['m'] / 1000:.0f} | {s['up']:.0f} m | ")
        lines[-1] += f"{s['j'] / s['s']:.0f} W{cw} | {s['m'] / s['s'] * 3.6 / per:.1f} | {hhmm(s['s'])} | {hhmm(t)}{clock} |"
    crawl = min(s["slow"] for s in mid.values()) * 3.6
    if crawl < 7:
        lines.append(f"\nNOTE the steepest part is only ~{crawl / per:.1f} {'mph' if mi else 'km/h'}: check the easiest gear "
                     "allows 60+ rpm there")
    hours = moving * (1 + stop) / 3600
    lo, hi = fuel_target(hours)
    gut = spec.get("gut_g_per_h")
    aim = min(hi, gut) if gut else lo
    kj = sum(s["j"] for s in mid.values()) / 1000
    lines += ["", "## Fuel and drink",
              f"Work ~{kj:,.0f} kJ, about {kj:,.0f} kcal. Eating can't cover that on a long ride, so start fuelled and eat from the first half hour.",
              f"Carbohydrate: aim {aim} g/h ({lo}-{hi} g/h fits this duration [S36, S37]), ~{aim * hours:,.0f} g in all"
              + (f"; {gut} g/h is the most practised so far, so train the gut before going higher" if gut and gut < hi else "")
              + ("" if gut else "; practise it on long rides before going higher") + "."]
    hot = spec.get("temp_c", 20) >= 28
    lines.append(f"Drink to thirst, typically {'0.6-1.0' if hot else '0.4-0.8'} l/h{' in this heat' if hot else ''} "
                 f"(~{(0.8 if hot else 0.6) * hours:.0f} l in all, so plan refills), with sodium on anything over 2 h [S36, S38].")
    if hot:
        lines.append("Heat: ride by heart rate and feel, not power; stop and cool down with dizziness, chills or confusion [S40].")
    return "\n".join(lines)


def cmd_climb(a):
    grade = a.gain / math.sqrt(max((a.km * 1000) ** 2 - a.gain ** 2, 1))
    elev = a.start_elev + a.gain / 2
    v = speed(a.watts, a.kg, grade, CRR[a.surface], CDA["hoods"], air_density(elev, a.temp), 0)
    secs = a.km * 1000 / v
    print(f"{a.gain:.0f} m over {a.km:g} km ({grade * 100:.1f} %) at {a.watts:g} W, {a.kg:g} kg all-up: ~{hhmm(secs)} "
          f"at {v * 3.6:.1f} km/h, {a.gain / secs * 3600:.0f} m/h")


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "climb":
        ap = argparse.ArgumentParser(prog="ride_plan.py climb")
        ap.add_argument("--gain", type=float, required=True, help="metres")
        ap.add_argument("--km", type=float, required=True)
        ap.add_argument("--watts", type=float, required=True)
        ap.add_argument("--kg", type=float, required=True, help="rider + bike + gear")
        ap.add_argument("--start-elev", type=float, default=0)
        ap.add_argument("--temp", type=float, default=20)
        ap.add_argument("--surface", choices=sorted(CRR), default="road")
        cmd_climb(ap.parse_args(sys.argv[2:]))
        return
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ride")
    a = ap.parse_args()
    try:
        with open(a.ride) as f:
            spec = json.load(f)
        for key in ("rider_kg", "ftp"):
            if not spec.get(key):
                raise ValueError(f"{key} is needed")
        print(plan(spec, os.path.dirname(os.path.abspath(a.ride))))
    except (OSError, ValueError, KeyError) as e:
        sys.exit(f"error: {e}")


if __name__ == "__main__":
    main()
