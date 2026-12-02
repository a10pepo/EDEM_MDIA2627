import pytest

from renfe_collector import ConfigError, load_settings

BASE = {"DB_PASSWORD": "segreta"}


def test_defaults():
    settings = load_settings(BASE)
    assert settings.alert_distance_m == 500
    assert settings.poll_interval_s == 15
    assert settings.max_position_age_s == 300
    assert settings.source_file is None
    assert settings.log_level == "INFO"
    assert (settings.db_host, settings.db_port, settings.db_name) == ("localhost", 5433, "renfe")


def test_values_from_environment():
    settings = load_settings({
        **BASE,
        "ALERT_DISTANCE_METERS": "1200",
        "POLL_INTERVAL_SECONDS": "30",
        "MAX_POSITION_AGE_SECONDS": "60",
        "SOURCE_FILE": "data/flotaLD_sample.json",
        "LOG_LEVEL": "debug",
        "DB_HOST": "db",
        "DB_PORT": "5432",
    })
    assert settings.alert_distance_m == 1200
    assert settings.poll_interval_s == 30
    assert settings.max_position_age_s == 60
    assert settings.source_file == "data/flotaLD_sample.json"
    assert settings.log_level == "DEBUG"
    assert (settings.db_host, settings.db_port) == ("db", 5432)


def test_empty_values_use_defaults():
    settings = load_settings({**BASE, "ALERT_DISTANCE_METERS": "", "SOURCE_FILE": "  "})
    assert settings.alert_distance_m == 500
    assert settings.source_file is None


def test_missing_password():
    with pytest.raises(ConfigError, match="DB_PASSWORD"):
        load_settings({})


@pytest.mark.parametrize("name, value", [
    ("ALERT_DISTANCE_METERS", "abc"),
    ("ALERT_DISTANCE_METERS", "0"),
    ("ALERT_DISTANCE_METERS", "-5"),
    ("POLL_INTERVAL_SECONDS", "10"),       # sotto il minimo di 15 s
    ("MAX_POSITION_AGE_SECONDS", "0"),
    ("DB_PORT", "porta"),
    ("LOG_LEVEL", "TANTISSIMO"),
])
def test_invalid_values(name, value):
    with pytest.raises(ConfigError, match=name):
        load_settings({**BASE, name: value})
