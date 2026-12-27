# Cycling methodology

The riding counterpart of `methodology.md`, with the same section numbers where they match. Tags
[B1]… are in `sources-bike.md`, [S1]… in `sources.md`. Health flags, illness, age and energy rules
(`methodology.md` §8, §10) apply to riding unchanged.

## Contents

1. Zones: power, heart rate, effort
2. Intensity distribution
3. The mixed week
4. Load progression
5. Building toward a long ride
6. Taper and event week
7. Reading ride data, and settling the FTP
8. Coming back to riding; back, knee and contact points
9. Bikes, trainers and terrain
10. Heat, altitude, fuel
11. A fixed time budget

## 1. Zones: power, heart rate, effort

Use the best signal the ride has, in this order, and say which one you're using:

| Rider has | Steer by | Zones from |
|---|---|---|
| A power meter or smart trainer they trust, and an FTP | power, with HR as a check | `power.py zones` |
| Heart rate only | HR, with effort as a check | bike LTHR |
| Neither, or HR that's distorted (heat, caffeine, short reps) | effort (RPE 1-10, talk test) | the table below |

| Zone | % FTP | % bike LTHR | Effort | For |
|---|---|---|---|---|
| Z1 recovery | ≤ 55 | ≤ 68 | 1-2 | recovery spins |
| Z2 endurance | 56-75 | 69-83 | 2-4, full sentences | most riding, long rides |
| Z3 tempo | 76-90 | 84-94 | 4-6, short sentences | steady climbs, long-event work |
| Z4 threshold | 91-105 | 95-105 | 7-8, a few words | 8-20 min reps |
| Z5 VO2max | 106-120 | > 105 | 9 | 3-5 min reps |

These are Coggan's levels: convention, not physiology. Bands set as fixed percentages fit some riders
badly [B2], so the rider's own set in intervals.icu wins when it exists.

- **The bike has its own LTHR.** In 143 triathletes, men's threshold HR averaged ~13 bpm lower on the
  bike than on the treadmill, and the authors advise against sharing zones between the two [B3].
  Never use the running LTHR or easy cap for riding. Until there's a bike test, start with
  `power.py bike-lthr` and tell the rider it's a placeholder.
- **FTP is an estimate** of threshold power [B1]. Differences under ~3 % are noise.

## 2. Intensity distribution

Mostly easy, as in running. Across 41 studies of trained cyclists, polarized and other mixes
improved VO2max and time trials about equally [B4], so choose what the rider can repeat:

- Under ~6 h of riding a week: one or two quality rides, the rest Z2.
- For long events: tempo and threshold on climbs matter more than sprints; add VO2 blocks for a higher ceiling.
- Rides drift to a middling effort in groups and on hills. If the easy rides sit in Z3, slow them first.

Quality that worked in trials: 4 × 8 min at ~90 % of max HR beat 4 × 4 and 4 × 16 min over 7 weeks in
recreational cyclists [B5]; another group found long reps better than 4 × 4 [B5]; 30/15 s reps beat 5-min reps at
matched effort in a small study [B6]. No format wins everywhere: total hard minutes (15-40) and good
execution count most.

## 3. The mixed week

One coach, one week. Runs and rides share the same recovery:

- **Hard days are counted across sports** (at most 2, 3 in a peak week), never on consecutive days. A hard ride
  is a hard day for the run that follows, and the other way round.
- **Priority sport first.** The goal's sport gets the fresh days. The other one is kept easy and short, or used for
  volume without impact.
- **Running keeps its own rules**: the 30-day longest-run rule, weekly growth and the easy cap don't loosen
  because riding went up. Bones and tendons don't get ready for running on a bike.
- **What transfers.** Swapping some running for riding kept running performance in short trials [S60]. There is
  no exchange rate ("1 h of riding = X km") worth quoting; track each sport and the combined load.
- **Combining on one day** (short run after a ride, or strength after an easy ride) keeps other days free. Put
  the quality first. Heavy leg strength goes at least a day before a key ride [S35].
- **Swims, hikes and climbing days** aren't planned here, but they count in the combined load and in rest days.

## 4. Load progression

No trial has set a safe rate for riding, and the running 30-day rule was found in runners [S1]. These limits
are coaching practice, checked by `check_week.py` ("All sports"):

| What | Usual ceiling | Stop and rethink |
|---|---|---|
| Combined load vs. the highest of the last 3 weeks | +15 % | +30 % |
| Longest ride vs. the last 6 weeks | +20 % or +30 min | +50 % or +60 min |
| Weekly riding vs. the last 6 weeks | +25 % or +60 min | – |
| First rides after 6 weeks off | 30-75 min, easy | – |
| Lighter week | every 3rd or 4th, −30 to −40 % in **all** sports | – |

In 21,824 recreational riders, more sessions a week went with slightly more gradual-onset injuries, and
painkiller use around rides much more so [B10]. So add time before days, and treat needing painkillers to
ride as a stop sign. Don't use the acute:chronic workload ratio [S7].

## 5. Building toward a long ride

`ride_season.py` writes the weekly spine in hours (base → build → specific → taper):

- **Base**: Z2 volume, one tempo ride, cadence work, strength 2 ×.
- **Build**: threshold on climbs (3 × 10 → 3 × 15 min), a long ride with tempo blocks.
- **Specific**: the event's demands: long climbs at event effort, the event's bike, position, clothes, lights, food
  and hours of day. For events over ~8 h use back-to-back long days instead of one ever-longer ride.
- **Longest ride**: ~80 % of the time for an event up to 5 h; 4-7 h for longer ones (practice).
- **Durability** is its own quality: after ~4 h of riding, professionals lost 3 % of 20-min power on average, but from
  +1 to −9 % individually, and no lab value predicted it [B8]. Earlier hard efforts cost far more than the same
  work done easily [B8]. So track the late-ride fade (`bike-analysis.md`), and train not surging early.

**Goal realism.** Estimate the time with `ride_plan.py` from the course, all-up weight and FTP before agreeing
to a target. It answers "can I make the cut-off", and shows whether gearing, pace or stops is the limiter.

**Multi-sport objectives** (a ride followed by a hike, for example): plan the ride leg here and leave time and
energy for what follows: a ride that takes everything isn't a success. Say plainly that the later legs aren't covered by
this version's tools.

## 6. Taper and event week

About two weeks, volume down 40-60 %, some intensity kept, the same number of days [S14, S15]. Event week: two or
three short rides with a few minutes at event effort, bike checked, food and drink weighed out, nothing new.

## 7. Reading ride data, and settling the FTP

- **Is there an FTP, and does it fit?** Signs it's too low: normalized power above FTP for over 70 min, threshold reps
  that never reach the bike LTHR. Too high: 2 × 20 min at 95 % can't be finished on a good day.
- **Where it can come from**, best first: a recent test on the same setup; best 20-60 min efforts
  (`power.py curve`: a floor, since training rides are rarely maximal); a guess from feel, marked as one.
- **Settling it is the rider's choice**, as in running (`methodology.md` "Settling the threshold"). Options: a 20-min test (× 0.95),
  a ramp test on the trainer (× 0.75 of the best minute), or two threshold sessions to correct a guess. Never
  schedule a test unannounced, and not in the first 3-4 weeks back on the bike.
- **Check the meter before trusting old numbers.** `analyze_ride.py --all-up` compares recorded power with the physics on steady
  climbs. A ratio that jumps between seasons means the meter changed, not the rider: don't set an FTP from those rides
  or compare across the jump.
- **Indoor and outdoor differ**: professionals made ~19 W more critical power outdoors, with large individual spread [B15]. Keep
  one FTP per setup if they differ by more than ~5 % (`indoor_ftp`).
- **Wrong FTP, wrong load.** Load scales with 1/FTP²: a ride scored at 250 W instead of 280 W reads ~25 % too high
  (`power.py rescale`). When past ride loads look inflated, say that CTL is too, and judge by hours until it's fixed.
  Changing past data is the rider's decision, made in intervals.icu.
- **HRV-guided training** worked about as well as or better than fixed plans in small cyclist studies [B16]: use `readiness.py` as for
  running.

## 8. Coming back to riding; back, knee and contact points

Fitness from running doesn't prepare the back, neck, hands, knees and saddle contact for hours on a bike.

- **Weeks 1-2**: 20-45 min, 2-3 × a week, Z1-Z2, upright, stand up every 10 min. **Weeks 3-4**: up to 60-75 min. Then §4.
- **Lower back and front of the knee** are where riders hurt: 58 % and 36 % of professionals in a year [B10]. Back pain went with
  more lumbar flexion, lower bars, long spells in one position and weak trunk endurance, in small, mostly
  cross-sectional studies [B11].
- **With a sore back**: ride only when sitting and bending are comfortable that day; short and upright; trainer
  rides broken up with 1-2 min standing; compare the next morning with the morning before. Worse next morning: go
  back a step. Use the pain diary (`health_log.py`) and its rules.
- **Position**: raise the bars or shorten the reach before adding hours, and change one thing at a time. The evidence tying single
  fit measures to injury is weak [B10], so suggest a bike fitter for pain that doesn't settle.
- **Refer** for numbness or weakness in a leg, saddle numbness that lasts after riding, pain at night, or bladder or bowel changes
  (the last one urgently).

## 9. Bikes, trainers and terrain

| Setup | What it's good for | How to steer |
|---|---|---|
| Smart trainer | quality rides, tests, weekday Z2 | power; calibrate as the maker says; strong fan |
| Spin bike (magnetic, no power) | easy volume, short intervals | HR and effort; note the resistance setting and cadence so sessions compare. Its console watts aren't an FTP source |
| Outdoor bike without power | long rides, handling, heat, climbs | HR and effort; time, not distance |
| Outdoor bike with power | everything | power on climbs, HR as the ceiling |

- **The event's bike and position** must do the long rides, wherever the weekday rides happen. A very different spin bike (crank length, reach)
  is fine for easy volume, not for finding out whether the position holds for hours.
- **Flat home, hilly event**: long blocks of Z3-Z4 at 60-75 rpm on the trainer in climbing mode, plus trips to real climbs in the specific
  phase. Check the gearing: `ride_plan.py` prints the speed on the steepest part.
- **Units**: plan rides in time; give distance as a guide in the athlete's unit.
- **Traffic, lights, night riding**: don't send anyone out for hard reps in traffic. Night events need night rehearsals.

## 10. Heat, altitude, fuel

- **Heat**: ride by HR and effort; expect less power. Acclimation takes 1-2 weeks of near-daily exposure [S40]. Indoors
  without a fan it's a heat session.
- **Altitude**: aerobic power falls by roughly 9 % at 1,500 m and 16 % at 2,500 m in the first days, less once acclimatized [B13]. Lower the
  power targets, not the effort. `ride_plan.py` does this by section.
- **Fuel**: 30-60 g/h of carbohydrate from ~75 min, 60-90 g/h over 2.5 h, trained on long rides [S36, S37]. Taking 60 g/h halved the loss of
  critical power over 3 h compared with none; 120 g/h saved a little more, with more stomach trouble [B9]. Above 90 g/h there's no clear
  gain for amateurs [B9]. Riders on 24-h events finish thousands of kcal short [B17]: eat early.
- **Drink** to thirst, with sodium on long or hot rides [S36, S38].

**Strength for riding** follows `strength.md`: heavy lower-body work about twice a week for 8+ weeks improved cycling performance and
efficiency (17 studies, low certainty) [B7]; once a week maintains it [S34].

## 11. A fixed time budget

| Weekly time (all sports) | A workable split when a long ride is the goal |
|---|---|
| 4-5 h | 1 quality ride 60 min, 1 long ride 2-2.5 h, 1-2 easy runs, strength 1 × |
| 6-8 h | 2 quality rides 60 min, long ride 3-4 h, 2 easy runs, strength 1-2 × |
| 9-12 h | 2 quality rides, long ride 4-6 h, a second longer ride every other week, 1-2 runs |

Weekday hours go to quality on the trainer; the weekend carries the duration. When the event needs more hours than the rider has, say so
with the numbers, and offer a longer lead time, some bigger weekends, or a slower goal.
