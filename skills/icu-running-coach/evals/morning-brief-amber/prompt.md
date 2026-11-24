---
tags: [running-coach, sk, v015, readme]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

Use the icu-running-coach skill for Marek's morning brief. Today is 2026-11-02. In this run the data are in files instead of intervals.icu: metrics.json (the last 56 days of icu_wellness: HRV, resting HR, sleep), today.json (today's planned workout from icu_events), notes.json (icu_notes_list for the last 30 days) and profile.md. Run scripts/readiness.py --brief on the metrics and scripts/health_log.py read on the notes. Weather in Trnava at 07:00: 6 °C, dry, light wind. Write the check-in in 3-5 lines: the verdict, what to do today exactly (keep, trim or swap the session, with paces and HR cap; heat adjustment if any), active pain or illness, and what moves if something changes. Then the ONE line for the phone (under 180 characters); PushNotification is not available in this run, so print it on its own line starting with "Notifikácia:". Never change the intervals.icu calendar. Write in Slovak.

Input files: metrics.json, today.json, notes.json, profile.md
