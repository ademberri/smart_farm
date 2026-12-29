import random

import pytest

from common.storage import farm_config
from simulator.model import Sensor


@pytest.mark.parametrize(
    "scenario,metric,target",
    [
        ("drought", "moisture", 14),
        ("watering", "moisture", 55),
        ("heat", "temperature", 43),
        ("acidic", "ph", 4),
    ],
)
def test_scenarios_move_readings_toward_their_target(scenario, metric, target):
    sensor = Sensor.from_zone(farm_config()["zones"][0])
    rng = random.Random(42)
    for _ in range(60):
        row = sensor.sample(scenario, "2026-01-01T00:00:00+00:00", 1, rng)
    assert row[metric] == pytest.approx(target, abs=1)
    assert row["zone_id"] == "zone-a"
    assert row["scenario"] == scenario


def test_normal_scenario_recovers_after_drought():
    sensor = Sensor.from_zone(farm_config()["zones"][0])
    rng = random.Random(5)
    for _ in range(40):
        sensor.sample("drought", "2026-01-01T00:00:00+00:00", 1, rng)
    assert sensor.moisture < 20
    for _ in range(50):
        row = sensor.sample("normal", "2026-01-01T00:01:00+00:00", 1, rng)
    assert 30 < row["moisture"] < 65


def test_faster_sampling_preserves_the_time_scale():
    class NoNoise:
        @staticmethod
        def uniform(a, b):
            return 0

    slow = Sensor.from_zone(farm_config()["zones"][0])
    fast = Sensor.from_zone(farm_config()["zones"][0])
    for _ in range(10):
        slow.sample("drought", "2026-01-01T00:00:00+00:00", 1, NoNoise())
    for _ in range(100):
        fast.sample("drought", "2026-01-01T00:00:00+00:00", 0.1, NoNoise())
    assert slow.moisture == pytest.approx(fast.moisture, abs=0.001)
