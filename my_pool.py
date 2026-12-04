"""Sua lista de campeões por rota, guardada em meus_campeoes.txt.

O arquivo pode ser editado à mão (um campeão por linha, abaixo da rota)
ou pelos comandos `python main.py lista ...`.
"""
from config import BASE_DIR, POSITIONS

POOL_PATH = BASE_DIR / "meus_campeoes.txt"

SECTION_NAMES = {"TOP": "top", "JUNGLE": "jg", "MIDDLE": "mid", "BOTTOM": "adc", "UTILITY": "sup"}
SECTION_ALIASES = {
    "top": "TOP", "topo": "TOP",
    "jg": "JUNGLE", "jungle": "JUNGLE", "selva": "JUNGLE",
    "mid": "MIDDLE", "meio": "MIDDLE",
    "adc": "BOTTOM", "bot": "BOTTOM", "atirador": "BOTTOM",
    "sup": "UTILITY", "suporte": "UTILITY",
}

HEADER = """# Seus campeões por rota.
# Coloque um campeão por linha abaixo da rota. A ordem não importa:
# a cada partida o programa ordena do melhor pro pior para aquele draft.
# Linhas começando com # são ignoradas.
"""


def load_pool_names() -> dict[str, list[str]]:
    pool = {p: [] for p in POSITIONS}
    if not POOL_PATH.exists():
        return pool
    current = None
    for raw in POOL_PATH.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            current = SECTION_ALIASES.get(line[1:-1].strip().lower())
            continue
        if current and line not in pool[current]:
            pool[current].append(line)
    return pool


def save_pool_names(pool: dict[str, list[str]]):
    lines = [HEADER]
    for pos in POSITIONS:
        lines.append(f"[{SECTION_NAMES[pos]}]")
        lines.extend(pool.get(pos, []))
        lines.append("")
    POOL_PATH.write_text("\n".join(lines), encoding="utf-8")


def load_pool_ids(champs) -> tuple[dict[str, list[int]], list[str]]:
    """Converte os nomes em IDs. Devolve também os nomes não reconhecidos."""
    ids, unknown = {p: [] for p in POSITIONS}, []
    for pos, names in load_pool_names().items():
        for name in names:
            cid = champs.find(name)
            if cid is None:
                unknown.append(name)
            elif cid not in ids[pos]:
                ids[pos].append(cid)
    return ids, unknown
