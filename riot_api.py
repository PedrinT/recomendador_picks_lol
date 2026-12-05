"""Cliente simples da API oficial da Riot com controle de limite de requisições."""
import time
from collections import deque

import requests


class RiotAPIError(Exception):
    pass


class RateLimiter:
    """Respeita os limites da chave de desenvolvimento: 20 req/1s e 100 req/2min."""

    def __init__(self, limits=((20, 1.0), (100, 120.0))):
        self.limits = limits
        self.calls: deque[float] = deque()

    def wait(self):
        max_window = max(w for _, w in self.limits)
        while True:
            now = time.monotonic()
            while self.calls and now - self.calls[0] > max_window:
                self.calls.popleft()
            sleep_for = 0.0
            for n, window in self.limits:
                recent = [t for t in self.calls if now - t < window]
                if len(recent) >= n:
                    # espera até a chamada mais antiga que estoura o limite sair da janela
                    sleep_for = max(sleep_for, window - (now - recent[-n]) + 0.05)
            if sleep_for <= 0:
                self.calls.append(now)
                return
            time.sleep(sleep_for)


class RiotClient:
    def __init__(self, api_key: str, platform: str = "br1", region: str = "americas",
                 limiter: RateLimiter | None = None):
        self.platform = platform
        self.region = region
        self.limiter = limiter or RateLimiter()
        self.session = requests.Session()
        self.session.headers["X-Riot-Token"] = api_key

    def _get(self, url: str, params: dict | None = None):
        for attempt in range(6):
            self.limiter.wait()
            try:
                r = self.session.get(url, params=params, timeout=20)
            except requests.RequestException:
                time.sleep(2 ** attempt)
                continue
            if r.status_code == 200:
                return r.json()
            if r.status_code == 404:
                return None
            if r.status_code == 429:
                wait = int(r.headers.get("Retry-After", "10"))
                print(f"  limite da API atingido, esperando {wait}s...")
                time.sleep(wait)
                continue
            if r.status_code in (500, 502, 503, 504):
                time.sleep(2 ** attempt)
                continue
            if r.status_code in (401, 403):
                raise RiotAPIError(
                    f"Chave recusada (status {r.status_code}). A chave de desenvolvimento "
                    "expira a cada 24h: gere uma nova em developer.riotgames.com e "
                    "atualize o arquivo .env."
                )
            raise RiotAPIError(f"Erro {r.status_code}: {r.text[:200]}")
        raise RiotAPIError(f"Falhas seguidas ao acessar {url}")

    # ---------- endpoints ----------
    def league_entries(self, tier: str, queue: str = "RANKED_SOLO_5x5") -> list[dict]:
        """tier: 'challenger', 'grandmaster' ou 'master'."""
        url = f"https://{self.platform}.api.riotgames.com/lol/league/v4/{tier}leagues/by-queue/{queue}"
        data = self._get(url)
        return data.get("entries", []) if data else []

    def league_division(self, tier: str, division: str, page: int = 1,
                        queue: str = "RANKED_SOLO_5x5") -> list[dict]:
        """Jogadores de uma divisão (ex.: DIAMOND, II), uma página (~205) por chamada."""
        url = f"https://{self.platform}.api.riotgames.com/lol/league/v4/entries/{queue}/{tier.upper()}/{division}"
        return self._get(url, {"page": page}) or []

    def puuid_from_summoner_id(self, summoner_id: str) -> str | None:
        url = f"https://{self.platform}.api.riotgames.com/lol/summoner/v4/summoners/{summoner_id}"
        data = self._get(url)
        return data.get("puuid") if data else None

    def match_ids(self, puuid: str, count: int = 20, start: int = 0, queue: int = 420,
                  start_time: int | None = None) -> list[str]:
        """IDs das partidas ranqueadas mais recentes (máx. 100 por chamada)."""
        url = f"https://{self.region}.api.riotgames.com/lol/match/v5/matches/by-puuid/{puuid}/ids"
        params = {"queue": queue, "type": "ranked", "start": start, "count": min(count, 100)}
        if start_time:
            params["startTime"] = int(start_time)
        return self._get(url, params) or []

    def match(self, match_id: str) -> dict | None:
        url = f"https://{self.region}.api.riotgames.com/lol/match/v5/matches/{match_id}"
        return self._get(url)
