import sys                      

def main():
    if len(sys.argv) != 3:
        print("Uso: docker run pysum <numero1> <numero2>")
        sys.exit(1)             

    try:
        a = float(sys.argv[1])  
        b = float(sys.argv[2])  
    except ValueError:          
        print("Error: los dos parámetros deben ser números")
        sys.exit(1)

    resultado = a + b
    if resultado.is_integer():  
        resultado = int(resultado)
    print(f"Sum: {resultado}")  

if __name__ == "__main__":     
    main()