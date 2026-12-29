# Operator tool

A local web page for the person who receives a detector's alerts. They mark each alert as **normal** or as a **fault**. Later alerts that look like one marked normal are held back, next to the past case that explains why.

![An alert that was held back by mistake, compared with the case behind it](../../../docs/tool/held-back.png)

## Try it

You need [uv](https://docs.astral.sh/uv/). From the root of the repository:

```
uv run --extra tool python -m esa_audit.tool --demo
```

It opens `http://127.0.0.1:8000`. The demo uses **synthetic** telemetry, so there is nothing to download.

The opening screen explains what the tool does and offers a **1-minute guided demo** (which you can skip or repeat at any time) as well as a visible **ES / EN** language selector saved in your browser. Press `→` for the next alert, then `N` (normal) or `F` (fault). Distances, the similarity limit, per-channel values and answer history live inside **See details** so each alert keeps the signal comparison and the two answer buttons first.

Its seven alerts take under a minute:

1. A routine manoeuvre raises an alert. Mark it normal.
2. The same manoeuvre is held back.
3. A power fault that starts like a manoeuvre is shown. Mark it as a fault.
4. Another manoeuvre is held back.
5. **A stuck valve is held back by mistake.** The comparison shows the difference in tank pressure. Mark it as a fault.
6. The same fault comes back, and this time it is shown.
7. The next manoeuvre is still held back.

![After the correction, the same fault is shown](../../../docs/tool/shown-after-correction.png)

## Recommend-only mode (experimental)

> **This mode has not been shown to help.** We measured a stricter version of the idea, up to three similar past cases within a limit, on Mission1 training data. It showed a useful case in 3/24 known rare events and needed 12/24 ([report](../../../docs/resultados/precedentes.md), in Spanish). This screen shows the single closest case, however far it is, and has not been measured. Use it to look at alerts and record answers, not as advice.

To keep every alert visible without ever silencing one, start the tool with `--recommend`:

```
uv run --extra tool python -m esa_audit.tool --demo --recommend
```

In this mode the memory still computes the exact same `NearestMemory` decision and records in the SQLite audit chain whether it **would have held the alert back**. Every alert is shown next to its closest past case (normal or fault) together with the answer the operator gave that case at the time. Runs in default mode and recommend-only mode are stored separately in the database so they never mix.

![Recommend-only mode showing Alert 5 next to Alert 1 with the would-hold-back record](../../../docs/tool/recommend-mode.png)

## Real telemetry

With Mission1 of the ESA Anomaly Dataset already converted to Parquet:

```
uv run --extra tool python -m esa_audit.tool --data path/to/mission1
```

Add `--recommend` if you want recommend-only mode on Mission1 training telemetry. The folder needs `labels.csv`, `anomaly_types.csv`, `channels.csv` and `channels/channel_41.parquet` to `channel_46.parquet`. The default excerpt runs from 2004-11-01 to the end of 2006; change it with `--start` and `--end`. **Anything from 2007-01-01 on is refused**, because it is the test period of the evaluation. ESA's labels are used only to leave past events out when fitting the detector. The page never shows them.

## How it decides

- It uses the same `NearestMemory` and descriptor as the evaluation. An alert is held back (or flagged as *would hold back* under `--recommend`) if a normal case is within the limit and every known fault is further away.
- Each decision uses only the telemetry and answers available at that moment, and is never rewritten. In default mode, if a later answer would change an old silence, the alert is flagged for another look.
- Answers go to a SQLite file (`data/tool.sqlite`, or `--db FILE`), with a small `.tips.json` file next to it. Corrections are added, so the earlier answer stays. Restarting rebuilds the memory from that file.
- It listens only on this computer and loads nothing from the internet: plain HTML, CSS and JavaScript, with the UI strings in `static/texts.json`. Only the notice shown without JavaScript is in `static/index.html`.

## Check the history

Run `uv run --extra tool python -m esa_audit.tool --verify --db data/tool.sqlite` to check every run without loading telemetry.
Each run links decisions (including whether the memory would have held back the alert) and answers in order with SHA-256. Databases created before `--recommend` continue to verify and open cleanly. The tool refuses to open a broken chain, and checks it again before showing or adding anything. For an older database without hashes, keep the original and start with a new `--db` path. Its past cannot be verified.

The file `tool.sqlite.tips.json` remembers how many entries each run has and the hash of the last one, so losing the end of the history is also detected. Keep both files together when you move or copy them. To start from nothing, use a new `--db` path. If the file is missing, for example with a database from an older version, the tool opens it with a warning: it cannot tell whether the last entries were removed. It then creates the file and checks from there on. If the file disappears while the tool is running, the tool stops until you open it again. If the disk refuses to write it, the answer is still saved, the console shows a warning, and the next entry brings the file up to date.

This catches accidents. **It does not protect against someone who controls the computer**, who can rewrite both files and recompute the hashes. For that, save the output of `--verify` somewhere else when you stop, and compare it before resuming.

The time shown comes from the recorded decisions, so editing the saved clock reveals nothing.

POST requests require JSON and the page's exact `Origin`, including the port. Without it the tool cannot check where a browser request came from. With curl, supply e.g. `-H 'Origin: http://127.0.0.1:8000'` when using that address. Local programs can set this header freely. Bodies over 1,024 bytes and unknown fields are refused; `advance` and `restart` take an empty object, `{}`.

## Limits

- The settings, such as the limit of 0.70, are illustrative and were picked on training data. They are not the configuration being evaluated, and this tool says nothing about how many faults the memory misses.
- A silence can be wrong, as step 5 shows. Check **Held back** regularly, or run with `--recommend` to silence nothing.
- It is a research demo for one person on one computer, not software for operating satellites.

## Credits

Real telemetry: *ESA Anomaly Dataset* ([doi:10.5281/zenodo.15237121](https://doi.org/10.5281/zenodo.15237121)), [CC BY 3.0 IGO](https://creativecommons.org/licenses/by/3.0/igo/), resampled here to 30 seconds. This project is not affiliated with or endorsed by ESA.
