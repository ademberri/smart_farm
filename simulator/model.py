"""Gradual, bounded synthetic sensor changes; no random health labels."""

import random
from dataclasses import dataclass


@dataclass
class Sensor:
    zone_id: str
    moisture: float
    temperature: float
    ph: float
    baseline_moisture: float
    baseline_temperature: float
    baseline_ph: float

    @classmethod
    def from_zone(cls, zone: dict) -> "Sensor":
        return cls(
            zone["id"],
            zone["moisture"],
            zone["temperature"],
            zone["ph"],
            zone["moisture"],
            zone["temperature"],
            zone["ph"],
        )

    def sample(self, scenario: str, timestamp: str, elapsed: float, rng: random.Random) -> dict:
        targets = {
            "normal": (self.baseline_moisture, self.baseline_temperature, self.baseline_ph),
            "drought": (14, self.baseline_temperature + 5, self.baseline_ph),
            "watering": (55, self.baseline_temperature - 1, self.baseline_ph),
            "heat": (self.baseline_moisture, 43, self.baseline_ph),
            "acidic": (self.baseline_moisture, self.baseline_temperature, 4.0),
        }
        moisture, temperature, ph = targets.get(scenario, targets["normal"])
        # Exponential easing makes scenarios independent of the sampling interval.
        factor = 1 - 0.87**elapsed
        self.moisture = min(
            100, max(0, self.moisture + (moisture - self.moisture) * factor + rng.uniform(-0.2, 0.2))
        )
        self.temperature = min(
            60,
            max(-5, self.temperature + (temperature - self.temperature) * factor + rng.uniform(-0.06, 0.06)),
        )
        self.ph = min(14, max(0, self.ph + (ph - self.ph) * factor + rng.uniform(-0.012, 0.012)))
        return {
            "zone_id": self.zone_id,
            "timestamp": timestamp,
            "moisture": round(self.moisture, 2),
            "temperature": round(self.temperature, 2),
            "ph": round(self.ph, 3),
            "scenario": scenario,
        }
