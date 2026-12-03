"""Tests de geo.py: Haversine y regla de alerta"""
import pytest

from geo import MISMO_PUNTO_M, distancia_metros, es_alerta, mismo_punto

MADRID = (40.4168, -3.7038)
BARCELONA = (41.3874, 2.1686)


def test_mismo_punto_da_cero():
    assert distancia_metros(*MADRID, *MADRID) == 0


def test_madrid_barcelona_unos_505_km():
    # Distancia ortodromica conocida: ~505 km (Haversine con Tierra esferica, margen del 1 %)
    assert distancia_metros(*MADRID, *BARCELONA) == pytest.approx(505_000, rel=0.01)


def test_un_grado_de_latitud_son_unos_111_km():
    assert distancia_metros(40, -3, 41, -3) == pytest.approx(111_195, rel=0.001)


def test_es_simetrica():
    assert distancia_metros(*MADRID, *BARCELONA) == pytest.approx(distancia_metros(*BARCELONA, *MADRID))


def test_un_grado_de_longitud_mide_menos_lejos_del_ecuador():
    en_ecuador = distancia_metros(0, 0, 0, 1)
    en_espana = distancia_metros(40, 0, 40, 1)
    assert en_espana < en_ecuador


def test_cruza_el_meridiano_180():
    # 179.9 E y 179.9 W estan a 0.2 grados, no a 359.8
    assert distancia_metros(0, 179.9, 0, -179.9) == pytest.approx(22_239, rel=0.001)


@pytest.mark.parametrize("distancia, umbral, esperado", [
    (500, 1000, True),       # claramente por debajo
    (999.9, 1000, True),
    (1000, 1000, False),     # igual al umbral: NO (el enunciado pide estrictamente menor)
    (1500, 1000, False),
    (MISMO_PUNTO_M, 1000, True),          # justo 1 m ya cuenta como dos trenes distintos
    (MISMO_PUNTO_M - 0.01, 1000, False),  # menos de 1 m: mismo tren fisico, no alerta
    (0, 1000, False),
])
def test_regla_de_alerta(distancia, umbral, esperado):
    assert es_alerta(distancia, umbral) is esperado


def test_mismo_punto():
    assert mismo_punto(0.5)
    assert not mismo_punto(1)
