import sys
from decimal import Decimal

primero, segundo = sys.argv[1:]
suma = Decimal(primero) + Decimal(segundo)

print(f"Sum: {suma}")
