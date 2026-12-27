#!/usr/bin/env python3
"""Cycling numbers: power and heart-rate zones, watts <-> % FTP, FTP from a test or a power curve,
ride load, and what a wrong FTP did to past loads. The cycling counterpart of paces.py.

Usage:
  power.py zones --ftp 250 [--lthr 158] [--weight 80]       # Coggan levels (percent of FTP / bike LTHR)
  power.py zones --settings settings.json [--indoor]        # the rider's own zones (icu_athlete_settings)
  power.py convert --ftp 250 200 180-200 88-94%             # watts <-> % FTP
  power.py test --protocol 20min --watts 270 [--weight 80]  # FTP from a test: 20min | ramp | 60min
  power.py curve curve.json [--ftp 250] [--today 2027-03-01]  # what icu_power_curve efforts say about FTP
  power.py load --ftp 250 --np 190 --minutes 180            # intensity factor, load, work
  power.py rescale --load 300 --old-ftp 250 --new-ftp 280   # a past load under another FTP
  power.py bike-lthr --run-lthr 170                         # a starting range until a bike test exists

FTP is an estimate of threshold power, not a measurement of it: the 20-minute test agrees with the
lactate steady state on average (bias 1.4 %) but by up to ~9 % either way for one rider [B1]. So
treat a change under ~3 % as noise, and let how sessions feel settle the rest.
Heart rate on the bike has its own threshold, lower than running's [B3]; never pass the running one.
Percent bands and formulas are coaching convention (Coggan) [B2]. Standard library only.
"""
import argparse
import json
import re
import sys
from datetime import date

# (zone, name, low % FTP, high % FTP, low % LTHR, high % LTHR, use)
LEVELS = [
    ("Z1", "Active recovery", 0, 55, 0, 68, "recovery spins, the easy part between reps"),
    ("Z2", "Endurance", 56, 75, 69, 83, "most riding, long rides"),
    ("Z3", "Tempo", 76, 90, 84, 94, "steady climbs, long-event pace work"),
    ("Z4", "Threshold", 91, 105, 95, 105, "8-20 min reps"),
    ("Z5", "VO2max", 106, 120, 106, None, "3-5 min reps"),
    ("Z6", "Anaerobic", 121, 150, None, None, "30 s - 2 min reps"),
    ("Z7", "Neuromuscular", 151, None, None, None, "sprints"),
]
PROTOCOLS = {"20min": 0.95, "ramp": 0.75, "60min": 1.0}
CURVE = [(3600, 1.0), (2400, 0.98), (1200, 0.95)]       # share of FTP-equivalent by duration (practice)
CURVE_FRESH_DAYS = 90
NOISE_PCT = 3.0


def fmt_range(lo, hi, unit):
    if not lo:
        return f"< {hi} {unit}"
    if hi is None:
        return f"> {lo} {unit}"
    return f"{lo}-{hi} {unit}"


def level_table(ftp=None, lthr=None):
    rows = []
    for z, name, plo, phi, hlo, hhi, use in LEVELS:
        watts = fmt_range(round(ftp * plo / 100), None if phi is None else round(ftp * phi / 100), "W") if ftp else ""
        hr = ""
        if lthr and hlo is not None:
            hr = fmt_range(round(lthr * hlo / 100), None if hhi is None else round(lthr * hhi / 100), "bpm")
        rows.append((z, name, fmt_range(plo, phi, "%"), watts, hr, use))
    return rows


def own_table(ride, indoor=False):
    """The rider's bands as intervals.icu stores them: upper bounds, % of FTP and bpm."""
    ftp = (ride.get("indoor_ftp") if indoor else None) or ride.get("ftp")
    rows = []
    pz, names = ride.get("power_zones") or [], ride.get("power_zone_names") or []
    lo = 0
    for i, hi in enumerate(pz):
        top = None if hi >= 900 else hi
        rows.append((f"Z{i + 1}", names[i] if i < len(names) else "", fmt_range(lo, top, "%"),
                     fmt_range(round(ftp * lo / 100), None if top is None else round(ftp * top / 100), "W") if ftp else ""))
        lo = hi + 1
    hr, lo = [], 0
    for i, hi in enumerate(ride.get("hr_zones") or []):
        hr.append((f"Z{i + 1}", fmt_range(lo, hi, "bpm")))
        lo = hi + 1
    return ftp, rows, hr


def print_rows(head, rows):
    print("| " + " | ".join(head) + " |")
    print("|" + "---|" * len(head))
    for r in rows:
        print("| " + " | ".join(str(x) for x in r) + " |")


def cmd_zones(a):
    if a.settings:
        with open(a.settings) as f:
            data = json.load(f)
        ride = data.get("ride", data)
        if ride.get("found") is False:
            sys.exit("error: no ride settings in intervals.icu")
        ftp, rows, hr = own_table(ride, a.indoor)
        print(f"Cycling zones from intervals.icu: FTP {ftp or 'not set'}{' W' if ftp else ''}, bike LTHR {ride.get('lthr') or 'not set'}")
        if not ftp:
            print("NOTE no FTP: steer by heart rate and effort, and don't trust ride loads based on power")
        if rows:
            print_rows(["Zone", "Name", "% FTP", "Power"], rows)
        if hr:
            print_rows(["Zone", "Heart rate"], hr)
        return
    if not (a.ftp or a.lthr):
        sys.exit("error: pass --ftp and/or --lthr (the bike's own LTHR), or --settings")
    print("Cycling zones (Coggan levels)" + (f", FTP {a.ftp:g} W" if a.ftp else ", no FTP")
          + (f" = {a.ftp / a.weight:.2f} W/kg" if a.ftp and a.weight else "") + (f", bike LTHR {a.lthr}" if a.lthr else ""))
    print_rows(["Zone", "Name", "% FTP", "Power", "Heart rate", "Use"], level_table(a.ftp, a.lthr))


def cmd_convert(a):
    for v in a.values:
        m = re.fullmatch(r"(\d+(?:\.\d+)?)(?:-(\d+(?:\.\d+)?))?(%?)", v)
        if not m:
            sys.exit(f"error: {v!r} is not watts or a percentage")
        nums = [float(x) for x in m.groups()[:2] if x]
        if m.group(3):
            print(f"{v} FTP = " + "-".join(f"{a.ftp * n / 100:.0f}" for n in nums) + " W")
        else:
            print(f"{v} W = " + "-".join(f"{n / a.ftp * 100:.0f}" for n in nums) + " % FTP")


def cmd_test(a):
    ftp = a.watts * PROTOCOLS[a.protocol]
    what = {"20min": "95 % of the 20-min average", "ramp": "75 % of the best minute", "60min": "the 60-min average"}[a.protocol]
    print(f"FTP ≈ {ftp:.0f} W ({what})" + (f" = {ftp / a.weight:.2f} W/kg" if a.weight else ""))
    if a.protocol != "60min":
        print("One rider can sit several percent either side of the estimate; confirm it with a threshold session "
              "(3 x 10 min at 95-100 % should be hard but even).")
    print("Say where it was done: indoor and outdoor power often differ, so keep the test and the training on the same setup.")


def cmd_curve(a):
    with open(a.curve) as f:
        data = json.load(f)
    today = date.fromisoformat(a.today) if a.today else date.today()
    by = {e["seconds"]: e for e in data.get("efforts", [])}
    found = []
    for secs, share in CURVE:
        e = by.get(secs)
        if e:
            d = e.get("date")
            age = (today - date.fromisoformat(d)).days if d else None
            found.append((e["watts"] * share, secs, e["watts"], d, age))
            print(f"best {secs // 60} min: {e['watts']:.0f} W ({d or 'date unknown'}"
                  + (f", {age} days ago" if age is not None else "") + f") -> FTP at least ~{e['watts'] * share:.0f} W then")
    if not found:
        print("no efforts of 20 min or more with power; an FTP can't be read from this range")
        return
    top = max(found)
    print(f"Floor: ~{top[0]:.0f} W. Efforts from ordinary rides are rarely maximal, so this is a floor, not a test result.")
    if top[4] is None or top[4] > CURVE_FRESH_DAYS:
        print(f"NOTE older than {CURVE_FRESH_DAYS} days: use it to judge past loads, not to set today's FTP")
    elif a.ftp and top[0] > a.ftp * (1 + NOISE_PCT / 100):
        print(f"NOTE {top[0] / a.ftp * 100 - 100:.0f} % above the set FTP ({a.ftp:g} W): propose a test or an update")
    elif a.ftp:
        print(f"OK consistent with the set FTP ({a.ftp:g} W)")


def ride_load(ftp, np_, minutes):
    intensity = np_ / ftp
    return intensity, intensity ** 2 * minutes / 60 * 100


def cmd_load(a):
    i, load = ride_load(a.ftp, a.np, a.minutes)
    print(f"intensity {i:.2f}, load {load:.0f}")
    if i > 1.0 and a.minutes > 70:
        print("NOTE over 100 % of FTP for more than an hour isn't possible: the FTP is set too low (or the power reads high)")


def cmd_rescale(a):
    new = a.load * (a.old_ftp / a.new_ftp) ** 2
    print(f"load {a.load:g} at FTP {a.old_ftp:g} W = {new:.0f} at FTP {a.new_ftp:g} W ({new / a.load * 100 - 100:+.0f} %)")


def cmd_lthr(a):
    lo, hi = a.run_lthr - 15, a.run_lthr - 5
    print(f"Bike LTHR probably {lo}-{hi} bpm (running {a.run_lthr}). Start easy rides from the low end: endurance under "
          f"~{round(lo * 0.83)} bpm.")
    print("This is a placeholder [B3]: in triathletes the gap averaged ~13 bpm for men but varied widely. "
          "Replace it with the average HR of the last 20 min of a 30-min all-out ride.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("zones")
    p.add_argument("--ftp", type=float)
    p.add_argument("--lthr", type=int, help="threshold heart rate on the bike")
    p.add_argument("--weight", type=float)
    p.add_argument("--settings", help="icu_athlete_settings output")
    p.add_argument("--indoor", action="store_true", help="use the indoor FTP when it is set")
    p = sub.add_parser("convert")
    p.add_argument("--ftp", type=float, required=True)
    p.add_argument("values", nargs="+")
    p = sub.add_parser("test")
    p.add_argument("--protocol", choices=sorted(PROTOCOLS), default="20min")
    p.add_argument("--watts", type=float, required=True)
    p.add_argument("--weight", type=float)
    p = sub.add_parser("curve")
    p.add_argument("curve")
    p.add_argument("--ftp", type=float)
    p.add_argument("--today")
    p = sub.add_parser("load")
    for x in ("--ftp", "--np", "--minutes"):
        p.add_argument(x, type=float, required=True)
    p = sub.add_parser("rescale")
    for x in ("--load", "--old-ftp", "--new-ftp"):
        p.add_argument(x, type=float, required=True)
    p = sub.add_parser("bike-lthr")
    p.add_argument("--run-lthr", type=int, required=True)
    a = ap.parse_args()
    {"zones": cmd_zones, "convert": cmd_convert, "test": cmd_test, "curve": cmd_curve, "load": cmd_load,
     "rescale": cmd_rescale, "bike-lthr": cmd_lthr}[a.cmd](a)


if __name__ == "__main__":
    main()
