"""
Operaciones que cambian la cartera. Cada una abre su transacción, aplica las reglas de dominio/ y lanza el refresco
de precios si hace falta. No conocen el servidor web: rechazan una operación con las excepciones de dominio/errores.py.
"""
