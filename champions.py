"""Nomes dos campeões (Data Dragon), com cache local."""
import json
import unicodedata

import requests

from config import CHAMPS_CACHE

DDRAGON = "https://ddragon.leagueoflegends.com"


def _normalize(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return "".join(ch for ch in s.lower() if ch.isalnum())


class Champions:
    def __init__(self, names: dict[int, str]):
        self.names = names
        self.by_norm = {_normalize(n): i for i, n in names.items()}

    def name(self, champ_id: int) -> str:
        return self.names.get(champ_id, f"#{champ_id}")

    def find(self, text: str) -> int | None:
        text = text.strip()
        if text.isdigit():
            return int(text)
        norm = _normalize(text)
        if norm in self.by_norm:
            return self.by_norm[norm]
        matches = [i for n, i in self.by_norm.items() if n.startswith(norm)]
        return matches[0] if len(matches) == 1 else None


def load_champions(lang: str = "pt_BR", refresh: bool = False) -> Champions:
    cached = None
    if CHAMPS_CACHE.exists():
        cached = json.loads(CHAMPS_CACHE.read_text(encoding="utf-8"))
    try:
        version = requests.get(f"{DDRAGON}/api/versions.json", timeout=10).json()[0]
        if cached and cached.get("version") == version and not refresh:
            return Champions({int(k): v for k, v in cached["names"].items()})
        data = requests.get(f"{DDRAGON}/cdn/{version}/data/{lang}/champion.json", timeout=15).json()
        names = {int(c["key"]): c["name"] for c in data["data"].values()}
        CHAMPS_CACHE.parent.mkdir(parents=True, exist_ok=True)
        CHAMPS_CACHE.write_text(json.dumps({"version": version, "names": names}, ensure_ascii=False),
                                encoding="utf-8")
        return Champions(names)
    except requests.RequestException:
        if cached:
            return Champions({int(k): v for k, v in cached["names"].items()})
        print("Aviso: não foi possível baixar os nomes dos campeões; mostrando IDs.")
        return Champions({})
