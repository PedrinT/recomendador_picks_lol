"""Configurações gerais do recomendador de junglers."""
import json
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "dados"
DB_PATH = DATA_DIR / "jungle.db"
STATS_PATH = DATA_DIR / "estatisticas_jungle.json"
CHAMPS_CACHE = DATA_DIR / "campeoes.json"
SETTINGS_PATH = DATA_DIR / "ajustes.json"

# Servidor: br1 = Brasil. A rota regional do Brasil para a match-v5 é "americas".
PLATFORM = os.getenv("RIOT_PLATFORM", "br1")
REGION = os.getenv("RIOT_REGION", "americas")
QUEUE_SOLO_DUO = 420
TIER_NAMES = {"challenger": "Desafiante", "grandmaster": "Grão-Mestre", "master": "Mestre"}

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
COLLECT_DAYS = 28            # só partidas dos últimos N dias (~2 patches)
MAX_MATCHES_PER_PLAYER = 200 # partidas recentes baixadas por jungler
TRIAGE_MATCHES = 5           # partidas olhadas para saber se o jogador é jungler
TRIAGE_MIN_SHARE = 0.6       # na triagem: 3 de 5 na jungle já segue para a coleta
RECLASSIFY_DAYS = 7          # reconfere a função de cada jogador depois de N dias
RECOLLECT_HOURS = 12         # não volta no mesmo jungler antes disso
MIN_DURATION = 15 * 60       # descarta partidas com menos de 15 minutos

# ---------------- Filtro de jungle main (valores padrão, ajustáveis no app) ----------------
DEFAULT_SETTINGS = {
    "winrate_minimo": 0.54,       # winrate na temporada (soloq)
    "partidas_minimas": 100,      # partidas na temporada para o winrate valer
    "jungle_minimo": 0.70,        # parte das partidas na jungle para ser main
    "jogos_main_minimos": 10,     # partidas analisadas para confirmar que é main
    "patches": 2,                 # usa só os N patches mais recentes (0 = todos)
    "incluir_mestre": False,      # além de Desafiante e Grão-Mestre
}


def tiers(settings: dict) -> list[str]:
    """Elos coletados, do mais alto para o mais baixo."""
    return ["challenger", "grandmaster"] + (["master"] if settings.get("incluir_mestre") else [])


def allowed_elos(settings: dict) -> set[str]:
    return {TIER_NAMES[t] for t in tiers(settings)}

# ---------------- Modelo ----------------
K_BASE = 60      # suavização do winrate geral do campeão na jungle
K_PAIR = 40      # suavização de confrontos e sinergias

# peso do confronto contra cada inimigo, conforme a rota dele
W_ENEMY = {"JUNGLE": 1.0, "MIDDLE": 0.45, "TOP": 0.35, "BOTTOM": 0.3, "UTILITY": 0.3}
# peso da sinergia com cada aliado (mid e suporte são os parceiros de jogada)
W_ALLY = {"MIDDLE": 0.6, "UTILITY": 0.6, "TOP": 0.35, "BOTTOM": 0.35}

# um campeão só é sugerido (sem lista) se for jogado de verdade na jungle
MIN_GAMES = 15
MIN_PICK_SHARE = 0.003


def load_settings() -> dict:
    settings = dict(DEFAULT_SETTINGS)
    if SETTINGS_PATH.exists():
        try:
            settings.update(json.loads(SETTINGS_PATH.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    return settings


def save_settings(settings: dict):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(json.dumps(settings, indent=2), encoding="utf-8")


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
