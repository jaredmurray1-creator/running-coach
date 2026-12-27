#!/usr/bin/env python3
"""Behaviour tests for the cycling module and the combined week, on fictional data only.

Run from the repository root:  python3 -m unittest discover -s tests -v
"""
import json
import pathlib
import subprocess
import sys
import unittest
from datetime import date, timedelta

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_scripts import TempDir, run  # noqa: E402

import analyze_ride  # noqa: E402
import check_week  # noqa: E402
import icu_workout  # noqa: E402
import power  # noqa: E402
import ride_plan  # noqa: E402
import ride_season  # noqa: E402


class Power(TempDir):
    def test_levels_follow_ftp_and_the_bikes_lthr(self):
        out = run("power.py", "zones", "--ftp", 200, "--lthr", 150, "--weight", 80).stdout
        self.assertIn("2.50 W/kg", out)
        self.assertIn("| Z4 | Threshold | 91-105 % | 182-210 W | 142-158 bpm |", out)

    def test_own_zones_from_settings_and_a_missing_ftp(self):
        ride = {"found": True, "ftp": 250, "indoor_ftp": 240, "lthr": 155, "power_zones": [55, 75, 999], "hr_zones": [120, 135, 185]}
        path = self.write("s.json", {"found": True, "lthr": 170, "ride": ride})
        self.assertIn("140-188 W", run("power.py", "zones", "--settings", path).stdout)
        self.assertIn("FTP 240 W", run("power.py", "zones", "--settings", path, "--indoor").stdout)
        path = self.write("n.json", {"ride": {"found": True, "ftp": None, "lthr": 155}})
        self.assertIn("NOTE no FTP", run("power.py", "zones", "--settings", path).stdout)

    def test_ftp_tests(self):
        self.assertIn("FTP ≈ 247 W", run("power.py", "test", "--watts", 260).stdout)
        self.assertIn("FTP ≈ 240 W", run("power.py", "test", "--protocol", "ramp", "--watts", 320).stdout)

    def test_curve_is_a_floor_and_old_efforts_dont_set_todays_ftp(self):
        path = self.write("c.json", {"type": "Ride", "efforts": [{"seconds": 1200, "watts": 280, "date": "2026-05-01"},
                                                                 {"seconds": 3600, "watts": 255, "date": "2026-05-01"}]})
        old = run("power.py", "curve", path, "--ftp", 250, "--today", "2027-03-01").stdout
        self.assertIn("Floor: ~266 W", old)
        self.assertIn("not to set today's FTP", old)
        self.assertIn("propose a test", run("power.py", "curve", path, "--ftp", 250, "--today", "2026-05-20").stdout)

    def test_load_math(self):
        self.assertEqual(round(power.ride_load(250, 250, 60)[1]), 100)
        self.assertIn("isn't possible", run("power.py", "load", "--ftp", 250, "--np", 256, "--minutes", 170).stdout)
        self.assertIn("= 239 at FTP 280 W", run("power.py", "rescale", "--load", 300, "--old-ftp", 250, "--new-ftp", 280).stdout)


def ride_streams(hours, late_watts=180, hr=135, step=15):
    rows = []
    for i in range(int(hours * 3600 / step)):
        t = i * step
        rows.append([t, late_watts if t > hours * 3600 * 0.7 else 180, 85, hr, t * 7.0, 100.0, 7.0])
    return {"columns": ["t", "power", "cadence", "hr", "dist_m", "alt", "speed"], "rows": rows}


class AnalyzeRide(TempDir):
    def activity(self, **extra):
        act = {"id": "i1", "date": "2027-04-04", "type": "Ride", "distance_m": 100000, "moving_s": 14400, "avg_hr": 135, "max_hr": 150,
               "elev_gain_m": 300, "avg_power": 180, "np": 190, "load": 231}
        act.update(extra)
        return {"activity": act, "intervals": []}

    def test_steady_ride_holds_and_a_fading_one_is_flagged(self):
        a = self.write("a.json", self.activity())
        ok = run("analyze_ride.py", a, "--streams", self.write("s.json", ride_streams(4)), "--ftp", 250, "--weight", 80).stdout
        self.assertIn("intensity 0.76, load 231", ok)
        self.assertIn("OK late-ride fade", ok)
        self.assertIn("2592 kJ = 32 kJ/kg", ok)
        bad = run("analyze_ride.py", a, "--streams", self.write("s2.json", ride_streams(4, late_watts=150))).stdout
        self.assertIn("large fade late", bad)

    def test_ride_scored_with_another_ftp_is_reported(self):
        out = run("analyze_ride.py", self.write("a.json", self.activity(ftp=220)), "--ftp", 250).stdout
        self.assertIn("scored this ride with FTP 220 W, not 250 W", out)

    def test_hr_only_ride_never_shows_watts(self):
        act = self.activity(type="VirtualRide", distance_m=None, avg_power=None, np=None, moving_s=2700)
        s = ride_streams(0.75)
        s = {"columns": ["t", "hr"], "rows": [[r[0], 130 + r[0] / 270] for r in s["rows"]]}
        out = run("analyze_ride.py", self.write("a.json", act), "--streams", self.write("s.json", s), "--easy-cap", 130).stdout
        self.assertIn("no power: judged by heart rate", out)
        self.assertIn("above the easy cap 130", out)
        self.assertIn("resistance and cadence stayed the same", out)
        self.assertNotIn(" W ", out)

    def test_reps_are_grouped_and_judged(self):
        ivs = []
        for w in (242, 240, 228):
            ivs += [{"type": "WORK", "moving_s": 600, "avg_power": w, "max_hr": 152}, {"type": "RECOVERY", "moving_s": 300, "avg_power": 110}]
        data = self.activity()
        data["intervals"] = ivs
        path = self.write("a.json", data)
        out = run("analyze_ride.py", path, "--ftp", 245, "--lthr", 155).stdout
        self.assertIn("3 x ~10:00", out)
        self.assertIn("fading", out)
        row = json.loads(run("analyze_ride.py", path, "--ftp", 245, "--json").stdout)
        self.assertEqual((row["kind"], row["reps"], row["rep_power"]), ("intervals", 3, 237))

    def test_power_meter_check_finds_a_meter_that_reads_high(self):
        kg, grade, v = 90, 0.06, 3.0
        rho = ride_plan.air_density(500, 20)
        true = v * (kg * ride_plan.G * (grade + ride_plan.CRR["road"]) + 0.5 * rho * ride_plan.CDA["hoods"] * v * v) / ride_plan.DRIVE
        for factor, word in ((1.0, "OK recorded power"), (1.3, "the meter may read off")):
            rows = [[t, true * factor, 70, 150, v * t, 500 + v * t * grade, v] for t in range(0, 1800, 10)]
            s = {"columns": ["t", "power", "cadence", "hr", "dist_m", "alt", "speed"], "rows": rows}
            out = run("analyze_ride.py", self.write("a.json", self.activity()), "--streams", self.write("s.json", s), "--all-up", kg).stdout
            self.assertIn(word, out)

    def test_older_connector_without_np_still_gives_normalized_power(self):
        self.assertAlmostEqual(analyze_ride.normalized({"avg_power": 200, "efficiency_factor": 1.6, "avg_hr": 140}), 224)


class RidePlan(TempDir):
    def test_model_is_physical(self):
        v = ride_plan.speed(200, 85, 0.0, 0.005, 0.32, 1.225)
        self.assertTrue(9.0 < v < 10.0, v)                      # 200 W on the flat: ~33-36 km/h
        up = ride_plan.speed(250, 80, 0.08, 0.004, 0.35, 1.1)
        self.assertAlmostEqual(up * 3.6, 13.0, delta=0.8)       # 250 W, 80 kg, 8 %: ~13 km/h
        self.assertLess(ride_plan.speed(200, 95, 0.05, 0.005, 0.38, 1.2), ride_plan.speed(200, 80, 0.05, 0.005, 0.38, 1.2))

    def test_altitude_costs_power_and_acclimatization_gives_some_back(self):
        self.assertAlmostEqual(ride_plan.aero_loss(2500, False), 0.837, places=2)
        self.assertGreater(ride_plan.aero_loss(2500, True), ride_plan.aero_loss(2500, False))
        self.assertEqual(ride_plan.aero_loss(-80, False), 1.0)

    SPEC = {"title": "Test", "rider_kg": 80, "bike_kg": 10, "ftp": 250, "gut_g_per_h": 50,
            "sections": [{"name": "Flat", "km": 60}, {"name": "Pass", "km": 20, "gain_m": 1200}, {"name": "Down", "km": 20, "loss_m": 1200, "start_elev_m": 1200}]}

    def test_sections_keep_distance_and_climbing(self):
        pieces = ride_plan.pieces_from_sections(self.SPEC["sections"])
        self.assertAlmostEqual(sum(p[1] for p in pieces), 100000, delta=1)
        self.assertAlmostEqual(sum(p[1] * p[2] for p in pieces if p[2] > 0), 1200, delta=1)

    def test_plan_output(self):
        out = run("ride_plan.py", self.write("r.json", dict(self.SPEC, time_limit_h=2, start="2027-06-05T06:00"))).stdout
        self.assertIn("100 km, 1,200 m of climbing", out)
        self.assertIn("NOTE time limit 2 h: over by", out)
        self.assertIn("aim 50 g/h", out)
        self.assertIn("Sat 0", out)
        self.assertIn("| 1200 m |", out)
        self.assertIn("3937 ft", run("ride_plan.py", self.write("m.json", dict(self.SPEC, units="mi"))).stdout)

    def test_too_hard_an_intensity_is_flagged(self):
        self.assertIn("expect a fade", run("ride_plan.py", self.write("r.json", dict(self.SPEC, intensity=0.95))).stdout)

    def test_gpx_gives_the_course_without_coordinates(self):
        pts = "".join(f'<trkpt lat="{45 + i * 0.0009:.5f}" lon="7.12345"><ele>{500 + i * 5}</ele></trkpt>' for i in range(101))
        (self.dir / "c.gpx").write_text(f'<gpx xmlns="http://www.topografix.com/GPX/1/1"><trk><trkseg>{pts}</trkseg></trk></gpx>')
        spec = {"rider_kg": 80, "ftp": 250, "gpx": "c.gpx"}
        out = run("ride_plan.py", self.write("r.json", spec)).stdout
        self.assertIn("10 km,", out)
        self.assertNotIn("7.12345", out)

    def test_bad_input_is_a_clear_error(self):
        proc = run("ride_plan.py", self.write("r.json", {"rider_kg": 80}))
        self.assertIn("error: ftp is needed", proc.stderr)


class RideSeason(TempDir):
    SPEC = {"title": "T", "start": "2027-03-01", "event": {"name": "Long one", "date": "2027-09-25", "hours": 13},
            "current": {"ride_min": 90, "long_min": 45}, "max_week_min": 540, "max_long_min": 360, "run_min": 120, "rhythm": 3}

    def test_growth_stays_within_the_rules(self):
        weeks = ride_season.generate(dict(self.SPEC))["weeks"]
        best, best_long = 90, 45
        for w in weeks:
            if w["role"] != "build":
                continue
            self.assertLessEqual(w["ride_min"], max(best * 1.12, best + 30) + 5, w["week_start"])
            self.assertLessEqual(w["long_min"], max(best_long * 1.2, best_long + 30) + 5, w["week_start"])
            best, best_long = max(best, w["ride_min"]), max(best_long, w["long_min"])
        self.assertLessEqual(best, 540)

    def test_shape(self):
        weeks = ride_season.generate(dict(self.SPEC))["weeks"]
        self.assertEqual([w["role"] for w in weeks[-4:]], ["taper", "event", "recovery", "recovery"])
        self.assertTrue(any(w["second_long_min"] for w in weeks if w["phase"] == "specific"))
        self.assertFalse(any(w["second_long_min"] for w in weeks if w["phase"] == "base"))
        event = next(w for w in weeks if w["role"] == "event")
        self.assertLessEqual(date.fromisoformat(event["week_start"]), date(2027, 9, 25))

    def test_a_thin_plan_warns(self):
        plan = ride_season.generate(dict(self.SPEC, max_week_min=240, max_long_min=150))
        self.assertTrue(any("the longest day allowed" in w for w in plan["warnings"]))
        self.assertTrue(any("thin for a 13 h event" in w for w in plan["warnings"]))

    def test_replan_keeps_the_past_and_actuals_fill_it(self):
        path, out = self.dir / "p.json", self.dir / "p2.json"
        run("ride_season.py", "generate", self.write("s.json", self.SPEC), "--out", path)
        hist = self.write("h.json", [{"date": "2027-03-02", "minutes": 60, "type": "cross", "sport": "VirtualRide", "load": 40},
                                     {"date": "2027-03-03", "minutes": 45, "km": 8, "load": 50}])
        run("ride_season.py", "actuals", path, "--history", hist, "--today", "2027-03-07", "--out", path)
        run("ride_season.py", "replan", path, "--from", "2027-04-05", "--current-min", 120, "--note", "flu", "--out", out)
        new = json.loads(out.read_text())
        self.assertEqual((new["weeks"][0]["actual_ride_min"], new["weeks"][0]["actual_run_min"], new["weeks"][0]["actual_load"]), (60, 45, 90))
        self.assertEqual([w["n"] for w in new["weeks"]], list(range(1, len(new["weeks"]) + 1)))
        self.assertIn("flu", run("ride_season.py", "export", out).stdout)


class CombinedWeek(TempDir):
    def history(self, rides=True):
        out = []
        for wk in range(5):
            d = date(2026, 12, 28) + timedelta(days=7 * wk)
            out += [{"date": str(d + timedelta(days=k)), "minutes": 50, "km": 9, "load": 50} for k in (1, 3, 5)]
            if rides:
                out.append({"date": str(d + timedelta(days=6)), "minutes": 90, "km": 35, "type": "cross", "sport": "Ride", "load": 80})
        return out

    RUNS = [{"date": "2027-02-02", "type": "easy", "minutes": 50, "km": 9}, {"date": "2027-02-04", "type": "threshold", "minutes": 50, "km": 9},
            {"date": "2027-02-06", "type": "easy", "minutes": 50, "km": 9}]

    def check(self, extra=(), rides=True, **data):
        spec = {"today": "2027-01-31", "days": ["tue", "thu", "sat"], "history": self.history(rides), "plan": self.RUNS + list(extra), **data}
        proc = run("check_week.py", self.write("w.json", spec))
        return proc.returncode, proc.stdout

    def test_a_runner_sees_no_change(self):
        code, out = self.check(rides=False)
        self.assertEqual(code, 0, out)
        self.assertNotIn("All sports", out)

    def test_nine_hours_of_new_riding_is_caught(self):
        code, out = self.check([{"date": "2027-02-03", "sport": "Ride", "type": "easy", "minutes": 120},
                                {"date": "2027-02-07", "sport": "Ride", "type": "long", "minutes": 420}])
        self.assertEqual(code, 1)
        self.assertRegex(out, r"FAIL  combined load \+\d+ %")
        self.assertRegex(out, r"FAIL  longest ride 420 min vs 90 min")
        self.assertIn("OK    volume +0 %", out)            # riding isn't running volume

    def test_a_normal_mixed_week_passes(self):
        code, out = self.check([{"date": "2027-02-07", "sport": "Ride", "type": "long", "minutes": 105}])
        self.assertEqual(code, 0, out)
        self.assertIn("run 150 min", out)

    def test_hard_ride_next_to_hard_run_fails(self):
        code, out = self.check([{"date": "2027-02-05", "sport": "VirtualRide", "type": "intervals", "minutes": 60}])
        self.assertEqual(code, 1)
        self.assertIn("hard days back to back", out)

    def test_first_rides_back_stay_short(self):
        _, out = self.check([{"date": "2027-02-07", "sport": "Ride", "type": "easy", "minutes": 120}], rides=False)
        self.assertIn("first riding in 6 weeks", out)

    def test_back_to_back_long_days_need_to_be_meant(self):
        pair = [{"date": "2027-02-06", "sport": "Ride", "type": "long", "minutes": 110}, {"date": "2027-02-07", "sport": "Ride", "type": "long", "minutes": 100}]
        self.assertIn("are back to back; intended?", self.check(pair)[1])
        self.assertIn("(planned)", self.check(pair, planned_back_to_back=True)[1])

    def test_ride_days_and_sport_names(self):
        ride = [{"date": "2027-02-07", "sport": "Ride", "type": "easy", "minutes": 60}]
        self.assertIn("FAIL  ride on sun", self.check(ride, ride_days=["wed"])[1])
        for name, sport in (("GravelRide", "ride"), ("RockClimbing", "climb"), ("WeightTraining", "strength"), ("Walk", "hike"), ("OpenWaterSwim", "swim")):
            self.assertEqual(check_week.sport_of({"sport": name, "type": "easy"}), sport)

    def test_history_keeps_sport_and_load(self):
        path = self.write("a.json", {"activities": [
            {"date": "2027-01-02", "type": "GravelRide", "moving_s": 7200, "distance_m": 40000, "load": 90},
            {"date": "2027-01-03", "type": "Run", "moving_s": 3000, "distance_m": 9000, "load": 55}]})
        rows = json.loads(run("icu_io.py", "history", path).stdout)
        self.assertEqual(rows[0], {"date": "2027-01-02", "minutes": 120, "km": 40.0, "type": "cross", "sport": "GravelRide", "load": 90})
        self.assertFalse(check_week.is_run(rows[0]))
        self.assertEqual(json.loads(run("icu_io.py", "weeks", path).stdout)[0]["minutes"], 50)
        self.assertEqual(json.loads(run("icu_io.py", "weeks", path, "--sport", "ride").stdout)[0]["minutes"], 120)
        self.assertEqual(json.loads(run("icu_io.py", "weeks", path, "--sport", "all").stdout)[0]["minutes"], 170)


class RideWorkouts(unittest.TestCase):
    STEPS = [{"name": "Warm-up", "minutes": 15, "pct": [50, 70], "class": "warmUp"},
             {"repeat": 3, "steps": [{"name": "10 min", "minutes": 10, "pct": [92, 98], "cadence": [80, 90]},
                                     {"name": "Easy", "minutes": 5, "pct": [45, 55], "class": "rest"}]}]

    def week(self, **extra):
        ses = {"date": "2027-04-06", "title": "Threshold 3 x 10", "sport": "indoor_ride", "steps": self.STEPS, **extra}
        return icu_workout.build_week({"sessions": [ses]})["workouts"][0]

    def test_power_ride(self):
        w = self.week()
        self.assertEqual((w["type"], w["moving_time_s"], w["distance_km"]), ("VirtualRide", 3600, None))
        self.assertIn("Main Set 3x\n- 10m 92-98% 80-90rpm\n- 5m 45-55%", w["workout_text"])

    def test_hr_ride_and_no_pace(self):
        self.assertIn("% LTHR", self.week(metric="hr")["workout_text"])
        with self.assertRaises(ValueError):
            self.week(metric="pace")

    def test_targets_none_for_runs_and_rides(self):
        self.assertNotIn("%", self.week(targets="none")["workout_text"])
        run_ = icu_workout.build({"targets": "none", "steps": [{"name": "Easy", "minutes": 45}]})
        self.assertEqual(run_["workout_text"], "- 45m")


class Docs(unittest.TestCase):
    def test_new_scripts_run_from_any_folder(self):
        for script in ("power.py", "analyze_ride.py", "ride_plan.py", "ride_season.py"):
            proc = subprocess.run([sys.executable, str(pathlib.Path(power.__file__).parent / script), "-h"], capture_output=True, text=True, cwd="/")
            self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()
