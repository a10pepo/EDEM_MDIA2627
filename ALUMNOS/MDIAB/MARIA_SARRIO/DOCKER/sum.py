import sys

def sumar(num1, num2):
    resultado = num1 + num2
    return resultado

num1 = int(sys.argv[1])
num2 = int(sys.argv[2])

resultado = sumar(num1, num2)

print(f"Sum: {resultado}")
