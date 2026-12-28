"""Nombres de los mercados de skins y lectura de los precios que dan como texto."""
import re
from typing import Optional

# Steam y CSFloat tienen su propio proveedor; el resto son medias o mínimos, no un mercado
EXCLUDED_MARKET_KEYS = {
    "steam",
    "steammarket",
    "steamcommunity",
    "csfloat",
    "float",
    "minexterno",
    "minexternal",
    "externalmin",
    "externo",
    "real",
    "minimo",
}

CANONICAL_MARKET_NAMES: dict[str, str] = {
    "buff": "Buff163",
    "buff163": "Buff163",
    "buffmarket": "Buff Market",
    "skinport": "Skinport",
    "dmarket": "DMarket",
    "waxpeer": "Waxpeer",
    "bitskins": "BitSkins",
    "skinbaron": "SkinBaron",
    "csmoney": "CS.Money",
    "gamerpay": "GamerPay",
    "shadowpay": "ShadowPay",
    "swapgg": "Swap.gg",
    "lisskins": "Lis-Skins",
    "youpin": "Youpin898",
    "youpin898": "Youpin898",
    "cmarket": "CS Market",
    "marketcsgo": "MarketCSGO",
    "haloskins": "HaloSkins",
}


def is_excluded_market(market_key: str) -> bool:
    """
    Excluye Steam y CSFloat (ya tienen columnas dedicadas) y claves genéricas como 'Min. Externo'.
    """
    clean = (
        market_key.lower()
        .replace("-", "")
        .replace("_", "")
        .replace(".", "")
        .replace(" ", "")
        .replace("í", "i")
        .strip()
    )
    if "extern" in clean or "minextern" in clean:
        return True
    return clean in EXCLUDED_MARKET_KEYS


def canonical_market_name(market_key: str) -> str:
    """El nombre del mercado como se muestra: «buff_163» es «Buff163»."""
    clean = market_key.lower().replace("-", "").replace("_", "").replace(".", "").strip()
    return CANONICAL_MARKET_NAMES.get(clean, market_key.strip().title())


def parse_price(text: Optional[str]) -> Optional[float]:
    """'12,50€', '1.250,50€' o '$15.99', con dos decimales. None si no es un precio."""
    if not text:
        return None
    cleaned = re.sub(r"[^\d,\.]", "", str(text)).strip()
    if not cleaned:
        return None

    if "." in cleaned and "," in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        cleaned = cleaned.replace(",", ".")

    try:
        return round(float(cleaned), 2)
    except (ValueError, TypeError):
        return None
