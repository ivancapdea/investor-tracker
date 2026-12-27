"""Noticias: reglas que puntúan, explican y eligen las destacadas. Titulares y monedas inventados."""
import re
import unittest
from datetime import datetime, timedelta, timezone

from services.news_feeds import SOURCES, NewsItem
from services.news_rules import RULES, Candidate, Rules, Verdict, keep_unannounced, pick_featured, score
from services.news_terms import COINS, CS2_NAMES, EVENTS, TERMS

NOW = datetime(2026, 12, 26, 12, tzinfo=timezone.utc)
SOURCE = {source.id: source for source in SOURCES}
CRIPTO, ECONOMIA, BOLSA, BCE, STEAM = "criptonoticias", "europapress", "cincodias", "bce", "steam_cs2"
GAME_FILES = "gametracking_cs2"

TEST_RULES = Rules(
    TERMS.replace("CRIPTO: ", "CRIPTO: cambix | ", 1),
    COINS + "nebulacoin | NBC | nebulacoin\nfaro | FARO | faro*\naltura-2 | ALTA | altura, cima\n",
)
OWNED = [("nebulacoin", "NBC"), ("faro", "FARO"), ("altura-2", "ALTA")]
UPDATE = "Actualización de Counter\u2011Strike 2"

# Caso, canal, horas, titular, cuerpo, puntos, símbolos propios reconocidos y otras monedas en cartera
CASES = [
    ("C01", CRIPTO, 12, "Cambix sufre un robo de 80 millones en criptomonedas", "", 42, "", []),
    ("C02", ECONOMIA, 2, "La aduana detecta un hackeo que expuso datos personales", "", 0, "", []),
    ("C03", ECONOMIA, 1, "El BOE publica la convalidación del decreto ley de las pensiones", "", 0, "", []),
    ("C04", STEAM, 3, "Gran final del torneo",
     "El equipo A gana 13-8. Las pegatinas están disponibles en la tienda.", 0, "", []),
    ("C05", STEAM, 48, "Campeones del torneo",
     "El equipo A gana 13-8. Todas las pegatinas tienen ahora un descuento.", 35, "", []),
    ("C06", STEAM, 1, UPDATE, "Se añadieron píxeles en las cajas de munición.", 0, "", []),
    ("C07", BCE, 24, "Monetary policy decisions", "", 42, "", []),
    ("C08", BCE, 1, "ECB selects design for new banknotes", "", 0, "", []),
    ("C09", CRIPTO, 0, "Nebulacoin cae tras dos días de ventas", "", 40, "NBC", []),
    ("C10", CRIPTO, 0, "Nebulacoin podría subir un 40 % en enero", "", 15, "NBC", []),
    ("C11", ECONOMIA, 0, "Guía: qué hacer si el BCE baja los tipos, ¿te afecta?", "", 20, "", []),
    ("C12", CRIPTO, -0.2, "Un exploit vacía un protocolo DeFi", "", 50, "", []),
    ("C15", CRIPTO, 0, "Faro legal para las criptomonedas: entra en vigor la ley", "", 45, "", []),
    ("C16", CRIPTO, 0, "La red Faro sufre un exploit", "", 65, "FARO", []),
    ("C17", CRIPTO, 0, "NBC cae un 5 %", "", 40, "NBC", []),
    ("C18", BOLSA, 0, "NBC cae en Bolsa tras presentar resultados", "", 25, "", []),
    ("C19", CRIPTO, 0, "Las altas en exchanges crecen y el mercado cripto cierra al alza", "", 25, "", []),
    ("C20", CRIPTO, 0, "Cima, ahora Altura, cae un 10 %", "", 40, "ALTA", []),
    ("C21", ECONOMIA, 48, "La inflación baja al 2,4 %", "", 25, "", []),
    ("C22", ECONOMIA, 1, "Un ataque con misiles alcanza la capital", "", 0, "", []),
    ("C23", ECONOMIA, 6, "Un ataque cierra el estrecho de Ormuz a los petroleros", "", 41, "", []),
    ("C24", BOLSA, 4, "Wall Street se desploma en su peor sesión del año", "", 47, "", []),
    ("C25", BOLSA, 0, "Wall Street cierra al alza", "", 25, "", []),
    ("C28", ECONOMIA, 0, "La Fed anuncia un recorte de tipos de 25 puntos básicos", "", 50, "", []),
    ("C29", ECONOMIA, 0, "El mercado descuenta otra subida de tipos en marzo", "", 50, "", []),
    ("C30", ECONOMIA, 0, "El BCE congela los tipos", "", 50, "", []),
    ("C31", ECONOMIA, 0, "El paro baja en 20.000 personas en noviembre", "", 50, "", []),
    ("C32", ECONOMIA, 0, "El empleo crece un 2 % en el tercer trimestre", "", 50, "", []),
    ("C33", CRIPTO, 0, "Hackathon de Ethereum reúne a 500 desarrolladores", "", 0, "", []),
    ("C34", ECONOMIA, 0, "El BCE revisa al alza sus previsiones de inflación", "", 50, "", []),
    ("C35", CRIPTO, 0, "La CFTC prohíbe un mercado de predicción con criptomonedas", "", 45, "", []),
    ("C36", ECONOMIA, 0, "Como se esperaba, la Fed baja los tipos de interés", "", 50, "", []),
    ("C37", ECONOMIA, 0, "Chile reabre una mina de cobre y aumentan sus exportaciones", "", 0, "", []),
    ("C38", ECONOMIA, 0, "El fiscal pide seis años para el expresidente del banco", "", 0, "", []),
    ("C39", CRIPTO, 0, "Las memecoins pierden el hype de 2025", "", 0, "", [("hyperliquid", "HYPE")]),
    ("C40", CRIPTO, 0, "Un link falso roba criptomonedas", "", 50, "", [("chainlink", "LINK")]),
    ("C41", CRIPTO, 0, "Faro cae un 20 %", "", 40, "FARO", []),
    ("C42", CRIPTO, 0, "Faro se desploma un 40 % en un día", "", 65, "FARO", []),
    ("C43", BOLSA, 0, "Nebulacoin sufre un robo de 100 millones", "", 65, "NBC", []),
    ("C44", BOLSA, 0, "Nebulacoin se desploma un 60 %", "", 65, "NBC", []),
    ("C45", BOLSA, 11, "Wall Street se desploma en su peor sesión del año", "", 43, "", []),
    ("C46", STEAM, 0, UPDATE,
     "<li>Se ha añadido un nuevo mapa</li><li>Corregido un fallo visual al abrir cajas</li>", 0, "", []),
    ("C47", ECONOMIA, 0, "El euríbor sube y encarece las hipotecas", "", 50, "", []),
    ("C48", ECONOMIA, 0, "El Gobierno presenta los presupuestos generales de 2028", "", 45, "", []),
    ("C49", CRIPTO, 0, "Una red de pruebas ensaya firmas poscuánticas", "", 15, "", []),
    ("C50", CRIPTO, 0, "Dogecoin se desploma un 30 %", "", 25, "", []),
    ("C51", CRIPTO, 0, "Un protocolo aportará 50 millones para cubrir deuda incobrable", "", 50, "", []),
    ("C52", ECONOMIA, 0, "Nuevas restricciones a la venta de tierras raras", "", 45, "", []),
    ("C53", ECONOMIA, 0, "La OPEP recorta su producción", "", 45, "", []),
    ("C54", ECONOMIA, 0, "Paro de transportistas: suben los precios del pescado", "", 0, "", []),
    ("C55", CRIPTO, 0, "El mercado de criptomonedas se desploma un 15 % en un día", "", 50, "", []),
    ("C56", BOLSA, 0, "El Nikkei se desploma un 12 % en su peor sesión", "", 50, "", []),
    ("C57", BOLSA, 0, "Una eléctrica se dispara un 12 % en Bolsa tras una opa", "", 25, "", []),
    ("C58", CRIPTO, 0, "USDT se desploma a 0,90 dólares", "", 50, "", []),
    ("C59", ECONOMIA, 0, "Javier Solana pide sancionar a las empresas rusas", "", 0, "", [("solana", "SOL")]),
    ("C60", ECONOMIA, 0, "Un impuesto sobre los perros en Alemania", "", 0, "", []),
    ("C61", STEAM, 0, UPDATE,
     "<li>Los contratos de mejora ahora permiten cambiar cinco guantes por un cuchillo</li>", 70, "", []),
    ("C62", STEAM, 0, "Verbena", "<p>Hoy lanzamos la cápsula de pegatinas Verbena.</p>", 70, "", []),
    ("C63", STEAM, 0, UPDATE, "<li>Se ha retirado la caja Horizonte del paquete semanal</li>", 70, "", []),
    ("C64", STEAM, 0, UPDATE, "<li>Los intercambios tendrán un límite de 50 objetos al día</li>", 70, "", []),
    ("C65", STEAM, 0, UPDATE, "<li>Sube la comisión del mercado de la comunidad</li>", 70, "", []),
    ("C66", STEAM, 0, UPDATE,
     "<li>Se corrigió la textura de una caja nueva</li><li>La caja Bruma ya está disponible</li>", 70, "", []),
    ("C67", STEAM, 0, UPDATE, "<li>Se añadió una colisión a la caja del túnel</li>", 0, "", []),
    ("C68", STEAM, 0, UPDATE,
     "<li>Se corrigió un error por el que las nuevas pegatinas no se veían</li>", 0, "", []),
    ("C69", STEAM, 0, UPDATE, "<li>Nueva animación al inspeccionar el cuchillo</li>", 0, "", []),
    ("C70", STEAM, 0, UPDATE, "<li>Se añadió un icono nuevo para las pegatinas en el menú</li>", 0, "", []),
    ("C71", STEAM, 0, UPDATE, "<li>Los guantes ya no atraviesan el arma al recargar</li>", 0, "", []),
    ("C72", ECONOMIA, 0, "Counter-Strike estrena una colección de guantes", "", 60, "", []),
]


def judge(title, source=CRIPTO, body="", tags=(), coins=OWNED, stablecoins=(), has_skins=True, rules=TEST_RULES):
    item = NewsItem(id="0", title=title, url="https://example.com/1", published_at=NOW, tags=list(tags), body=body)
    return rules.judge(item, SOURCE[source], rules.portfolio(coins, stablecoins, has_skins))


def owned_symbols(verdict):
    """Lo que el motivo de la cartera dice que es tuyo."""
    prefix = "En tu cartera: "
    return next((r.removeprefix(prefix) for r in verdict.reasons if r.startswith(prefix)), "") if verdict else ""


class ScoreTests(unittest.TestCase):
    def test_casos(self):
        for case, source, hours, title, body, points, symbols, extra in CASES:
            with self.subTest(case, title=title):
                verdict = judge(title, source, body, coins=OWNED + extra)
                published_at = NOW - timedelta(hours=hours)
                self.assertEqual(score(verdict.base, published_at, NOW) if verdict else 0, points)
                self.assertEqual(owned_symbols(verdict), symbols)

    def test_redondeo_y_minimo(self):
        two_days_ago = NOW - timedelta(hours=48)
        for base, points in ((25, 13), (45, 23), (50, 25), (0, 0), (-15, 0)):
            with self.subTest(base):
                self.assertEqual(score(base, two_days_ago, NOW), points)
        self.assertEqual(score(50, NOW + timedelta(hours=48), NOW), 50)

    def test_solo_cuenta_el_evento_mayor(self):
        for title, event in (
            ("Un exploit vacía un exchange mientras sube la inflación", "seguridad"),
            ("La inflación hunde a Wall Street", "macro"),
            ("Bitcoin se desploma tras la nueva ley", "brusco"),
            ("La nueva ley obliga a los exchanges a prepararse para la guerra", "regulacion"),
            ("Bitcoin cae tras el hard fork", "mercado"),
        ):
            with self.subTest(title):
                self.assertEqual(judge(title).event, event)

    def test_etf(self):
        self.assertEqual(judge("Los ETF registran entradas de 90 millones", BOLSA).event, "mercado")
        self.assertIsNone(judge("Qué contiene un ETF", BOLSA))

    def test_el_cuerpo_y_las_etiquetas_no_crean_eventos(self):
        text = "Un exploit vacía un protocolo de criptomonedas"
        self.assertIsNone(judge("Resumen de la jornada", CRIPTO, body=text, tags=["Hackeo", "Bitcoin"]))
        self.assertIsNone(judge("Counter-Strike celebra su aniversario", ECONOMIA, body="Ya disponible la nueva caja"))


class PenaltyTests(unittest.TestCase):
    def test_solo_la_mayor(self):
        ad, opinion, interview = ("Puntúa menos: guía, lista o promoción", "Puntúa menos: opinión o pronóstico",
                                  "Puntúa menos: entrevista")
        for title, tags, base, reason in (
            ("Cómo afecta la inflación a tus ahorros", [], 20, ad),
            ("5 claves de la inflación", [], 20, ad),
            ("La inflación, en 3 preguntas: ¿seguirá alta?", [], 20, ad),
            ("La inflación sigue alta", ["Economía", "Patrocinado"], 20, ad),
            ("La inflación sigue alta", ["Nota de prensa"], 20, ad),
            ("¿Seguirá alta la inflación? Los datos", [], 25, opinion),
            ("La inflación, ¿seguirá alta?", [], 25, opinion),
            ("La inflación sigue alta", ["Opinión"], 25, opinion),
            ("La inflación sigue alta", ["Podcasts"], 25, opinion),
            ("Ana Ejemplo: “La inflación seguirá alta”", [], 40, interview),
            ("Entrevista sobre la inflación", [], 40, interview),
            ("La inflación sigue alta", ["Economía"], 50, None),
            ("Como se temía, la inflación sigue alta", [], 50, None),
        ):
            with self.subTest(title, tags=tags):
                verdict = judge(title, ECONOMIA, tags=tags)
                self.assertEqual(verdict.base, base)
                self.assertEqual(verdict.reasons, ["Tipos, inflación, empleo y deuda", *([reason] if reason else [])])


class CoinTests(unittest.TestCase):
    def assert_symbols(self, title, symbols, source=CRIPTO, **portfolio):
        with self.subTest(title):
            self.assertEqual(owned_symbols(judge(title, source, **portfolio)), symbols)

    def test_palabra_corriente(self):
        for title, symbols in (
            ("Sube la red Faro un 8 %", "FARO"),
            ("Mercado cripto: Faro sube un 8 %", "FARO"),
            ("Un robo en faro protocol", "FARO"),
            ("Faro Network sufre un robo", "FARO"),
            ("Faro (FARO): un robo de 3 millones", "FARO"),
            ("Un robo a la luz de un faro", ""),
            ("Mercado cripto: Faro de Alejandría y un robo", ""),
            ("“Faro de libertad”: robo en un exchange", ""),
            ("faro cae: robo en un exchange", ""),
        ):
            self.assert_symbols(title, symbols)

    def test_ticker(self):
        self.assert_symbols("Roban 3 millones en $NBC", "NBC")
        self.assert_symbols("Roban 3 millones en nbc", "")
        self.assert_symbols("ROBAN 3 MILLONES EN NBC", "")
        self.assert_symbols("ROBAN 3 MILLONES EN NEBULACOIN", "NBC")
        # Una sigla corriente y una sola letra no identifican a una moneda; su nombre, sí
        coins = [("ethereum-classic", "ETC"), ("sonic-3", "S")]
        self.assert_symbols("Robo de tokens, NFT, ETC y S", "", coins=coins)
        self.assert_symbols("Robo en Ethereum Classic y en Sonic", "ETC, S", coins=coins)

    def test_contexto_cripto(self):
        self.assert_symbols("Wall Street cae y NBC también", "", BOLSA)
        self.assert_symbols("Wall Street cae y NBC también, con otros tokens", "NBC", BOLSA)
        self.assert_symbols("Wall Street cae y NBC también, con Nebulacoin y Faro", "NBC, FARO", BOLSA)
        self.assert_symbols("La Bolsa cae en la isla de Faro", "", BOLSA)

    def test_gana_el_nombre_mas_largo(self):
        coins = [("bitcoin", "BTC"), ("bitcoin-cash", "BCH")]
        self.assert_symbols("Bitcoin Cash sufre un robo", "BCH", coins=coins)
        self.assert_symbols("Bitcoin sufre un robo", "BTC", coins=coins)
        self.assert_symbols("Robo de Bitcoin y Bitcoin Cash", "BTC, BCH", coins=coins)

    def test_moneda_fuera_de_la_tabla(self):
        coins = [("dos-palabras-2", "DPX"), ("zumbix", "ZUMBIX")]
        for title, symbols in (
            ("Robo en Dos Palabras", "DPX"),
            ("Robo de DPX", "DPX"),
            ("Robo en palabras", ""),
            ("Robo de ZUMBIX", "ZUMBIX"),
            # Su nombre es el propio símbolo: en minúsculas podría ser otra cosa
            ("Robo de zumbix", ""),
        ):
            self.assert_symbols(title, symbols, coins=coins, rules=RULES)
        # Su nombre no basta como contexto fuera de los canales de criptomonedas
        self.assert_symbols("La Bolsa cae en dos palabras", "", BOLSA, coins=coins, rules=RULES)
        self.assert_symbols("¡Robo en un exchange!", "", coins=[("", "XYZ")], rules=RULES)

    def test_monedas_estables(self):
        self.assert_symbols("Tether pierde la paridad", "USDT", coins=[], stablecoins=["USDT"])
        self.assert_symbols("EURC pierde la paridad", "EURC", coins=[], stablecoins=["EURC"])
        self.assert_symbols("USDC pierde la paridad", "", coins=[], stablecoins=["USDT"])
        self.assertEqual(judge("Tether pierde la paridad", coins=[], stablecoins=["USDT"]).base, 65)

    def test_sin_cartera(self):
        self.assertEqual(judge("Nebulacoin sufre un robo", coins=[], has_skins=False).reasons,
                         ["Seguridad y solvencia"])


class CS2Tests(unittest.TestCase):
    def test_tener_skins(self):
        title, body = "Campeones del torneo", "Las pegatinas tienen ahora un descuento."
        self.assertEqual(judge(title, STEAM, body, has_skins=True).base, 70)
        self.assertEqual(judge(title, STEAM, body, has_skins=False).base, 55)

    def test_que_separa_las_frases(self):
        """El objeto y el cambio solo valen juntos en la misma frase."""
        for cut in (".", "!", "?", ";", "<br>", "<br/>", "</li>\n<LI>", "</p><p class='x'>", "<div>", "<tr>", "<h1>",
                    "<h6>"):
            with self.subTest(cut):
                self.assertIsNone(judge("Notas", STEAM, f"Hay cajas{cut} Un mapa nuevo"))
        for joint in (" ", ", ", "<b>", " <i>de</i> ", "&nbsp;", "<link>"):
            with self.subTest(joint):
                self.assertIsNotNone(judge("Notas", STEAM, f"Hay cajas{joint} con un diseño nuevo"))

    def test_el_titulo_no_se_mezcla_con_el_cuerpo(self):
        self.assertIsNone(judge("Cajas", STEAM, "Un mapa nuevo"))
        self.assertIsNotNone(judge("Nuevas cajas", STEAM))

    def test_en_los_archivos_del_juego_solo_cuentan_los_objetos(self):
        # Un «token» es una moneda del juego e IPC, comunicación entre procesos
        for title in ("Token exploit: NBC", "New IPC implementation"):
            with self.subTest(title):
                self.assertIsNotNone(judge(title, STEAM))
                self.assertIsNone(judge(title, GAME_FILES))
        self.assertEqual(judge("IPC exploit fixed, new NBC token sticker", GAME_FILES).reasons, [
            "Cambios en CS2: pegatinas", "Tienes skins de CS2", "Visto en los archivos del juego"])

    def test_titulares_de_otros_canales(self):
        for name in ("Counter-Strike", "Counter\u2011Strike", "Counter–Strike 2", "CS2"):
            with self.subTest(name):
                self.assertEqual(judge(f"{name} estrena una caja", BOLSA).event, "cs2")
        self.assertIsNone(judge("La tienda estrena una caja", BOLSA))


class GameFilesTests(unittest.TestCase):
    """Resúmenes en inglés de los archivos del juego. Textos y objetos inventados."""

    def test_lo_que_puede_afectar_a_los_precios(self):
        for line, names in {
            'New "Verbena Sticker Capsule" (item 9999)': "cápsulas, pegatinas",
            "Store sticker prices change: Foil 100 → 140": "pegatinas",
            "All stickers are now on sale": "pegatinas",
            "Horizonte Case removed from the weekly drop pool": "cajas",
            'New item "Sealed Bruma Terminal"': "cajas",
            "Six new knife finishes, with materials and icons for every knife": "cuchillos",
            "Armory offers now limited until 3 Jan 2027: `set_bruma`, `crate_community_99`, `kc_verbena`":
                "cajas, colecciones, colgantes",
            "XP shop offers are leaving soon": "armería",
            'New collection "The Verbena Collection"': "colecciones",
            "Trade-up contracts now accept five gloves for one knife": "contratos de mejora, cuchillos, guantes",
            "New rifle model `weapon_rif_zeta`": "armas",
            "The `weapon_rif_zeta` rifle assets are removed": "armas",
            "New trade hold of 10 days": "intercambios",
            "Steam Community Market listings can no longer be edited": "mercado de la comunidad",
        }.items():
            with self.subTest(line):
                verdict = judge("Small update", GAME_FILES, f"Items\n{line}")
                self.assertEqual(verdict and verdict.reasons, [
                    f"Cambios en CS2: {names}", "Tienes skins de CS2", "Visto en los archivos del juego"])
                self.assertEqual(verdict.base, 60)
                self.assertEqual(judge(line, GAME_FILES).reasons, verdict.reasons)

    def test_lo_que_no(self):
        for line in (
            "New convar `net_limit` default 100",
            "New viewmodel animations: default rifle, knife, `weapon_rif_zeta`",
            "Round-end music no longer loops in any music kit",
            "Store tile carousel now shows the newest stickers first",
            'New "Stickers" tab with a badge',
            "Sticker texture fixed on the new gloves",
            "A new case of the crash was fixed",
            "Map files changed: `de_bruma`",
            "New pro team tags and sticker team logos in Pick'Em",
            "New schema class `CStickerPrice`",
            "Dealer strings updated",
            "New icon for stickers",
            "New inventory image for a highlight keychain",
            "Search with rarity and charm filters, and price sort",
            "New prop models: equipment crates",
            "New panorama script `sticker_cycle`",
            "Text only: sticker discount banner",
            "New edge case handled by the parser",
            "Console commands are now case-insensitive",
        ):
            with self.subTest(line):
                self.assertIsNone(judge("Small update", GAME_FILES, f"Items\n{line}"))

    def test_cada_linea_cuenta_por_separado(self):
        for body in ("Sticker capsule\nNew map", "Sticker capsule. New map"):
            with self.subTest(body):
                self.assertIsNone(judge("Small update", GAME_FILES, body))
        for body in ("New map\nNew sticker capsule", "New map · New sticker capsule",
                     "Now cheaper: stickers · New icon"):
            with self.subTest(body):
                self.assertIsNotNone(judge("Small update", GAME_FILES, body))

    def test_el_punto_medio_solo_separa_en_los_archivos_del_juego(self):
        self.assertIsNotNone(judge("Notas", STEAM, "Nuevas · cajas"))
        self.assertIsNone(judge("Notas", GAME_FILES, "New · cases"))

    def test_las_listas_en_ingles_no_valen_para_los_demas(self):
        self.assertIsNone(judge("Notas", STEAM, "Horizonte Case removed"))

    def unannounced(self, body, note=None, minutes=0):
        """Titular y motivo del hallazgo tras compararlo con una nota de Valve de hace dos horas."""
        found = []
        for source, text, ago in ((STEAM, note, 120), (GAME_FILES, body, 120 + minutes), (CRIPTO, "", 120)):
            title = "Un exploit" if source == CRIPTO else "Small update"
            item = NewsItem(id=source, title=title, url="https://example.com", body=text or "",
                            published_at=NOW - timedelta(minutes=ago))
            if verdict := RULES.judge(item, SOURCE[source], RULES.portfolio([], [], False)):
                found.append(Candidate(item, SOURCE[source], verdict, 45))
        kept = keep_unannounced(found)
        self.assertEqual(*([c for c in group if c.source.id != GAME_FILES] for group in (kept, found)))
        return next(((c.item.title, c.verdict.reasons[0]) for c in kept if c.source.id == GAME_FILES), None)

    def test_solo_se_destaca_lo_que_valve_no_menciona(self):
        body = "Stickers are now on sale\nNew sticker capsule\nNew charm\nNew knife finishes"
        note = "Las pegatinas tienen un descuento."
        knives, charm = "New knife finishes", "New charm"
        everything = ("New sticker capsule", "Cambios en CS2: cápsulas, cuchillos, pegatinas")
        for name, text, expected in (
            ("sin nota", None, everything),
            # Una cápsula solo contiene pegatinas
            ("pegatinas", note, (knives, "Cambios en CS2: cuchillos, colgantes")),
            ("y cuchillos", note + " Nuevos cuchillos.", (charm, "Cambios en CS2: colgantes")),
            ("todo", note + " Nuevos cuchillos y colgantes.", None),
            ("sin cambios de mercado", "Un mapa nuevo", everything),
        ):
            with self.subTest(name):
                self.assertEqual(self.unannounced(body, text), expected)

    def test_la_nota_de_otra_version_no_cuenta(self):
        for minutes, kept in ((-90, True), (-89, False), (-5, False), (0, False), (89, False), (90, True)):
            with self.subTest(minutes):
                found = self.unannounced("Stickers are now on sale", "Las pegatinas tienen un descuento", minutes)
                self.assertEqual(found is not None, kept)

    def test_un_hallazgo_largo_se_recorta(self):
        title, _ = self.unannounced("New sticker " + "a" * 400)
        self.assertEqual((len(title), title[-1]), (240, "…"))

    def test_el_titular_siempre_incluye_el_hallazgo(self):
        for length, expected in ((220, "a" * 220 + ". New sticker · Foil"), (221, "New sticker · Foil")):
            with self.subTest(length):
                title, _ = self.unannounced("a" * length + ". New sticker · Foil")
                self.assertEqual(title, expected)


class ReasonTests(unittest.TestCase):
    def test_textos_y_orden(self):
        cases = {case: (title, source, body) for case, source, _, title, body, *_ in CASES}
        skins, official = "Tienes skins de CS2", "Fuente oficial"
        for case, reasons in {
            "C07": ["Tipos, inflación, empleo y deuda", official],
            "C10": ["Movimiento de mercado", "En tu cartera: NBC", "Puntúa menos: opinión o pronóstico"],
            "C16": ["Seguridad y solvencia", "En tu cartera: FARO"],
            "C23": ["Geopolítica con efecto económico"],
            "C24": ["Movimiento brusco de mercado"],
            "C48": ["Regulación, impuestos y presupuestos"],
            "C49": ["Cambios en la red o riesgo técnico"],
            "C61": ["Cambios en CS2: contratos de mejora, cuchillos, guantes", skins, official],
            "C62": ["Cambios en CS2: cápsulas, pegatinas", skins, official],
            "C63": ["Cambios en CS2: cajas, paquete semanal", skins, official],
            "C72": ["Cambios en CS2: colecciones, guantes", skins],
        }.items():
            with self.subTest(case):
                self.assertEqual(judge(*cases[case]).reasons, reasons)

    def test_como_mucho_tres_nombres(self):
        coins = [*OWNED, ("bitcoin", "BTC"), ("solana", "SOL")]
        verdict = judge("Robo de Nebulacoin, Altura y BTC", coins=coins)
        self.assertEqual(verdict.reasons[1], "En tu cartera: NBC, ALTA, BTC")
        verdict = judge("Robo de Solana, Nebulacoin, BTC, Altura y Faro", coins=coins)
        self.assertEqual(verdict.reasons[1], "En tu cartera: NBC, FARO, ALTA y 2 más")
        verdict = judge("Robo de Nebulacoin, BTC, Altura y Faro", coins=[*coins, ("otra-clave", "BTC")])
        self.assertEqual(verdict.reasons[1], "En tu cartera: NBC, FARO, ALTA y 1 más")
        verdict = judge("Notas", STEAM, "Nuevas pegatinas, guantes y cajas. Hay un límite de llaves.")
        self.assertEqual(verdict.reasons[0], "Cambios en CS2: cajas, guantes, pegatinas")

    def test_solo_objetos_de_las_frases_validas(self):
        verdict = judge("Notas", STEAM, "Los cuchillos brillan. Nuevas llaves. Nueva animación de los guantes.")
        self.assertEqual(verdict.reasons[0], "Cambios en CS2: llaves")


class FeaturedTests(unittest.TestCase):
    def candidate(self, id, score, source=CRIPTO, event="seguridad", minutes=0):
        item = NewsItem(id=id, title="Titular", url=f"https://example.com/{id}",
                        published_at=NOW - timedelta(minutes=minutes))
        return Candidate(item, SOURCE[source], Verdict(event, score, []), score)

    def pick(self, candidates):
        return [(level, c.item.id) for level, c in pick_featured(candidates)]

    def test_umbrales(self):
        candidates = [self.candidate(str(points), points) for points in (19, 20, 34, 35)]
        self.assertEqual(self.pick(candidates), [("destacada", "35"), ("secundaria", "34"), ("secundaria", "20")])
        self.assertEqual(self.pick([]), [])

    def test_maximo_por_fuente(self):
        candidates = [self.candidate(str(n), 60 - n) for n in range(6)]
        self.assertEqual(self.pick(candidates), [("destacada", "0"), ("destacada", "1"),
                                                 ("secundaria", "2"), ("secundaria", "3"), ("secundaria", "4")])

    def test_maximo_por_tipo_con_mercado_y_brusco_juntos(self):
        events = ["brusco", "mercado"] * 4
        candidates = [self.candidate(str(n), 60 - n, SOURCES[n].id, event) for n, event in enumerate(events)]
        self.assertEqual(self.pick(candidates), [(("destacada" if n < 2 else "secundaria"), str(n)) for n in range(6)])

    def test_maximo_total(self):
        events = [event for event in EVENTS if event != "brusco"]
        candidates = [self.candidate(f"{n:02}", 90 - n, SOURCES[n % 10].id, events[n % 7]) for n in range(50)]
        levels = [level for level, _ in self.pick(candidates)]
        self.assertEqual(levels, ["destacada"] * 6 + ["secundaria"] * 12)

    def test_orden(self):
        """Puntos, fecha más reciente e id, llegue como llegue la lista."""
        candidates = [
            self.candidate("d", 50, "bce", "macro", minutes=9),
            self.candidate("c", 40, "fed", "cs2", minutes=1),
            self.candidate("a", 40, "bit2me", minutes=5),
            self.candidate("b", 40, "dw_economia", "regulacion", minutes=5),
        ]
        expected = [("destacada", id) for id in "dcab"]
        self.assertEqual(self.pick(candidates), expected)
        self.assertEqual(self.pick(candidates[::-1]), expected)


class TermTests(unittest.TestCase):
    def test_cada_termino_se_reconoce(self):
        """Uno con acentos, mayúsculas o mal escrito no coincidiría nunca, y nadie lo notaría."""
        lists = dict(line.split(": ", 1) for line in re.sub(r"\n +", " ", TERMS).strip().splitlines())
        for name, terms in lists.items():
            if name == "SIGLAS":
                continue
            for term in terms.split(" | "):
                near = re.fullmatch(r"(.+) ~(\d) (.+)", term)
                words = [side.split("/") for side in near.group(1, 3)] if near else [[term]]
                gap = " y" * int(near[2]) + " " if near else ""
                examples = [a + gap + b for a in words[0] for b in words[-1]] if near else words[0]
                if near:
                    examples += [b + gap + a for a in words[0] for b in words[-1]]
                for example in examples:
                    with self.subTest(name, term=term, example=example):
                        example = example.replace("*", "xyz")
                        self.assertRegex(example, RULES.terms[name])
                        self.assertRegex(example, r"^[a-z0-9 &._-]+$")

    def test_notacion_no_valida(self):
        for terms in ("uno | dos ~ tres", "uno ~2", "uno ~x dos", "uno ~1 dos ~1 tres", "uno |  | dos", "uno | dos |",
                      "uno/ ~1 dos"):
            with self.subTest(terms), self.assertRaises(ValueError):
                Rules(f"{TERMS}NUEVA: {terms}\n")

    def test_todos_los_objetos_de_cs2_tienen_nombre(self):
        for name, source, change in (("CS2", STEAM, "Se retira:"), ("ARCHIVOS", GAME_FILES, "Removed:")):
            objects = re.search(rf"^{name}_OBJETO: (.+(?:\n +.+)*)", TERMS, re.M)[1]
            for term in re.split(r"\s*\|\s*", objects):
                with self.subTest(name, term=term):
                    verdict = judge("Notas", source, f"{change} {term.replace('*', '')}")
                    self.assertIsNotNone(verdict)
                    self.assertIn(verdict.reasons[0].removeprefix("Cambios en CS2: ").split(", ")[0], CS2_NAMES)
