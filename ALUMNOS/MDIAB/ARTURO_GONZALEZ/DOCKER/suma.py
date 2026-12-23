# Importamos el módulo sys y lo llamamos s para abreviar.
import sys as s

# s.argv[0] contiene el nombre del archivo.
# Leemos los dos argumentos de la terminal y los convertimos de texto a enteros.
numero_1 = int(s.argv[1])  # Primer número
numero_2 = int(s.argv[2])  # Segundo número

# Sumamos los dos números y guardamos el resultado.
resultado = numero_1 + numero_2

# La f permite insertar el valor de cada variable entre llaves {}.
print(f"La suma de {numero_1} y {numero_2} es: {resultado}")