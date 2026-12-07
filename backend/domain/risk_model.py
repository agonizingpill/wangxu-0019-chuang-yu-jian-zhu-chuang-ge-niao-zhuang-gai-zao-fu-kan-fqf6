"""Estimate observed counts at a stated effort using a Poisson boosting model."""
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor

from domain.catalog import Glazing


def features(record, minutes):
    return [
        record["reflectance"], record["greenery_distance_m"], minutes,
        *[int(record["glazing"] == material.value) for material in Glazing],
    ]


def estimate(pane, minutes, records):
    training = np.array([features(row, row["exposure_minutes"]) for row in records])
    counts = [row["incidents"] for row in records]
    model = HistGradientBoostingRegressor(
        loss="poisson", max_iter=70, max_leaf_nodes=8, min_samples_leaf=6,
        monotonic_cst=[1, -1, 1, 0, 0, 0], random_state=31,
    ).fit(training, counts)
    return float(model.predict([features(pane, minutes)])[0])
