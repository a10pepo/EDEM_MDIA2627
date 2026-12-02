import renfe_collector
from renfe_collector import distance_meters, find_alerts, load_settings, parse_trains


# --- Soglia: STRETTAMENTE minore ---------------------------------------------------

def test_exactly_at_threshold_no_alert(make_position, received_at):
    a = make_position("A", 40.0, -3.6)
    b = make_position("B", 40.0018, -3.6)
    d = distance_meters(40.0, -3.6, 40.0018, -3.6)
    assert find_alerts([a, b], received_at, threshold_m=d) == []


def test_just_below_threshold_alert(make_position, received_at):
    a = make_position("A", 40.0, -3.6)
    b = make_position("B", 40.0018, -3.6)
    d = distance_meters(40.0, -3.6, 40.0018, -3.6)
    assert len(find_alerts([a, b], received_at, threshold_m=d + 1)) == 1
    assert find_alerts([a, b], received_at, threshold_m=d - 1) == []


# --- Confronti: una volta per coppia, mai con se stesso ----------------------------

def test_each_pair_compared_once(make_position, received_at, monkeypatch):
    calls = []
    real_distance = renfe_collector.distance_meters

    def counting_distance(lat1, lon1, lat2, lon2):
        calls.append(((lat1, lon1), (lat2, lon2)))
        return real_distance(lat1, lon1, lat2, lon2)

    monkeypatch.setattr(renfe_collector, "distance_meters", counting_distance)
    n = 7
    positions = [make_position(str(i), 40.0 + i, -3.0) for i in range(n)]
    find_alerts(positions, received_at, threshold_m=500)

    assert len(calls) == n * (n - 1) // 2
    assert all(p1 != p2 for p1, p2 in calls)                         # mai un treno con se stesso
    assert len({frozenset(pair) for pair in calls}) == len(calls)    # nessuna coppia ripetuta


def test_single_train_no_alerts(make_position, received_at):
    assert find_alerts([make_position("A", 40.0, -3.6)], received_at, 500) == []


# --- Contenuto dell'avviso -----------------------------------------------------

def test_alert_contains_required_fields(make_position, received_at):
    a = make_position("A", 40.0, -3.6, timestamp=1000)
    b = make_position("B", 40.0018, -3.6, timestamp=1012)
    [alert] = find_alerts([a, b], received_at, threshold_m=500)
    assert alert["vehicle_a"] == "A" and alert["vehicle_b"] == "B"
    assert (alert["lat_a"], alert["lon_a"], alert["lat_b"], alert["lon_b"]) == (40.0, -3.6, 40.0018, -3.6)
    assert alert["position_time_a"] == a["position_time"]
    assert alert["position_time_b"] == b["position_time"]
    assert alert["detected_at"] == received_at
    assert alert["threshold_m"] == 500
    assert 199 < alert["distance_m"] < 201
    assert alert["seconds_apart"] == 12
    assert alert["reason"]


# --- Dati veri e soglia da variabile d'ambiente ------------------------------------

def test_threshold_from_environment(sample_data, received_at):
    positions, _ = parse_trains(sample_data, received_at, 300)
    big = load_settings({"DB_PASSWORD": "x", "ALERT_DISTANCE_METERS": "100000"})
    tiny = load_settings({"DB_PASSWORD": "x", "ALERT_DISTANCE_METERS": "1"})
    assert len(find_alerts(positions, received_at, big.alert_distance_m)) > 0
    # Con 1 m restano solo i treni fermi nella STESSA stazione (stesse coordinate):
    for alert in find_alerts(positions, received_at, tiny.alert_distance_m):
        assert alert["distance_m"] < 1


def test_edge_cases_alerts(edge_cases_data, received_at):
    positions, _ = parse_trains(edge_cases_data, received_at, 300)
    alerts = find_alerts(positions, received_at, 500)
    # Solo la coppia A-B a 200 m. Il convoglio "T-UNIT-1,T-UNIT-2" NON genera
    # un avviso a 0 m con "T-UNIT-1" (sarebbe lo stesso treno con se stesso).
    assert len(alerts) == 1
    assert {alerts[0]["vehicle_a"], alerts[0]["vehicle_b"]} == {"T-MOVING-A", "T-MOVING-B"}
    assert alerts[0]["reason"].startswith("STESSA DIREZIONE")
