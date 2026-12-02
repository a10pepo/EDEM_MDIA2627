import json

import psycopg
import pytest
import requests
import responses

import renfe_collector
from renfe_collector import URL, FetchError, fetch_trains_data, load_settings, run_cycle_safely

ONLINE = load_settings({"DB_PASSWORD": "x"})


def offline(path):
    return load_settings({"DB_PASSWORD": "x", "SOURCE_FILE": str(path)})


# --- API Renfe (HTTP simulato con "responses": niente internet nei test) -----------

@responses.activate
def test_ok():
    responses.get(URL, json={"trenes": [{"mat": "1"}]})
    data, received_at = fetch_trains_data(ONLINE)
    assert data["trenes"] == [{"mat": "1"}]
    assert received_at.tzinfo is not None


@responses.activate
def test_empty_list_is_not_an_error():
    responses.get(URL, json={"trenes": []})
    data, _ = fetch_trains_data(ONLINE)
    assert data["trenes"] == []


@responses.activate
@pytest.mark.parametrize("status", [404, 500, 503])
def test_http_error(status):
    responses.get(URL, status=status)
    with pytest.raises(FetchError, match=str(status)):
        fetch_trains_data(ONLINE)


@responses.activate
def test_timeout():
    responses.get(URL, body=requests.Timeout())
    with pytest.raises(FetchError, match="non ha risposto"):
        fetch_trains_data(ONLINE)


@responses.activate
def test_network_error():
    responses.get(URL, body=requests.ConnectionError("niente rete"))
    with pytest.raises(FetchError, match="rete"):
        fetch_trains_data(ONLINE)


@responses.activate
def test_invalid_json():
    responses.get(URL, body="<html>manutenzione</html>")
    with pytest.raises(FetchError, match="JSON"):
        fetch_trains_data(ONLINE)


@responses.activate
@pytest.mark.parametrize("payload", [{}, {"trenes": None}, [1, 2, 3]])
def test_wrong_shape(payload):
    responses.get(URL, json=payload)
    with pytest.raises(FetchError, match="trenes"):
        fetch_trains_data(ONLINE)


def test_request_has_timeout(monkeypatch):
    seen = {}

    def fake_get(url, **kwargs):
        seen.update(kwargs)
        raise requests.Timeout()

    monkeypatch.setattr(requests, "get", fake_get)
    with pytest.raises(FetchError):
        fetch_trains_data(ONLINE)
    assert seen.get("timeout")


# --- Modalità offline (SOURCE_FILE) -----------------------------------------------

def test_source_file(tmp_path):
    path = tmp_path / "feed.json"
    path.write_text(json.dumps({"trenes": [{"mat": "9"}]}), encoding="utf-8")
    data, _ = fetch_trains_data(offline(path))
    assert data["trenes"] == [{"mat": "9"}]


def test_source_file_missing(tmp_path):
    with pytest.raises(FetchError, match="SOURCE_FILE"):
        fetch_trains_data(offline(tmp_path / "non_esiste.json"))


def test_source_file_not_json(tmp_path):
    path = tmp_path / "rotto.json"
    path.write_text("{rotto", encoding="utf-8")
    with pytest.raises(FetchError, match="JSON"):
        fetch_trains_data(offline(path))


# --- Il ciclo NON si ferma mai -------------------------------------------------------

class FakeConn:
    def __init__(self):
        self.closed = False
        self.rolled_back = False

    def close(self):
        self.closed = True

    def rollback(self):
        self.rolled_back = True


def failing_run_once(error):
    def _run_once(conn, settings):
        raise error
    return _run_once


@pytest.mark.parametrize("error", [FetchError("Renfe giù"), RuntimeError("bug imprevisto")])
def test_cycle_survives_errors(monkeypatch, error):
    monkeypatch.setattr(renfe_collector, "run_once", failing_run_once(error))
    conn = FakeConn()
    assert run_cycle_safely(conn, ONLINE) is conn       # nessuna eccezione, stessa connessione


def test_cycle_reconnects_when_db_lost(monkeypatch):
    monkeypatch.setattr(renfe_collector, "run_once", failing_run_once(psycopg.OperationalError("server closed")))
    old, new = FakeConn(), FakeConn()
    assert run_cycle_safely(old, ONLINE, reconnect=lambda settings: new) is new
    assert old.closed


def test_cycle_rolls_back_on_other_db_errors(monkeypatch):
    monkeypatch.setattr(renfe_collector, "run_once", failing_run_once(psycopg.DataError("valore rifiutato")))
    conn = FakeConn()
    assert run_cycle_safely(conn, ONLINE) is conn
    assert conn.rolled_back


def test_connect_with_retry_backoff(monkeypatch):
    attempts = []

    def fake_connect(settings):
        attempts.append(1)
        if len(attempts) < 7:
            raise psycopg.OperationalError("connection refused")
        return "CONNESSIONE"

    waits = []
    monkeypatch.setattr(renfe_collector, "connect_db", fake_connect)
    conn = renfe_collector.connect_with_retry(ONLINE, sleep=waits.append)
    assert conn == "CONNESSIONE"
    assert waits == [1, 2, 4, 8, 16, 30]                # raddoppia, poi si ferma a 30 s


# --- Un giro completo in modalità offline (DB simulato) ------------------------------

def test_run_once_offline(monkeypatch, caplog):
    from conftest import EDGE_CASES_FILE

    saved = {}
    monkeypatch.setattr(renfe_collector, "save_positions", lambda conn, positions: saved.setdefault("p", positions) and len(positions))
    monkeypatch.setattr(renfe_collector, "save_alerts", lambda conn, alerts: saved.setdefault("a", alerts))

    with caplog.at_level("INFO", logger="renfe_collector"):
        summary = renfe_collector.run_once(FakeConn(), offline(EDGE_CASES_FILE))

    assert summary == {"positions": 4, "alerts": 1, "saved": 4}
    assert len(saved["a"]) == 1
    assert "AVVISO" in caplog.text and "validi: 4" in caplog.text
