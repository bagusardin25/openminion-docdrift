# Demo video

- **YouTube video (3:09, 1080p):** <https://youtu.be/3O0QBRLwqxY>
- [`screen-recording.mp4`](screen-recording.mp4) — the real, uncut 2:25 terminal session that the terminal scenes are cut from.
- [`logs/sync-report.md`](logs/sync-report.md) — DocTwin's own report from that recorded run.
- [`thumbnail.png`](thumbnail.png) — YouTube thumbnail.
- [`preview.png`](preview.png) — side-by-side screenshot of `translations/id/.doctwin/preview.html`, shown in the main README and in the video.
- [`assets/pr810.png`](assets/pr810.png) and [`assets/pr869.png`](assets/pr869.png) — screenshots of the two merged OpenMinion pull requests.

## Chapters

| Starts | Scene |
| --- | --- |
| 0:00 | The problem, and DocTwin |
| 0:17 | How a sync works |
| 0:41 | Live run (screen recording) |
| 1:09 | Three guardrails |
| 1:38 | Results on real docs |
| 1:57 | OpenMinion SDK features used |
| 2:09 | Two fixes merged into OpenMinion |
| 2:32 | Cortensor Portal and Gemma4 |
| 2:57 | Close |

## What is real in it

- **The terminal scenes are a real screen recording** of one live session on
  `gpt-4.1-mini`. Waiting is fast-forwarded (the speed is shown on screen) and
  the steps are cut together. Nothing else is edited: every command and output
  is exactly as it ran.
- **The numbers next to the recording** come from DocTwin's own report for that
  run, [`logs/sync-report.md`](logs/sync-report.md).
- **The row the gates refused** (the model changed `33.76` to `33,76`) is taken
  from the first full sync's report:
  [`translations/id/.doctwin/reports/20261119-144226/report.json`](../translations/id/.doctwin/reports/20261119-144226/report.json).
- **The results scene** counts the sections in
  [`translations/id/.doctwin/reports/20261119-145805/report.json`](../translations/id/.doctwin/reports/20261119-145805/report.json),
  and shows [`preview.png`](preview.png).
- **The pull request images** are screenshots of
  <https://github.com/openminion/openminion/pull/810> and
  <https://github.com/openminion/openminion/pull/869>. The verification output
  under `#810` is from [`upstream/verify_803_release.py`](../upstream/verify_803_release.py).
- **The Cortensor Portal scene** takes every figure from
  [`WHAT_WE_LEARNED.md`](../WHAT_WE_LEARNED.md) (Part D) and
  [`evidence/portal/doctwin-sync-oss-20b/report.md`](../evidence/portal/doctwin-sync-oss-20b/report.md).
- **The voice-over and background music** are generated locally (OpenAI
  text-to-speech for the voice-over and synthesized chords for the background
  music; no third-party audio samples).

One picture is not from a run: the broken command at `0:04` showing what a
careless re-translation would break. It is labelled "illustration" on screen.

One thing the recording does not show on screen: the first translation attempt
of that sync came back as OpenMinion's canned "could not safely update the task
conditions" reply. DocTwin recognised it and tried again, and the second attempt
passed the gates and the reviewer ([`logs/sync-report.md`](logs/sync-report.md)
shows 2 of 3 model turns succeeded).
