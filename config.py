"""Configurações gerais do recomendador de junglers."""
import json
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "dados"
DB_PATH = DATA_DIR / "jungle.db"
LEGACY_STATS_PATH = DATA_DIR / "estatisticas_jungle.json"   # versão antiga (só elo alto)
CHAMPS_CACHE = DATA_DIR / "campeoes.json"
SETTINGS_PATH = DATA_DIR / "ajustes.json"

# Servidor: br1 = Brasil. A rota regional do Brasil para a match-v5 é "americas".
PLATFORM = os.getenv("RIOT_PLATFORM", "br1")
REGION = os.getenv("RIOT_REGION", "americas")
QUEUE_SOLO_DUO = 420
TIER_NAMES = {"challenger": "Desafiante", "grandmaster": "Grão-Mestre", "master": "Mestre",
              "diamond": "Diamante", "emerald": "Esmeralda"}
APEX_TIERS = ["challenger", "grandmaster", "master"]
DIVISIONS = ["I", "II", "III", "IV"]

POSITIONS = ["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"]
POSITION_NAMES = {
    "TOP": "Topo",
    "JUNGLE": "Selva",
    "MIDDLE": "Meio",
    "BOTTOM": "Atirador",
    "UTILITY": "Suporte",
}
SMITE_ID = 11

# ---------------- Coleta ----------------
PATCH_DAYS = 14              # duração aproximada de um patch
MAX_PATCHES = 5              # até quantos patches para trás dá para ir
TRIAGE_MATCHES = 5           # partidas olhadas para saber se o jogador é jungler
TRIAGE_MIN_SHARE = 0.6       # na triagem: 3 de 5 na jungle já segue para a coleta
RECLASSIFY_DAYS = 7          # reconfere a função de cada jogador depois de N dias
RECOLLECT_HOURS = 12         # não volta no mesmo jungler antes disso
MIN_DURATION = 15 * 60       # descarta partidas com menos de 15 minutos

# ---------------- Perfis de análise ----------------
# Cada perfil tem sua coleta, seu filtro e suas estatísticas.
PROFILES = {
    "alto": {"nome": "Elo alto", "elos": "Desafiante e Grão-Mestre (+ Mestre, opcional)"},
    "medio": {"nome": "Elo médio", "elos": "Esmeralda IV até Diamante I"},
}

_COMMON = {
    "winrate_minimo": 0.54,       # winrate na temporada (soloq)
    "partidas_minimas": 100,      # partidas na temporada para o winrate valer
    "jungle_minimo": 0.70,        # parte das partidas na jungle para ser main
    "jogos_main_minimos": 10,     # partidas analisadas para confirmar que é main
    "patches": 2,                 # usa só os N patches mais recentes (0 = todos)
}
DEFAULT_PROFILE_SETTINGS = {
    "alto": {**_COMMON, "incluir_mestre": False},
    # no elo médio a lista de cada divisão é paginada (~205 jogadores por página)
    "medio": {**_COMMON, "paginas_por_divisao": 2},
}


def league_sources(ps: dict) -> list[tuple[str, str | None]]:
    """(elo, divisão) das listas de liga do perfil, do mais alto para o mais baixo."""
    if ps["perfil"] == "alto":
        tiers = ["challenger", "grandmaster"] + (["master"] if ps.get("incluir_mestre") else [])
        return [(t, None) for t in tiers]
    return [(t, d) for t in ("diamond", "emerald") for d in DIVISIONS]


def elo_name(tier: str, division: str | None) -> str:
    name = TIER_NAMES.get(tier, tier)
    return name if tier in APEX_TIERS or not division else f"{name} {division}"


def allowed_elos(ps: dict) -> set[str]:
    return {elo_name(t, d) for t, d in league_sources(ps)}


def elo_score(tier: str, division: str | None, lp: int) -> int:
    """Número para ordenar jogadores do mais alto para o mais baixo."""
    if tier in APEX_TIERS:
        return 8000 + (lp or 0)
    base = {"diamond": 7000, "emerald": 6000}.get(tier, 0)
    return base + (3 - DIVISIONS.index(division)) * 100 + (lp or 0) if division in DIVISIONS else base


def patches_window(ps: dict) -> int:
    """Quantos patches para trás a coleta busca (0 = "Todos" vira o máximo)."""
    n = int(ps.get("patches") or 0)
    return MAX_PATCHES if n <= 0 else min(n, MAX_PATCHES)


def collect_days(ps: dict) -> int:
    """Janela de dias da coleta: cobre os patches escolhidos com uma semana de folga."""
    return patches_window(ps) * PATCH_DAYS + 7


def max_matches_per_player(ps: dict) -> int:
    """Partidas baixadas por jungler: 100 por patch, até 500."""
    return min(100 * patches_window(ps), 500)


def stats_path(perfil: str) -> Path:
    return DATA_DIR / f"estatisticas_{perfil}.json"


# ---------------- Modelo ----------------
K_BASE = 60      # suavização do winrate geral do campeão na jungle
K_PAIR = 40      # suavização de confrontos e sinergias

# peso do confronto contra cada inimigo, conforme a rota dele
W_ENEMY = {"JUNGLE": 1.0, "MIDDLE": 0.45, "TOP": 0.35, "BOTTOM": 0.3, "UTILITY": 0.3}
# peso da sinergia com cada aliado (mid e suporte são os parceiros de jogada)
W_ALLY = {"MIDDLE": 0.6, "UTILITY": 0.6, "TOP": 0.35, "BOTTOM": 0.35}

# nota blind: quão seguro é escolher o campeão antes de ver o jungler inimigo
BLIND_COUNTER_CHANCE = 0.30   # chance de o inimigo pegar o melhor counter
BLIND_MIN_PRESENCE = 0.02     # junglers inimigos considerados "populares" (2% dos jogos)
BLIND_MIN_PAIR = 20           # partidas mínimas no confronto para ele contar como counter

# um campeão só é sugerido (sem lista) se for jogado de verdade na jungle
MIN_GAMES = 15
MIN_PICK_SHARE = 0.003


def load_settings() -> dict:
    """Ajustes completos: {"perfil": ativo, "alto": {...}, "medio": {...}}."""
    full = {"perfil": "alto", **{k: dict(v) for k, v in DEFAULT_PROFILE_SETTINGS.items()}}
    if SETTINGS_PATH.exists():
        try:
            saved = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = {}
        if "alto" not in saved and "medio" not in saved:
            # formato antigo (um perfil só): vira o perfil de elo alto
            full["alto"].update({k: v for k, v in saved.items() if k in full["alto"]})
        else:
            for k in PROFILES:
                full[k].update(saved.get(k, {}))
            if saved.get("perfil") in PROFILES:
                full["perfil"] = saved["perfil"]
    return full


def profile_settings(full: dict | None = None, perfil: str | None = None) -> dict:
    """Ajustes de um perfil (o ativo, se não informado), já com a chave "perfil"."""
    full = full or load_settings()
    perfil = perfil or full["perfil"]
    return {**full[perfil], "perfil": perfil}


def save_settings(full: dict):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(json.dumps(full, indent=2), encoding="utf-8")


def load_api_key() -> str | None:
    """Lê a chave da variável RIOT_API_KEY ou do arquivo .env na pasta do projeto."""
    key = os.getenv("RIOT_API_KEY")
    if key:
        return key.strip()
    env_file = BASE_DIR / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("RIOT_API_KEY="):
                value = line.split("=", 1)[1].strip().strip('"').strip("'")
                return value or None
    return None
