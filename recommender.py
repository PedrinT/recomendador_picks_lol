"""O modelo de recomendação: dá uma nota para cada campeão disponível.

nota = (winrate base - 50%)
     + W_LANE  * vantagem contra o adversário de rota
     + W_ENEMY * vantagem contra cada outro inimigo
     + W_ALLY  * sinergia com cada aliado

Se você tiver uma lista de campeões para a rota, só eles são ordenados.

Cada "vantagem" é: winrate suavizado do campeão naquela situação menos o
winrate base dele. Somando 50% à nota, temos um winrate estimado.
"""
import math
from dataclasses import dataclass, field
from itertools import permutations

import config
from config import POSITIONS


@dataclass
class Draft:
    rota: str                                   # sua rota (TOP, JUNGLE, MIDDLE, BOTTOM, UTILITY)
    aliados: list[tuple[int, str | None]] = field(default_factory=list)  # (campeão, rota ou None)
    inimigos: list[int] = field(default_factory=list)
    banidos: set[int] = field(default_factory=set)
    lista: list[int] | None = None              # sua lista para a rota (None = todos os campeões)


@dataclass
class Recomendacao:
    campeao: int
    nota: float
    partes: dict[str, float]
    jogos: int
    detalhes: list[str]

    @property
    def winrate_estimado(self) -> float:
        return 0.5 + self.nota


class Recommender:
    def __init__(self, stats: dict, cfg=config):
        self.cfg = cfg
        self.base = {self._k(k): tuple(v) for k, v in stats["base"].items()}
        self.contra = {self._k(k): tuple(v) for k, v in stats["contra"].items()}
        self.com = {self._k(k): tuple(v) for k, v in stats["com"].items()}
        self.role_games = {p: 0 for p in POSITIONS}
        for (c, pos), (g, _) in self.base.items():
            self.role_games[pos] += g

    @staticmethod
    def _k(key: str):
        parts = key.split("|")
        return tuple(int(x) if x.lstrip("-").isdigit() else x for x in parts)

    # ---------- estatísticas suavizadas ----------
    def games(self, c, pos) -> int:
        return self.base.get((c, pos), (0, 0))[0]

    def base_wr(self, c, pos) -> float:
        g, w = self.base.get((c, pos), (0, 0))
        return (w + self.cfg.K_BASE * 0.5) / (g + self.cfg.K_BASE)

    def pick_share(self, c, pos) -> float:
        total = self.role_games.get(pos, 0)
        return self.games(c, pos) / total if total else 0.0

    def _pair_delta(self, table, c, pos, other, other_pos) -> tuple[float, int]:
        prior = self.base_wr(c, pos)
        g, w = table.get((c, pos, other, other_pos), (0, 0))
        smoothed = (w + self.cfg.K_PAIR * prior) / (g + self.cfg.K_PAIR)
        return smoothed - prior, g

    # ---------- descobrir a rota de cada campeão ----------
    def infer_roles(self, champs: list[int], positions: list[str]) -> dict[int, str]:
        """Escolhe a distribuição de rotas mais provável, com base em onde cada campeão é jogado."""
        if not champs:
            return {}
        champs = champs[: len(positions)]
        best, best_score = None, -math.inf
        for perm in permutations(positions, len(champs)):
            score = sum(math.log(self.pick_share(c, p) + 1e-4) for c, p in zip(champs, perm))
            if score > best_score:
                best, best_score = perm, score
        return dict(zip(champs, best))

    # ---------- recomendação ----------
    @staticmethod
    def taken(draft: Draft) -> set[int]:
        return {c for c, _ in draft.aliados} | set(draft.inimigos) | set(draft.banidos)

    def candidates(self, draft: Draft) -> list[int]:
        taken = self.taken(draft)
        if draft.lista:
            # sua lista: todos entram, mesmo com poucos dados (a suavização cuida disso)
            return [c for c in draft.lista if c not in taken]
        out = []
        for (c, pos), (g, _) in self.base.items():
            if pos != draft.rota or c in taken:
                continue
            if g < self.cfg.MIN_GAMES or self.pick_share(c, pos) < self.cfg.MIN_PICK_SHARE:
                continue
            out.append(c)
        return out

    def unavailable(self, draft: Draft) -> list[int]:
        """Campeões da sua lista que foram banidos ou escolhidos por outra pessoa."""
        if not draft.lista:
            return []
        taken = self.taken(draft)
        return [c for c in draft.lista if c in taken]

    def recommend(self, draft: Draft, top: int | None = 10, nome=str) -> list[Recomendacao]:
        if draft.rota not in POSITIONS:
            raise ValueError(f"Rota inválida: {draft.rota}")

        # rotas dos aliados: usa a informada; as que faltam são deduzidas
        ally_roles = {c: p for c, p in draft.aliados if p in POSITIONS}
        free = [p for p in POSITIONS if p != draft.rota and p not in ally_roles.values()]
        unknown = [c for c, p in draft.aliados if p not in POSITIONS]
        ally_roles.update(self.infer_roles(unknown, free))

        # rotas dos inimigos sempre são deduzidas (o cliente não mostra)
        enemy_roles = self.infer_roles(list(draft.inimigos), POSITIONS)

        results = []
        for c in self.candidates(draft):
            base = self.base_wr(c, draft.rota) - 0.5
            lane = enemies = allies = 0.0
            det = []
            for e, epos in enemy_roles.items():
                d, g = self._pair_delta(self.contra, c, draft.rota, e, epos)
                if epos == draft.rota:
                    lane += self.cfg.W_LANE * d
                    det.append(f"vs {nome(e)} (rota) {d*100:+.1f}pp [{g} jogos]")
                else:
                    enemies += self.cfg.W_ENEMY * d
                    if abs(d) >= 0.01:
                        det.append(f"vs {nome(e)} {d*100:+.1f}pp")
            for a, apos in ally_roles.items():
                d, g = self._pair_delta(self.com, c, draft.rota, a, apos)
                allies += self.cfg.W_ALLY * d
                if abs(d) >= 0.01:
                    det.append(f"com {nome(a)} {d*100:+.1f}pp")

            parts = {"base": base, "rota": lane, "inimigos": enemies, "aliados": allies}
            results.append(Recomendacao(c, sum(parts.values()), parts,
                                        self.games(c, draft.rota), det))

        results.sort(key=lambda r: r.nota, reverse=True)
        return results if top is None else results[:top]
