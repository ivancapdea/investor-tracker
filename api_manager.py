import os
import requests
import urllib.parse
from dotenv import load_dotenv

load_dotenv()

class APIManager:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            "Accept": "application/json",
            "Accept-Encoding": "gzip, deflate, br",
            "Accept-Language": "es-ES,es;q=0.9,en;q=0.8"
        })

    def get_crypto_prices(self, coin_symbols):
        if not coin_symbols:
            return {}
            
        ticker_map = {
            "btc": "bitcoin", "eth": "ethereum", "xrp": "ripple", 
            "link": "chainlink", "dot": "polkadot", "rune": "thorchain",
            "hbar": "hedera-hashgraph", "dag": "constellation-labs",
            "vra": "verasity", "sonic": "sonic",
            "near": "near", "avax": "avalanche-2", "render": "render-token",
            "ondo": "ondo-finance", "xlm": "stellar", "aster": "aster", "hype": "hyperliquid"
        }
        
        mapped_ids = []
        reverse_map = {}
        for symbol in coin_symbols:
            clean_sym = symbol.lower()
            cg_id = ticker_map.get(clean_sym, clean_sym)
            mapped_ids.append(cg_id)
            reverse_map[cg_id] = clean_sym
            
        ids_str = ",".join(mapped_ids)
        # CAMBIO CLAVE: Pedimos el precio en USD para que coincida con tus compras en USDT/USDC
        url = f"https://api.coingecko.com/api/v3/simple/price?ids={ids_str}&vs_currencies=usd"
        
        try:
            response = self.session.get(url, timeout=10)
            if response.status_code == 200:
                data = response.json()
                return {reverse_map.get(k, k): v.get('usd', 0.0) for k, v in data.items()}
            else:
                print(f"[CoinGecko] Error HTTP: {response.status_code}")
        except Exception as e:
            print(f"[CoinGecko] Error de conexión: {e}")
            
        return {}

    def get_skinport_prices(self):
        url = "https://api.skinport.com/v1/items"
        params = {
            "app_id": 730,
            "currency": "EUR"
        }
        try:
            response = self.session.get(url, params=params, timeout=20)
            if response.status_code == 200:
                data = response.json()
                print("[Skinport] Base de datos de precios descargada con éxito.")
                
                precios = {}
                for item in data:
                    nombre = item.get("market_hash_name")
                    if not nombre:
                        continue
                    
                    min_price = item.get("min_price")
                    suggested_price = item.get("suggested_price")
                    
                    # Usa min_price o suggested_price si min_price es None
                    precio_final = min_price if min_price is not None else suggested_price
                    precios[nombre] = float(precio_final) if precio_final is not None else 0.0
                    
                return precios
            else:
                print(f"[Skinport] Error HTTP: {response.status_code}")
        except Exception as e:
            print(f"[Skinport] Error de conexión: {e}")
            
        return {}
