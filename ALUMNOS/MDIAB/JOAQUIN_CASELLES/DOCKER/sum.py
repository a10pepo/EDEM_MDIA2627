import argparse
from decimal import Decimal, InvalidOperation


def parse_number(value):
    try:
        number = Decimal(value)
    except InvalidOperation:
        raise argparse.ArgumentTypeError(f"{value!r} no es un número válido") from None

    if not number.is_finite():
        raise argparse.ArgumentTypeError(f"{value!r} debe ser un número finito")
    return number


def main():
    parser = argparse.ArgumentParser(description="Suma dos números.")
    parser.add_argument("a", type=parse_number)
    parser.add_argument("b", type=parse_number)
    args = parser.parse_args()
    print(f"Sum: {args.a + args.b:f}")


if __name__ == "__main__":
    main()
