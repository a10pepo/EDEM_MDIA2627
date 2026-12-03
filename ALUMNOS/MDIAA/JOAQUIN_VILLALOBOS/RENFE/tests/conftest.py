"""Configuracion comun de los tests (pytest la carga sola antes que los ficheros test_*.py)"""
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

# Para poder hacer "import renfe_collector", "import geo" y "import main" (la API) desde los tests
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "api"))

# La API lee la conexion de variables de entorno al importarse. Son valores falsos:
# el pool se crea cerrado (open=False) y los tests sustituyen las consultas, asi que nunca se conecta a nada
os.environ.setdefault("DB_HOST", "bd-de-prueba")
os.environ.setdefault("DB_NAME", "renfe")
os.environ.setdefault("DB_USER", "renfe")
os.environ.setdefault("DB_PASSWORD", "no-se-usa")
os.environ.setdefault("ALERT_DISTANCE_METERS", "1000")
os.environ.setdefault("FRESHNESS_SECONDS", "120")

# El colector no debe generar el mapa ni leer el fichero de ejemplo salvo que un test lo pida
os.environ["MAP_OUTPUT"] = ""
os.environ.pop("RENFE_SAMPLE_FILE", None)
