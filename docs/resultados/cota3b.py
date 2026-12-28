import json

import numpy as np

F = "data/tspulse-descriptores/mission1/"
SCALE = {
    "2000-07-01_2001-01-01": 0.1431026207850579,
    "2001-01-01_2003-01-01": 0.14017809365015485,
    "2003-01-01_2005-01-01": 0.1464484179199843,
    "2005-01-01_2007-01-01": 0.14597331554944082,
}
total = {0.25: 0, 0.5: 0}
for window, scale in SCALE.items():
    z = np.load(F + window + "/tspulse.npz")
    openings = [row[1] for row in json.loads(str(z["origin"]))["alerts"]]
    assert openings == sorted(openings)
    alerts, past = z["alerts"].astype(float), z["examples"].astype(float)
    past = past[np.isfinite(past).all(axis=1)]
    near = []
    for i, one in enumerate(alerts):
        known = np.vstack([past, alerts[:i]])  # every earlier case, whatever its label
        near.append(np.sqrt(((known - one) ** 2).mean(axis=1)).min() / scale)
    near = np.array(near)
    for limit in total:
        total[limit] += int((near <= limit).sum())
    print(
        window,
        len(alerts),
        "min",
        near.min(),
        "below",
        {k: int((near <= k).sum()) for k in total},
        np.sort(near)[:5],
    )
print("at most", total)
