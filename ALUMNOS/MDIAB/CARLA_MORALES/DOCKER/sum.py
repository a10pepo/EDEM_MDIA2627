# Importamos el módulo sys que nos permite acceder a los
# argumentos que se pasan al programa desde la terminal
import sys

# Comprobamos que se han introducido dos argumentos. En caso contrario, salimos
if len(sys.argv) != 3:
    print("Error: debes introducir exactamente dos números.")
    sys.exit(1)

# Intentamos convertir los argumentos a números decimales
try:
    num1 = float(sys.argv[1])
    num2 = float(sys.argv[2])

# Si alguno de los argumentos no es un número, mostramos un error y salimos
except ValueError:
    print("Error: los argumentos deben ser números.")
    sys.exit(1)

# Calculamos la suma de los dos números
resultado = num1 + num2

# Si el resultado no tiene decimales, lo mostramos como entero
if resultado == int(resultado):
    resultado = int(resultado)

# Mostramos el resultado de la suma
print(f"Sum: {resultado}")
