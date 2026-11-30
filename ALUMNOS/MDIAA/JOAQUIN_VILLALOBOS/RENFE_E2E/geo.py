"""Calculos geograficos compartidos por el colector y la API (una sola formula, un solo sitio)"""
import math                                                         #Funciones matematicas (sin, cos, radianes...) para Haversine

RADIO_TIERRA_M = 6_371_000                                          #Radio medio de la Tierra en metros


"""Distancia en metros entre dos puntos sobre la superficie de la Tierra (Haversine)"""
def distancia_metros(lat1, lon1, lat2, lon2):
    # 1. Pasar de grados a radianes (sin y cos de Python trabajan en radianes)
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    # 2. Formula de Haversine: calcula el angulo entre los dos puntos visto desde el centro de la Tierra
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    c = 2 * math.asin(math.sqrt(a))

    # 3. Angulo x radio = distancia sobre la superficie
    return RADIO_TIERRA_M * c
