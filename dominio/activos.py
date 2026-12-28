"""Qué artículo es: su nombre oficial y la clave con la que se guarda su cotización."""

import re
from typing import NamedTuple, Optional

# Majors cuyas cápsulas y paquetes se venden en Steam con el año en el nombre
MAJOR_YEARS = {"Stockholm": 2021, "Antwerp": 2022, "Rio": 2022, "Paris": 2023, "Copenhagen": 2024, "Shanghai": 2024}
_MAJOR_ITEM = re.compile(
    rf"({'|'.join(MAJOR_YEARS)}) (?:(Legends|Challengers|Contenders) (Capsule|Autograph)|(?!\d{{4}} )(.+) Package)"
)
_WEAPON_SKIN = re.compile(
    r"^((?:StatTrak™ |Souvenir )?(?:AK-47|AUG|AWP|CZ75-Auto|Desert Eagle|Dual Berettas|FAMAS|Five-SeveN|G3SG1|Galil AR"
    r"|Glock-18|M249|M4A1-S|M4A4|MAC-10|MAG-7|MP5-SD|MP7|MP9|Negev|Nova|P2000|P250|P90|PP-Bizon|R8 Revolver|SCAR-20"
    r"|SG 553|SSG 08|Sawed-Off|Tec-9|UMP-45|USP-S|XM1014|Zeus x27)) (?!\|)(.+)"
)
_WEARS = ("(Factory New)", "(Minimal Wear)", "(Field-Tested)", "(Well-Worn)", "(Battle-Scarred)")


class AssetKey(NamedTuple):
    """Clave de una cotización. En una moneda, lo que escribió el usuario: su ID verificado en CoinGecko puede cambiar."""

    asset_type: str  # 'crypto' o 'skin'
    asset_key: str


def asset_key(item) -> AssetKey:
    """item: una compra, o cualquier registro con los datos del activo."""
    if item.asset_type == "skin":
        return AssetKey("skin", skin_name(item.market_hash_name, item.wear))
    return AssetKey("crypto", f"{item.symbol.strip().upper()}:{item.coin_id.strip().lower()}")


def official_skin_name(name: str) -> str:
    """Nombre del mercado de Steam a partir de uno abreviado: 'AWP Asiimov' -> 'AWP | Asiimov'."""
    if name == "Weapon Case":
        return "CS:GO Weapon Case"
    name = name.replace("MA41-S", "M4A1-S")  # errata habitual
    if match := _MAJOR_ITEM.fullmatch(name):
        city, stage, kind, map_name = match.groups()
        event = f"{city} {MAJOR_YEARS[city]}"
        if map_name:
            return f"{event} {map_name} Souvenir Package"
        return f"{event} {stage} {'Sticker' if kind == 'Capsule' else 'Autograph'} Capsule"
    return _WEAPON_SKIN.sub(r"\1 | \2", name)


def skin_name(name: str, wear: Optional[str]) -> str:
    """Nombre exacto en Steam y CSFloat: completa los abreviados y añade el desgaste si no está ya."""
    return written_skin_name(official_skin_name(name.strip()), wear)


def written_skin_name(name: str, wear: Optional[str]) -> str:
    """Nombre tal como se escribió, con su desgaste: 'AWP | Asiimov' y 'Field-Tested' -> 'AWP | Asiimov (Field-Tested)'."""
    name, wear = name.strip(), (wear or "").strip()
    return f"{name} ({wear})" if wear and not any(known in name for known in _WEARS) else name
