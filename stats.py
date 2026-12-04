"""Transforma as partidas em contagens: geral, confrontos e sinergias.

As contagens são salvas brutas (jogos, vitórias). A suavização é feita na
hora de recomendar, para dar pra ajustar os parâmetros sem recalcular tudo.
"""
import json
from collections import defaultdict

from config import STATS_PATH


def _patch_key(p: str):
    return tuple(int(x) for x in p.split(".") if x.isdigit())


def available_patches(conn) -> list[str]:
    rows = conn.execute("SELECT DISTINCT patch FROM partidas").fetchall()
    return sorted((r[0] for r in rows), key=_patch_key)


def build_stats(conn, last_patches: int | None = None) -> dict:
    patches = available_patches(conn)
    if last_patches:
        patches = patches[-last_patches:]
    if not patches:
        raise RuntimeError("Nenhuma partida no banco. Rode a coleta primeiro.")

    placeholders = ",".join("?" * len(patches))
    rows = conn.execute(
        f"""SELECT p.match_id, p.time, p.campeao, p.rota, p.vitoria
            FROM participantes p JOIN partidas m ON m.match_id = p.match_id
            WHERE m.patch IN ({placeholders})
            ORDER BY p.match_id""",
        patches,
    ).fetchall()

    matches = defaultdict(list)
    for match_id, team, champ, pos, win in rows:
        matches[match_id].append((team, champ, pos, win))

    base = defaultdict(lambda: [0, 0])
    contra = defaultdict(lambda: [0, 0])
    com = defaultdict(lambda: [0, 0])

    for players in matches.values():
        for team, c, pos, win in players:
            b = base[f"{c}|{pos}"]
            b[0] += 1
            b[1] += win
            for team2, c2, pos2, _ in players:
                if c2 == c and team2 == team:
                    continue
                table = com if team2 == team else contra
                t = table[f"{c}|{pos}|{c2}|{pos2}"]
                t[0] += 1
                t[1] += win

    return {
        "partidas": len(matches),
        "patches": patches,
        "base": dict(base),
        "contra": dict(contra),
        "com": dict(com),
    }


def save_stats(stats: dict, path=STATS_PATH):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(stats), encoding="utf-8")


def load_stats(path=STATS_PATH) -> dict:
    if not path.exists():
        raise FileNotFoundError("Estatísticas não encontradas. Rode: python main.py estatisticas")
    return json.loads(path.read_text(encoding="utf-8"))
