"""Configurações gerais do recomendador."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "dados"
DB_PATH = DATA_DIR / "partidas.db"
STATS_PATH = DATA_DIR / "estatisticas.json"
CHAMPS_CACHE = DATA_DIR / "campeoes.json"

# Servidor: br1 = Brasil. A rota regional do Brasil para a match-v5 é "americas".
PLATFORM = os.getenv("RIOT_PLATFORM", "br1")
REGION = os.getenv("RIOT_REGION", "americas")
QUEUE_SOLO_DUO = 420

POSITIONS = ["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"]
POSITION_NAMES = {
    "TOP": "Topo",
    "JUNGLE": "Selva",
    "MIDDLE": "Meio",
    "BOTTOM": "Atirador",
    "UTILITY": "Suporte",
}

# ---------------- Parâmetros do modelo ----------------
# Suavização: quantas partidas "imaginárias" na média são somadas antes
# de confiar no número real. Valores maiores = mais conservador.
K_BASE = 100     # winrate geral do campeão na rota
K_PAIR = 60      # confrontos e sinergias (amostras bem menores)

# Peso de cada parte da nota
W_LANE = 1.0     # confronto direto contra o adversário de rota
W_ENEMY = 0.5    # confronto contra cada um dos outros inimigos
W_ALLY = 0.5     # sinergia com cada aliado

# Um campeão só é sugerido numa rota se for jogado de verdade nela
MIN_GAMES = 30
MIN_PICK_SHARE = 0.004  # 0,4% das partidas daquela rota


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
