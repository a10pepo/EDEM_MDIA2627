from renfe_collector import parse_trains, split_units


def ids(positions):
    return {p["vehicle_id"] for p in positions}


# --- Casi limite sintetici ------------------------------------------------------

def test_edge_cases_keep_only_valid_trains(edge_cases_data, received_at):
    positions, _ = parse_trains(edge_cases_data, received_at, max_position_age_s=300)
    assert ids(positions) == {"T-MOVING-A", "T-MOVING-B", "T-STOPPED", "T-UNIT-1,T-UNIT-2"}


def test_edge_cases_discard_reasons(edge_cases_data, received_at):
    _, discarded = parse_trains(edge_cases_data, received_at, max_position_age_s=300)
    assert discarded == {
        "coordinate mancanti": 2,               # T-NO-LAT, T-NO-LON
        "coordinate fuori range": 1,            # T-OUT-OF-RANGE
        "matricola mancante": 1,                # TEST8
        "orario mancante o non valido": 1,      # T-NO-TIME
        "stesso convoglio (duplicato)": 2,      # secondo T-MOVING-A, T-UNIT-1
    }


def test_record_fields(edge_cases_data, received_at):
    positions, _ = parse_trains(edge_cases_data, received_at, max_position_age_s=300)
    train = next(p for p in positions if p["vehicle_id"] == "T-MOVING-A")
    assert train["latitude"] == 40.0 and train["longitude"] == -3.6
    assert train["route"] == "60000-51003"
    assert train["trip_id"] == "TEST1"
    assert train["prev_station"] == "60000" and train["next_station"] == "60100"
    assert train["position_time"].timestamp() == 1796210000
    assert train["received_at"] == received_at


# --- Risposte vuote o strane ---------------------------------------------------

def test_empty_list(received_at):
    assert parse_trains({"trenes": []}, received_at, 300) == ([], {})


def test_missing_trenes_key(received_at):
    assert parse_trains({}, received_at, 300) == ([], {})


def test_non_numeric_coordinates(received_at):
    data = {"trenes": [{"mat": "1", "latitud": "40.0", "longitud": -3.0, "time": 1}]}
    positions, discarded = parse_trains(data, received_at, 300)
    assert positions == [] and discarded == {"coordinate non numeriche": 1}


# --- Posizioni vecchie ---------------------------------------------------------

def test_stale_position_discarded(received_at):
    data = {"trenes": [
        {"mat": "NEW", "latitud": 40.0, "longitud": -3.0, "time": 1000},
        {"mat": "OLD", "latitud": 41.0, "longitud": -2.0, "time": 1000 - 301},
        {"mat": "LIMIT", "latitud": 42.0, "longitud": -1.0, "time": 1000 - 300},   # esattamente al limite: valida
    ]}
    positions, discarded = parse_trains(data, received_at, max_position_age_s=300)
    assert ids(positions) == {"NEW", "LIMIT"}
    assert discarded == {"posizione troppo vecchia": 1}


# --- Unità multiple ------------------------------------------------------------

def test_split_units():
    assert split_units("121001,121017") == ["121001", "121017"]
    assert split_units(" 121001 , ") == ["121001"]
    assert split_units(449009) == ["449009"]


def test_overlapping_units_keep_newest(received_at):
    data = {"trenes": [
        {"mat": "121001,121017", "latitud": 40.0, "longitud": -3.0, "time": 100},
        {"mat": "121001", "latitud": 40.0, "longitud": -3.0, "time": 105},          # più recente: vince
        {"mat": "121017,999", "latitud": 40.0, "longitud": -3.0, "time": 90},
    ]}
    positions, discarded = parse_trains(data, received_at, 300)
    # Il più recente ("121001") tiene la sua unità; "121001,121017" la condivide → scartato.
    # "121017,999" non condivide unità con "121001" → resta.
    assert ids(positions) == {"121001", "121017,999"}
    assert discarded == {"stesso convoglio (duplicato)": 1}


# --- Campione reale ------------------------------------------------------------

def test_real_sample(sample_data, received_at):
    positions, discarded = parse_trains(sample_data, received_at, 300)
    assert len(positions) + sum(discarded.values()) == len(sample_data["trenes"])
    assert len(positions) > 80
    # Nessuna unità compare in due treni diversi.
    all_units = [unit for p in positions for unit in p["units"]]
    assert len(all_units) == len(set(all_units))
