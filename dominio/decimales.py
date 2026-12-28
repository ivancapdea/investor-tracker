"""
Los importes y las cantidades son Decimal, nunca float.

- Se guardan como se escribieron, con 18 decimales como mucho (los de una criptomoneda).
  Una cantidad menor o un número mayor que LARGEST se rechazan, también al restaurar una copia.
- Se calculan con 28 cifras significativas y sin redondeos intermedios. Sumar o restar cantidades guardadas
  puede necesitar más: se hace dentro de localcontext(LOSSLESS).
- Se redondean a céntimos solo al mostrarlos o en el CSV, con el medio céntimo hacia arriba.

Las cotizaciones llegan de los mercados como float y son exactas desde que se guardan. Las variaciones en %, el
desgaste de una skin y las series de los gráficos siguen siendo float: no son dinero ni cantidades.
"""

from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Context, Decimal

Number = Decimal | float | int

LARGEST = Decimal("1e20")
_SMALLEST = Decimal("1e-18")
# Suficiente para sumar sin perder cifras los valores que se guardan: 20 enteras y 18 decimales
LOSSLESS = Context(prec=100, rounding=ROUND_HALF_EVEN)


def exact(value: Number | str) -> Decimal:
    """Un número tal como se escribió: 0.1 es 0,1 y no el float más próximo."""
    number = value if isinstance(value, Decimal) else Decimal(str(value))
    return Decimal(as_text(number.quantize(_SMALLEST, context=LOSSLESS)))


def as_text(number: Decimal) -> str:
    """Sin exponente ni ceros sobrantes: el mismo valor se escribe siempre igual."""
    text = f"{number:f}"
    text = text.rstrip("0").rstrip(".") if "." in text else text
    return "0" if text == "-0" else text


def shown(number: Number, places: int = 2) -> Decimal:
    """Redondeo para mostrar, con el medio céntimo hacia arriba."""
    number = number if isinstance(number, Decimal) else Decimal(str(number))
    return number.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP, context=LOSSLESS)


def json_number(number: Decimal) -> float | str:
    """Para json.dumps: un número o, si perdería cifras, su texto. exact() lee los dos."""
    return float(number) if Decimal(repr(float(number))) == number else as_text(number)


def same_when_sent(a: Number, b: Number) -> bool:
    """True si la página los ve iguales: recibe y devuelve los números como float, con unas 16 cifras."""
    return float(a) == float(b)
