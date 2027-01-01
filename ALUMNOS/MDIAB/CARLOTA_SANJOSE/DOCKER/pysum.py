import sys

def sumar():
    # Compruebo que se hayan pasado exactamente 2 parámetros
    if len(sys.argv) != 3:
        print("Error: Debes pasar exactamente dos números. Ejemplo: docker run mi-suma 5 10")
        return

    try: # Antes de hacer la suma tengo que comrpobar que estoy sumando dos numeros 
        num1 = float(sys.argv[1])
        num2 = float(sys.argv[2])
        print(f"El resultado de la suma es: {num1 + num2}")
    except ValueError:
        print("Error: Ambos parámetros deben ser números.")

sumar()