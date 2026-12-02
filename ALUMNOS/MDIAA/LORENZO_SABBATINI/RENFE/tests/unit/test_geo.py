import pytest

from renfe_collector import distance_meters

MADRID_ATOCHA = (40.4065, -3.6893)
BARCELONA_SANTS = (41.3790, 2.1400)


def test_same_point_is_zero():
    assert distance_meters(*MADRID_ATOCHA, *MADRID_ATOCHA) == 0


def test_madrid_barcelona_about_502_km():
    # Distanza in linea d'aria Atocha–Sants ≈ 502 km (in treno sono ~620 km).
    km = distance_meters(*MADRID_ATOCHA, *BARCELONA_SANTS) / 1000
    assert km == pytest.approx(502, rel=0.01)


def test_symmetric():
    assert distance_meters(*MADRID_ATOCHA, *BARCELONA_SANTS) == pytest.approx(
        distance_meters(*BARCELONA_SANTS, *MADRID_ATOCHA)
    )


def test_small_distance_in_meters():
    # 0.0018 gradi di latitudine ≈ 200 m (1 grado ≈ 111,2 km)
    assert distance_meters(40.0, -3.6, 40.0018, -3.6) == pytest.approx(200, abs=1)
