import sys


if len(sys.argv) != 3:
    print("Uso: python sum.py <numero1> <numero2>", file=sys.stderr)
    sys.exit(1)

try:
    numero1 = float(sys.argv[1])
    numero2 = float(sys.argv[2])
except ValueError:
    print("Error: los dos argumentos deben ser números.", file=sys.stderr)
    sys.exit(1)

resultado = numero1 + numero2
if resultado.is_integer():
    resultado = int(resultado)
print(f"Sum: {resultado}")
