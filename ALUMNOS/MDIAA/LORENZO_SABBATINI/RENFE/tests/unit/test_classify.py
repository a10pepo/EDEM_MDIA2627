from renfe_collector import classify_pair


def train(vehicle_id, prev, next_):
    return {"vehicle_id": vehicle_id, "prev_station": prev, "next_station": next_}


def test_missing_station_data():
    assert "mancanti" in classify_pair(train("A", None, "2"), train("B", "1", "2"))


def test_case1_both_stopped_same_station():
    assert classify_pair(train("A", "1", "1"), train("B", "1", "1")).startswith("fermi entrambi in stazione 1")


def test_case2_same_direction():
    assert classify_pair(train("A", "1", "2"), train("B", "1", "2")).startswith("STESSA DIREZIONE sul tratto 1→2")


def test_case3_opposite_directions_track_unknown():
    reason = classify_pair(train("A", "1", "2"), train("B", "2", "1"))
    assert reason.startswith("direzioni opposte tra 1 e 2")
    # Su binario unico sarebbero sullo STESSO binario: non si può dire "binari diversi".
    assert "non determinabile" in reason
    assert "binari diversi" not in reason


def test_case4_one_stopped_other_arriving():
    assert classify_pair(train("A", "1", "1"), train("B", "0", "1")) == \
        "treno A fermo in stazione 1, l'altro in arrivo/partenza"
    assert classify_pair(train("A", "1", "2"), train("B", "2", "2")) == \
        "treno B fermo in stazione 2, l'altro in arrivo/partenza"


def test_case5_common_station():
    assert classify_pair(train("A", "1", "2"), train("B", "2", "3")).startswith("vicino alla stazione 2")


def test_case6_different_sections():
    assert classify_pair(train("A", "1", "2"), train("B", "3", "4")) == "tratti diversi che passano vicini"
