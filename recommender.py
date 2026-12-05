"""O modelo de recomendação de jungle: dá uma nota para cada jungler disponível.

nota = (winrate do campeão na jungle - 50%)
     + 1,0  x vantagem contra o jungler inimigo
     + peso x vantagem contra cada outro inimigo (mid pesa mais, depois top, bot e suporte)
     + peso x sinergia com cada aliado (mid e suporte pesam mais)

Cada "vantagem" é o winrate suavizado do campeão naquela situação menos o
winrate base dele. Somando 50% à nota, temos um winrate estimado.

Nota blind (quando o jungler inimigo ainda não foi escolhido):
    70% x winrate contra o jungler inimigo "médio" (ponderado pela popularidade)
  + 30% x winrate contra o melhor counter popular
Ela substitui o winrate base enquanto não há jungler inimigo no draft.
Os dados vêm só de junglers mains do perfil (elo alto ou médio) que passam no filtro.
"""
import math
from dataclasses import dataclass, field
from itertools import permutations

import config
from config import POSITIONS

ROTA = "JUNGLE"


@dataclass
class Draft:
    aliados: list[tuple[int, str | None]] = field(default_factory=list)  # (campeão, rota ou None)
    inimigos: list[int] = field(default_factory=list)
    banidos: set[int] = field(default_factory=set)
    lista: list[int] | None = None              # sua lista (None = todos os junglers)
    minha_rota: str | None = None               # rota que o cliente deu para você


@dataclass
class Blind:
    nota: float                      # winrate estimado escolhendo às cegas
    media: float                     # winrate contra o jungler inimigo "médio"
    counters: list[tuple[int, float, int]]  # (inimigo, winrate contra ele, jogos), do pior pro melhor


@dataclass
class Recomendacao:
    campeao: int
    nota: float
    partes: dict[str, float]
    jogos: int
    detalhes: list[str]
    blind: bool = False              # True quando a nota usou o modo blind

    @property
    def winrate_estimado(self) -> float:
        return 0.5 + self.nota


class Recommender:
    def __init__(self, stats: dict, cfg=config):
        self.cfg = cfg
        self.info = {k: stats.get(k) for k in ("perfil", "partidas", "lados_validos", "junglers", "patches")}
        self.papeis = {}
        for k, g in stats["papeis"].items():
            c, pos = k.split("|")
            self.papeis[(int(c), pos)] = g
        self.role_games = {p: 0 for p in POSITIONS}
        for (c, pos), g in self.papeis.items():
            self.role_games[pos] += g
        self.base = {int(k): tuple(v) for k, v in stats["base"].items()}
        self.contra = {self._k3(k): tuple(v) for k, v in stats["contra"].items()}
        self.com = {self._k3(k): tuple(v) for k, v in stats["com"].items()}
        self.jungle_total = sum(g for g, _ in self.base.values())
        self._blind_cache: dict[int, Blind] = {}

    @staticmethod
    def _k3(key: str):
        a, b, pos = key.split("|")
        return int(a), int(b), pos

    # ---------- estatísticas ----------
    def games(self, c) -> int:
        """Partidas do campeão na jungle (só de junglers mains)."""
        return self.base.get(c, (0, 0))[0]

    def jungle_share(self, c) -> float:
        return self.games(c) / self.jungle_total if self.jungle_total else 0.0

    def is_jungler(self, c) -> bool:
        return self.games(c) >= self.cfg.MIN_GAMES and self.jungle_share(c) >= self.cfg.MIN_PICK_SHARE

    def base_wr(self, c) -> float:
        g, w = self.base.get(c, (0, 0))
        return (w + self.cfg.K_BASE * 0.5) / (g + self.cfg.K_BASE)

    def pick_share(self, c, pos) -> float:
        total = self.role_games.get(pos, 0)
        return self.papeis.get((c, pos), 0) / total if total else 0.0

    def _delta(self, table, c, other, pos) -> tuple[float, int]:
        prior = self.base_wr(c)
        g, w = table.get((c, other, pos), (0, 0))
        smoothed = (w + self.cfg.K_PAIR * prior) / (g + self.cfg.K_PAIR)
        return smoothed - prior, g

    # ---------- nota blind ----------
    def popular_junglers(self) -> list[int]:
        return [c for c in self.base if self.jungle_share(c) >= self.cfg.BLIND_MIN_PRESENCE]

    def blind(self, c) -> Blind:
        """Quão seguro é escolher c antes de ver o jungler inimigo."""
        if c in self._blind_cache:
            return self._blind_cache[c]
        wr_c = self.base_wr(c)
        enemies = [e for e in self.popular_junglers() if e != c]
        if not enemies:
            res = Blind(wr_c, wr_c, [])
        else:
            vs = []
            for e in enemies:
                d, g = self._delta(self.contra, c, e, ROTA)
                vs.append((e, wr_c + d, g, self.jungle_share(e)))
            total = sum(share for *_, share in vs)
            media = sum(wr * share for _, wr, _, share in vs) / total
            # só confrontos com amostra suficiente contam como counter: com poucos jogos,
            # o "pior" entre muitos adversários é quase sempre azar, não counter de verdade
            confiaveis = sorted((x for x in vs if x[2] >= self.cfg.BLIND_MIN_PAIR), key=lambda x: x[1])
            pior = min(confiaveis[0][1], media) if confiaveis else media
            p = self.cfg.BLIND_COUNTER_CHANCE
            res = Blind((1 - p) * media + p * pior, media, [(e, wr, g) for e, wr, g, _ in confiaveis])
        self._blind_cache[c] = res
        return res

    # ---------- rotas ----------
    def infer_roles(self, champs: list[int], positions: list[str]) -> dict[int, str]:
        """Distribuição de rotas mais provável, com base em onde cada campeão é jogado."""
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
            return [c for c in draft.lista if c not in taken]
        return [c for c in self.base if c not in taken and self.is_jungler(c)]

    def unavailable(self, draft: Draft) -> list[int]:
        if not draft.lista:
            return []
        taken = self.taken(draft)
        return [c for c in draft.lista if c in taken]

    def recommend(self, draft: Draft, top: int | None = 10, nome=str) -> list[Recomendacao]:
        ally_roles = {c: p for c, p in draft.aliados if p in POSITIONS and p != ROTA}
        free = [p for p in POSITIONS if p != ROTA and p not in ally_roles.values()]
        unknown = [c for c, p in draft.aliados if p not in POSITIONS or p == ROTA]
        ally_roles.update(self.infer_roles(unknown, free))
        enemy_roles = self.infer_roles(list(draft.inimigos), POSITIONS)
        modo_blind = ROTA not in enemy_roles.values()   # jungler inimigo ainda não escolhido

        results = []
        for c in self.candidates(draft):
            det = []
            if modo_blind:
                b = self.blind(c)
                base = b.nota - 0.5
                if b.counters:
                    e, wr, g = b.counters[0]
                    det.append(f"blind: pior counter popular {nome(e)} ({wr*100:.0f}%)")
            else:
                base = self.base_wr(c) - 0.5
            vs_jg = enemies = allies = 0.0
            for e, epos in enemy_roles.items():
                d, g = self._delta(self.contra, c, e, epos)
                w = self.cfg.W_ENEMY.get(epos, 0.3)
                if epos == ROTA:
                    vs_jg += w * d
                    det.append(f"vs {nome(e)} (jungler) {d*100:+.1f}pp [{g} jogos]")
                else:
                    enemies += w * d
                    if abs(d) >= 0.01:
                        det.append(f"vs {nome(e)} {d*100:+.1f}pp")
            for a, apos in ally_roles.items():
                d, g = self._delta(self.com, c, a, apos)
                allies += self.cfg.W_ALLY.get(apos, 0.35) * d
                if abs(d) >= 0.01:
                    det.append(f"com {nome(a)} {d*100:+.1f}pp")
            parts = {"base": base, "jungler": vs_jg, "inimigos": enemies, "aliados": allies}
            results.append(Recomendacao(c, sum(parts.values()), parts, self.games(c), det, modo_blind))

        results.sort(key=lambda r: r.nota, reverse=True)
        return results if top is None else results[:top]
