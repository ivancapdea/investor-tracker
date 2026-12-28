"""
Fuentes externas de precios y del cambio USD/EUR, una por archivo.

Solo preguntan y traducen la respuesta: no conocen la base de datos ni deciden qué precio vale. Eso es de services/.
Se usan a través de `proveedores.current`, sin copiarlo a otro nombre: los tests y la demo lo sustituyen.
"""
from configuracion import Settings, read_settings
from proveedores.binance import Binance
from proveedores.cambio import Frankfurter, OpenER
from proveedores.cliente import Http
from proveedores.coingecko import CoinGecko
from proveedores.csfloat import CSFloat
from proveedores.kucoin import KuCoin
from proveedores.skinport import Skinport
from proveedores.steam import Steam
from proveedores.steamwebapi import SteamWebApi
from proveedores.waxpeer import Waxpeer


class Providers:
    def __init__(self, settings: Settings):
        self.http = Http()

        def build(provider, **options):
            return provider(self.http, enabled=provider.id not in settings.disabled_sources, **options)

        self.coingecko = build(CoinGecko)
        self.binance = build(Binance)
        self.kucoin = build(KuCoin)
        self.csfloat = build(CSFloat, api_key=settings.csfloat_api_key)
        self.steam = build(Steam)
        self.skinport = build(Skinport)
        self.waxpeer = build(Waxpeer)
        self.steamwebapi = build(SteamWebApi, api_key=settings.steamwebapi_key)
        self.frankfurter = build(Frankfurter)
        self.open_er = build(OpenER)


current = Providers(read_settings())
