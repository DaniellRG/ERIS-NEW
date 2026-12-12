# -*- coding: utf-8 -*-
def sumar(a, b):
    return a + b
def restar(a, b):
    return a - b
def multiplicar(a, b):
    return a * b
def dividir(a, b):
    if b != 0:
        return a / b
    else:
        return 'Error: División por cero'

def main():
    print(f'Hola, soy ERIS y esta es mi calculadora.')
    print(f'Suma de 5 + 3: {sumar(5, 3)}')
    print(f'Resta de 10 - 4: {restar(10, 4)}')
    print(f'Multiplicación de 6 * 7: {multiplicar(6, 7)}')
    print(f'División de 10 / 2: {dividir(10, 2)}')
    print(f'División por cero: {dividir(10, 0)}')

if __name__ == '__main__':
    main()