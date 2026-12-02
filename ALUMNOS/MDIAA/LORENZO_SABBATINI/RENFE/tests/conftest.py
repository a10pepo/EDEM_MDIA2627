# Fixture condivise da tutti i test.
# Una "fixture" è un dato pronto che pytest passa ai test che lo chiedono per nome.
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

RENFE_DIR = Path(__file__).resolve().parent.parent
SAMPLE_FILE = RENFE_DIR / "data" / "flotaLD_sample.json"
EDGE_CASES_FILE = RENFE_DIR / "tests" / "fixtures" / "flotaLD_edge_cases.json"

# Un istante fisso: i test non devono dipendere dall'ora del PC.
RECEIVED_AT = datetime(2026, 12, 2, 12, 0, 0, tzinfo=timezone.utc)


def load_json(path):
    with open(path, encoding="utf-8") as file:
        return json.load(file)


@pytest.fixture
def sample_data():
    """Snapshot REALE del feed flotaLD (97 treni)."""
    return load_json(SAMPLE_FILE)


@pytest.fixture
def edge_cases_data():
    """Casi SINTETICI: coordinate mancanti, duplicati, unità multiple..."""
    return load_json(EDGE_CASES_FILE)


@pytest.fixture
def received_at():
    return RECEIVED_AT


@pytest.fixture
def make_position():
    """Crea un treno già "pulito" (come quelli prodotti da parse_trains)."""
    def _make(vehicle_id, lat, lon, prev="A", next_="B", timestamp=1796210000):
        return {
            "vehicle_id": vehicle_id,
            "units": [vehicle_id],
            "latitude": lat,
            "longitude": lon,
            "route": "X-Y",
            "trip_id": "T" + vehicle_id,
            "position_time": datetime.fromtimestamp(timestamp, tz=timezone.utc),
            "received_at": RECEIVED_AT,
            "prev_station": prev,
            "next_station": next_,
            "timestamp": timestamp,
        }
    return _make
