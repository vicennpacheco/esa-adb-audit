# Operator tool

A local web page for the person who receives a detector's alerts. They mark each alert as **normal** or as a **fault**. Later alerts that look like one marked normal are held back, next to the case that explains why.

![An alert that was held back by mistake, compared with the case behind it](../../../docs/tool/held-back.png)

## Try it

You need [uv](https://docs.astral.sh/uv/). From the root of the repository:

```
uv run --extra tool python -m esa_audit.tool --demo
```

It opens `http://127.0.0.1:8000`. The demo uses **synthetic** telemetry, so there is nothing to download. Press `→` to receive the next alert, then `N` (normal) or `F` (fault). Its seven alerts take under a minute:

1. A routine manoeuvre raises an alert. Mark it normal.
2. The same manoeuvre is held back.
3. A power fault that starts like a manoeuvre is shown. Mark it as a fault.
4. Another manoeuvre is held back.
5. **A stuck valve is held back by mistake.** The comparison shows the difference in tank pressure. Mark it as a fault.
6. The same fault comes back, and this time it is shown.
7. The next manoeuvre is still held back.

![After the correction, the same fault is shown](../../../docs/tool/shown-after-correction.png)

## Real telemetry

With Mission1 of the ESA Anomaly Dataset already converted to Parquet:

```
uv run --extra tool python -m esa_audit.tool --data path/to/mission1
```

The folder needs `labels.csv`, `anomaly_types.csv`, `channels.csv` and `channels/channel_41.parquet` to `channel_46.parquet`. The default excerpt runs from 2004-11-01 to the end of 2006; change it with `--start` and `--end`. **Anything from 2007-01-01 on is refused**, because it is the test period of the evaluation. ESA's labels are used only to leave past events out when fitting the detector. The page never shows them.

## How it decides

- It uses the same `NearestMemory` and descriptor as the evaluation. An alert is held back if a normal case is within the limit and every known fault is further away.
- Each decision uses only the telemetry and answers available at that moment, and is never rewritten. If a later answer would change an old silence, the alert is flagged for another look.
- Answers go to a SQLite file (`data/tool.sqlite`, or `--db FILE`). Corrections are added, so the earlier answer stays. Restarting rebuilds the memory from that file.
- It listens only on this computer and loads nothing from the internet.

## Check the history

Run `uv run --extra tool python -m esa_audit.tool --verify --db data/tool.sqlite` to check every run without loading telemetry. Save the output separately when you stop. Compare it before resuming to spot missing or changed entries at the end.

Each run links decisions and answers in order with SHA-256. The tool refuses to open a broken chain. This catches accidental edits, but someone who can rewrite the file can recompute the hashes or remove the last entries. For an older database without hashes, keep the original and start with a new `--db` path. Its past cannot be verified.

POST requests require JSON and the page's exact `Origin`, including the port. Without it the tool cannot check where a browser request came from. With curl, supply e.g. `-H 'Origin: http://127.0.0.1:8000'` when using that address. Local programs can set this header freely.

## Limits

- The settings, such as the limit of 0.70, are illustrative and were picked on training data. They are not the configuration being evaluated, and this tool says nothing about how many faults the memory misses.
- A silence can be wrong, as step 5 shows. Check **Held back** regularly.
- It is a research demo for one person on one computer, not software for operating satellites.

## Credits

Real telemetry: *ESA Anomaly Dataset* ([doi:10.5281/zenodo.15237121](https://doi.org/10.5281/zenodo.15237121)), [CC BY 3.0 IGO](https://creativecommons.org/licenses/by/3.0/igo/), resampled here to 30 seconds. This project is not affiliated with or endorsed by ESA.
