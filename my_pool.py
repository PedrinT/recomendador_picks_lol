"""Sua lista de junglers, guardada em meus_campeoes.txt (um campeão por linha)."""
from config import BASE_DIR

POOL_PATH = BASE_DIR / "meus_campeoes.txt"

HEADER = """# Sua lista de junglers. Um campeão por linha; a ordem não importa:
# a cada partida o programa ordena do melhor pro pior para aquele draft.
# Linhas começando com # são ignoradas.
"""


def load_pool_names() -> list[str]:
    """Lê a lista. Aceita o formato antigo com rotas: usa só a parte [jg]."""
    if not POOL_PATH.exists():
        return []
    names, section = [], None
    for raw in POOL_PATH.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip().lower()
            continue
        if section in (None, "jg", "jungle", "selva") and line not in names:
            names.append(line)
    return names


def save_pool_names(names: list[str]):
    POOL_PATH.write_text(HEADER + "\n".join(names) + "\n", encoding="utf-8")


def load_pool_ids(champs) -> tuple[list[int], list[str]]:
    """Converte os nomes em IDs. Devolve também os nomes não reconhecidos."""
    ids, unknown = [], []
    for name in load_pool_names():
        cid = champs.find(name)
        if cid is None:
            unknown.append(name)
        elif cid not in ids:
            ids.append(cid)
    return ids, unknown
