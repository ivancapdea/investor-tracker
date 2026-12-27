"""
Noticias: listas de palabras, pesos y textos de las reglas. Solo datos; se aplican en news_rules.py.

Notación de TERMS, una lista por línea (las líneas con sangría continúan la anterior):
- `|` separa los términos. Se escriben en minúsculas y sin acentos, y solo coinciden palabras completas.
- `*` es cualquier final: «cripto*» vale para «criptomonedas».
- `A ~n B`: A y B en cualquier orden, con hasta n palabras en medio. Solo ahí, `a/b` son alternativas.
Las listas ARCHIVOS_* son como las CS2_*, pero en inglés: las usan los resúmenes de GameTracking-CS2.
"""
from typing import NamedTuple

# BORRAR se quita del titular antes de buscar lo demás. SIGLAS: tickers que también son siglas corrientes
TERMS = """
BORRAR: in addition to decisions setting interest rates | schedule of federal open market committee |
    conduct of monetary policy | mercado* de prediccion* | el fiscal | la fiscal | un fiscal | los fiscales |
    fiscal general | fiscalia* | ha impuesto | han impuesto | robo-advisor* | robo advisor* | oferta* de empleo |
    oferta* publica* de empleo | empleo publico | bolsa* de empleo | bolsa* de trabajo | bolsa* de plastico |
    paro de transport* | paro patronal | paro general | paro nacional | paro cardiaco | guerra de precios |
    medalla* de oro | caja* de municion | coleccion* de medallas | javier solana | sui generis
CRIPTO: cripto* | bitcoin* | btc | ethereum | ether | eth | blockchain | stablecoin* | moneda estable |
    monedas estables | token* | defi | exchange* | wallet* | activos digitales | coinbase | binance | kraken | bybit |
    kucoin | bitget | okx | bitfinex | bitstamp | crypto.com | tether | circle | ledger | trezor | metamask
BANCA: banco | bancos | banca | bancari* | megabanco* | bolsa | bolsas | bursatil* | swift | sistema* de pagos |
    broker*
INVERSION: mercados financieros | mercado de valores | inversor* | inversion | inversiones | fondos de inversion |
    etf | etfs | plusvalia* | ganancias | ahorro | dividendo* | planes de pensiones
COMERCIO: arancel* | exportacion* | importacion* | comercio | guerra comercial | acuerdo* comercial* |
    tregua* comercial* | chip | chips | semiconductor* | tierras raras | petrole* | crudo | gas
SEGURIDAD: hack | hacks | hackea* | hackeo* | hacker* | exploit* | robo | robos | roba | roban | robar* | robad* |
    sustra* | vulnerabilidad* | estafa* | fraude* | ciberataque* | ataque* informatico* | brecha* de seguridad |
    brecha* de datos | ransomware | phishing | quiebra* | insolven* | concurso de acreedores |
    suspende*/congela*/bloquea* ~2 retiradas | pierde* la paridad | pierde* su paridad | deuda* incobrable* |
    cubrir deuda* | cubrir la deuda
MACRO: tipo de interes | tipos de interes |
    sube*/subi*/eleva*/alza/alzas/baja*/recort*/rebaj*/manten*/mantien*/congel*/pausa* ~4 tipos | puntos basicos |
    inflacion* | deflacion | ipc | pce | pib | recesion | desempleo | tasa de paro | nominas no agricolas |
    creacion de empleo | destruccion de empleo | dato de empleo | datos de empleo |
    empleo/paro ~2 sube*/subi*/baja*/cae*/caida*/crec*/aument*/descien*/descen*/repunt* | politica monetaria |
    deuda publica | emision* de deuda | coste de la deuda | tesoro ~4 coloca*/subasta*/emision* | prima de riesgo |
    euribor | rentabilidad*/rendimiento*/interes ~2 bono/bonos | monetary policy | interest rate | interest rates |
    inflation | unemployment | gdp | fomc | federal open market committee
REGULACION: regula | regulan | regular | regulara | regulac* | regulad* | regulator* | regla | reglas | norma |
    normas | normativa* | ley | leyes | decreto* | mica | licencia* | autoriza* | prohib* | restring* | restriccion* |
    veta | vetar* | veto | sancion* | multa* | fiscal | fiscales | fiscalidad | tribut* | grava* | arancel* |
    demanda a | demanda contra | blanqueo | antiblanqueo | sec | cnmv | esma | cftc | amla
REGULACION_GENERAL: impuesto/impuestos/iva/irpf ~4 sube*/subi*/baja*/rebaj*/elev*/elimin*/suprim*/nuevo/nuevos/aprueb*/aprob*/prorrog* |
    reforma* fiscal* | subida* fiscal* | rebaja* fiscal* | deficit publico | techo de gasto | presupuestos generales |
    presupuestos del estado | presupuesto* ~4 gobierno/congreso/senado/parlamento
GEOPOLITICA: guerra* | ataque* | ataca* | bombarde* | misil* | proyectil* | invasion* | bloqueo* | conflicto* |
    golpe de estado | alto el fuego | tregua* | mina/minas ~4 petrolero*/buque*/barco*/naval*/maritim*/ormuz |
    opep/opec ~4 recort*/reduc*/aument*/eleva*/produccion
ECONOMICO: petrole* | crudo | gas | energia | energetic* | opep | opec | ormuz | suez | canal de panama |
    materias primas | bolsa | bolsas | mercados | comercio | comercial* | arancel* | exportacion* | importacion*
BRUSCO: desplom* | dispara* | disparo | hunde* | hundi* | crash | lunes negro | maximo* historico* |
    minimo* historico* | mejor/peor ~0 dia/sesion/semana
MERCADO: sube* | subi* | suba | baja* | cae* | cayo | caida* | cierra* | cerr* | alza | alzas | avanza* | rally |
    minirally | maximo* | minimo* | record | corrig* | correg* | retroced* | descien* | descen* | repunt* | rebot* |
    recuper* | pierde* | perd* | gana | ganan | gano | extiende* ganancias | se acerca a
INDICES: ibex | nasdaq | s&p 500 | dow jones | wall street | eurostoxx | bolsa | bolsas | petroleo | brent | oro |
    mercado cripto | mercado* de criptomonedas | mercado* de criptoactivos | criptomercado* | las criptomonedas |
    las criptos | las altcoins | nikkei | dax | cac 40 | ftse* | euro stoxx | sp500 | sp 500 | hang seng | kospi
ETF_CAMBIO: aprueba* | aprob* | autoriza* | lanza* | rechaza* | salida* | entrada* | flujo* | debuta*
TECNOLOGIA: cuantic* | poscuantic* | postcuantic* | halving* | hard fork* | bifurcacion* | mainnet |
    actualizacion* ~2 red/protocolo | cae/caida*/interrupcion*/parada ~2 red
CS2_OBJETO: caja | cajas | contenedor* | terminal | terminales | capsula* | pegatina* | autografo* | coleccion* |
    acabados | acabado de arma* | aspecto* de arma* | skin | skins | cuchillo* | guantes | colgante* | amuleto* |
    grafiti* | agentes | llave | llaves | souvenir* | paquete* de recuerdo | paquete* regalo | paquete* de regalo |
    paquete* semanal* | armeria | contrato* de mejora | contrato* de intercambio | intercambi* |
    mercado de la comunidad | mercado de steam
CS2_CAMBIO: ya disponible* | ya esta disponible | ya estan disponibles | ya se puede* | ahora se puede* |
    ahora puede* | permit* ~3 intercambi*/cambiar/vender/comprar/anunciar | a la venta |
    disponible* ~1 desde/hasta/hoy/a partir | ultima oportunidad | descuento* | oferta | rebaja* |
    precio*/comision*/tarifa*/probabilidad* ~4 reduc*/reduj*/baja*/sube*/subi*/aument*/fijo/fijos | lanza | lanzan |
    lanzo | lanzamos | lanzar | lanzamiento* | presentamos | publicamos | estren* |
    llega*/vuelve*/regres* ~4 tienda/armeria/mercado | nuevo | nueva | nuevos | nuevas | anad* | se amplia |
    se amplian | se amplio | se ampliaron | ampliacion* | retira* | se quita | se quitan | se quito | se quitaron |
    se quitaran | deja de | dejan de | dejara* de |
    ya no ~2 puede*/podra*/disponible*/vend*/intercambi*/aparec*/incluy*/obtien* | elimina* | sustitu* | reemplaz* |
    limita* | limite* | restriccion* | restring* | prohib* | dias de espera | periodo de espera |
    bloque* ~6 intercambi*/mercado
CS2_AJENO: emplazamiento* | zona | zonas | pared* | muro* | esquina* | suelo | hueco* | saliente* | pixel* |
    colision* | textura* | geometria | visibilidad | granada* | animacion* | sonido* | interfaz | menu | menus |
    icono* | miniatura* | visualizacion | mensaje* de error | como favorit* | renderiza* | sombra* | tunel* | rampa* |
    compatibilidad | corrig* | correg*
ARCHIVOS_OBJETO: sticker* | capsule* | crate* | case | cases | terminal | terminals | collection | collections |
    set_* | armory | xp shop | charm* | keychain* | kc_* | knife | knives | glove* | souvenir* | graffiti* | agents |
    trade up* | trade-up* | tradeup* | trade hold* | trade protect* | tradable | community market | rifle* | pistol* |
    shotgun* | weapon_rif_* | weapon_pist_* | weapon_smg_* | weapon_snip_* | weapon_shot_* | weapon_mach_* |
    weapon_knife_*
ARCHIVOS_CAMBIO: new | adds | added | now | no longer | removes | removed | removal | price* | cost* | discount* |
    on sale | limited | leaving | last chance | return* | replace*
ARCHIVOS_AJENO: convar* | animation* | viewmodel* | texture* | shader* | sound* | music | audio | map | maps | tile* |
    tab | tabs | badge* | button* | menu* | popup* | carousel* | page | pages | banner* | search | filter* | sort* |
    journal* | new icon* | image* | logo* | text only | panorama | editor | prop | props | schema* | class | classes |
    enum* | string* | message* | field* | crash* | bug* | case of | in case | edge case* | corner case* | special case* |
    test case* | case-sensitive | case-insensitive | case sensitive | case insensitive
RESTA_30: patrocinad* | sponsored | publirreportaje | contenido de marca | nota de prensa | guia | guias | consejos |
    lecciones | resumen cripto | resumen semanal | resumen del dia
RESTA_25: opinion | carta abierta | podcast* | podria* | predice* | prediccion | predicciones | pronostic* | augur* |
    previsiones bajistas | previsiones alcistas | precio objetivo | valor justo
RESTA_10: entrevista* | interview
VERBOS: sube | subio | cae | cayo | baja | gana | pierde | repunta | rebota | retrocede | corrige | recupera |
    supera | alcanza | desploma | desplomo | dispara | hunde | hundio | sufre
SIGLAS: SEC ETF ETFS BCE FED IPC PIB PCE UE EU EEUU USA USD EUR IA AI CEO CFO IVA IRPF ONU OTAN FMI OPEP OPA OPV NFT
    CNMV BIS ETC
"""

# Clave de CoinGecko | tickers | nombres. Con `*`, el nombre también es una palabra corriente
COINS = """
bitcoin | BTC | bitcoin
ethereum | ETH | ethereum, ether
ripple | XRP | ripple
binancecoin | BNB | binance coin
solana | SOL | solana
dogecoin | DOGE | dogecoin
tron | TRX | tron
cardano | ADA | cardano
hyperliquid | HYPE | hyperliquid
chainlink | LINK | chainlink
bitcoin-cash | BCH | bitcoin cash
stellar | XLM | stellar*
sui | SUI | sui
avalanche-2 | AVAX | avalanche*
litecoin | LTC | litecoin
the-open-network | TON | toncoin
hedera-hashgraph | HBAR | hedera
shiba-inu | SHIB | shiba inu
polkadot | DOT | polkadot
monero | XMR | monero
zcash | ZEC | zcash
uniswap | UNI | uniswap
aave | AAVE | aave
pepe | PEPE | pepe*
near | NEAR | near*
aptos | APT | aptos*
ondo-finance | ONDO | ondo
internet-computer | ICP | internet computer
ethereum-classic | ETC | ethereum classic
bittensor | TAO | bittensor
algorand | ALGO | algorand
cosmos | ATOM | cosmos*
arbitrum | ARB | arbitrum
optimism | OP | optimism*
polygon-ecosystem-token | POL | polygon
matic-network | MATIC | polygon
render-token | RENDER RNDR | render*
filecoin | FIL | filecoin
sonic-3 | S | sonic*
fantom | FTM | fantom
thorchain | RUNE | thorchain
aster-2 | ASTER | aster*
lido-dao | LDO | lido*
ethena | ENA | ethena
pump-fun | PUMP | pump.fun
jupiter-exchange-solana | JUP | jupiter*
injective-protocol | INJ | injective
worldcoin-wld | WLD | worldcoin
celestia | TIA | celestia
starknet | STRK | starknet
the-graph | GRT | the graph
tezos | XTZ | tezos
vechain | VET | vechain
kaspa | KAS | kaspa
quant-network | QNT | quant*
dash | DASH | dash*
tether | USDT | tether
usd-coin | USDC | usd coin
dai | DAI | dai
"""

MAJOR_COINS = {"bitcoin", "ethereum"}
MAJOR_STABLECOINS = {"tether", "usd-coin", "dai"}


class Event(NamedTuple):
    points: int
    kind: str  # Tipo que ve la página y al que se aplican los cupos
    text: str


# Solo cuenta el de más puntos; si empatan, el primero
EVENTS = {
    "seguridad": Event(50, "seguridad", "Seguridad y solvencia"),
    "macro": Event(50, "macro", "Tipos, inflación, empleo y deuda"),
    "brusco": Event(50, "mercado", "Movimiento brusco de mercado"),
    "regulacion": Event(45, "regulacion", "Regulación, impuestos y presupuestos"),
    "cs2": Event(45, "cs2", "Cambios en CS2"),
    "geopolitica": Event(45, "geopolitica", "Geopolítica con efecto económico"),
    "mercado": Event(25, "mercado", "Movimiento de mercado"),
    "tecnologia": Event(15, "tecnologia", "Cambios en la red o riesgo técnico"),
}
OWNED_POINTS = 15
OFFICIAL_POINTS = 10
# Puntos que resta cada motivo; solo cuenta el mayor
PENALTIES = {
    30: "Puntúa menos: guía, lista o promoción",
    25: "Puntúa menos: opinión o pronóstico",
    10: "Puntúa menos: entrevista",
}
# Etiquetas del canal que restan, en minúsculas y sin acentos
PENALTY_TAGS = {"patrocinado": 30, "nota de prensa": 30, "opinion": 25, "podcasts": 25}
# La puntuación se reduce a la mitad cada 48 horas
HALF_LIFE_HOURS = 48


class Level(NamedTuple):
    name: str
    min_score: int
    max_items: int
    max_per_source: int
    max_per_kind: int


LEVELS = (Level("destacada", 35, 6, 2, 2), Level("secundaria", 20, 12, 3, 4))

# Cómo se nombran los objetos de CS2_OBJETO y ARCHIVOS_OBJETO en el motivo, por orden de importancia
CS2_NAMES = {
    "contratos de mejora": "contrato* | trade up* | trade-up* | tradeup*",
    "intercambios": "intercambi* | trade hold* | trade protect* | tradable",
    "mercado de la comunidad": "mercado* | community market",
    "armas": "rifle* | pistol* | shotgun* | weapon_*",
    "cajas": "caja | cajas | contenedor* | terminal | terminales | crate* | case | cases | terminals",
    "cápsulas": "capsula* | capsule*",
    "colecciones": "coleccion* | collection* | set_*",
    "cuchillos": "cuchillo* | knife | knives",
    "guantes": "guantes | glove*",
    "pegatinas": "pegatina* | autografo* | sticker*",
    "colgantes": "colgante* | amuleto* | charm* | keychain* | kc_*",
    "skins": "skin | skins | acabado* | aspecto*",
    "souvenirs": "souvenir* | paquete* de recuerdo | paquete* de regalo | paquete* regalo",
    "agentes": "agentes | agents",
    "grafitis": "grafiti* | graffiti*",
    "llaves": "llave | llaves",
    "paquete semanal": "paquete* semanal*",
    "armería": "armeria | armory | xp shop",
}
