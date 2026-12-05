"""Transforma as partidas em contagens para o modelo de jungle.

- papeis: em que rota cada campeão é jogado (todas as partidas; serve para
  deduzir a rota dos inimigos).
- base / contra / com: só do lado de junglers que passam no filtro de main.
"""
import json
from collections import defaultdict

import config
from database import jungle_mains


def _patch_key(p: str):
    return tuple(int(x) for x in p.split(".") if x.isdigit())


def available_patches(conn) -> list[str]:
    rows = conn.execute("SELECT DISTINCT patch FROM partidas").fetchall()
    return sorted((r[0] for r in rows), key=_patch_key)


def build_stats(conn, settings: dict | None = None) -> dict:
    settings = settings or config.profile_settings()
    patches = available_patches(conn)
    if settings.get("patches"):
        patches = patches[-settings["patches"]:]
    if not patches:
        raise RuntimeError("Nenhuma partida no banco. Rode a coleta primeiro.")

    mains = {m["puuid"] for m in jungle_mains(conn, settings)}

    marks = ",".join("?" * len(patches))
    rows = conn.execute(
        f"""SELECT p.match_id, p.time, p.campeao, p.rota, p.vitoria, p.puuid
            FROM participantes p JOIN partidas m ON m.match_id = p.match_id
            WHERE m.patch IN ({marks}) ORDER BY p.match_id""", patches).fetchall()

    matches = defaultdict(list)
    for match_id, team, champ, pos, win, puuid in rows:
        matches[match_id].append((team, champ, pos, win, puuid))

    papeis = defaultdict(int)
    base = defaultdict(lambda: [0, 0])
    contra = defaultdict(lambda: [0, 0])
    com = defaultdict(lambda: [0, 0])
    lados = 0

    for players in matches.values():
        for _, c, pos, _, _ in players:
            papeis[f"{c}|{pos}"] += 1
        for team in (100, 200):
            jg = next((p for p in players if p[0] == team and p[2] == "JUNGLE"), None)
            if jg is None or jg[4] not in mains:
                continue  # jungler deste lado não é main: não entra
            lados += 1
            _, c, _, win, _ = jg
            base[str(c)][0] += 1
            base[str(c)][1] += win
            for t2, c2, pos2, _, _ in players:
                if t2 == team and pos2 == "JUNGLE":
                    continue
                table = com if t2 == team else contra
                k = f"{c}|{c2}|{pos2}"
                table[k][0] += 1
                table[k][1] += win

    return {
        "perfil": settings["perfil"],
        "partidas": len(matches),
        "lados_validos": lados,
        "junglers": len(mains),
        "patches": patches,
        "ajustes": settings,
        "papeis": dict(papeis),
        "base": dict(base),
        "contra": dict(contra),
        "com": dict(com),
    }


def save_stats(stats: dict, path=None):
    path = path or config.stats_path(stats.get("perfil", "alto"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(stats), encoding="utf-8")


def load_stats(perfil: str = "alto", path=None) -> dict:
    path = path or config.stats_path(perfil)
    if not path.exists() and perfil == "alto" and config.LEGACY_STATS_PATH.exists():
        path = config.LEGACY_STATS_PATH   # estatísticas da versão antiga contam como elo alto
    if not path.exists():
        nome = config.PROFILES[perfil]["nome"]
        raise FileNotFoundError(f"Estatísticas de {nome} não encontradas. "
                                "Colete partidas e calcule as estatísticas.")
    return json.loads(path.read_text(encoding="utf-8"))
