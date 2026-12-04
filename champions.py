"""Nomes, classes e ícones dos campeões (Data Dragon), com cache local."""
import json
import unicodedata
from concurrent.futures import ThreadPoolExecutor

import requests

from config import CHAMPS_CACHE, DATA_DIR

DDRAGON = "https://ddragon.leagueoflegends.com"
ICON_DIR = DATA_DIR / "icones"

# classes do Data Dragon -> nome em português
CLASSES = {
    "Fighter": "Lutador",
    "Tank": "Tanque",
    "Mage": "Mago",
    "Assassin": "Assassino",
    "Marksman": "Atirador",
    "Support": "Suporte",
}


def _normalize(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return "".join(ch for ch in s.lower() if ch.isalnum())


class Champions:
    def __init__(self, names: dict[int, str], ids: dict[int, str] | None = None,
                 tags: dict[int, list[str]] | None = None, version: str | None = None):
        self.names = names
        self.ids = ids or {}          # 103 -> "Ahri" (nome usado nas URLs)
        self.tags = tags or {}        # 103 -> ["Mage", "Assassin"]
        self.version = version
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

    def classes(self, champ_id: int) -> list[str]:
        return [CLASSES.get(t, t) for t in self.tags.get(champ_id, [])]

    # ---------- ícones ----------
    def icon_path(self, champ_id: int):
        return ICON_DIR / f"{champ_id}.png"

    def icon_url(self, champ_id: int) -> str | None:
        if not self.version or champ_id not in self.ids:
            return None
        return f"{DDRAGON}/cdn/{self.version}/img/champion/{self.ids[champ_id]}.png"

    def download_icons(self, on_each=None, workers: int = 8):
        """Baixa os ícones que faltam. on_each(champ_id) é chamado a cada ícone pronto."""
        ICON_DIR.mkdir(parents=True, exist_ok=True)
        missing = [c for c in self.names if not self.icon_path(c).exists() and self.icon_url(c)]

        def fetch(cid):
            try:
                r = requests.get(self.icon_url(cid), timeout=15)
                if r.status_code == 200:
                    tmp = self.icon_path(cid).with_suffix(".tmp")
                    tmp.write_bytes(r.content)
                    tmp.replace(self.icon_path(cid))
                    if on_each:
                        on_each(cid)
            except requests.RequestException:
                pass

        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(fetch, missing))


def _from_cache(cached: dict) -> Champions:
    conv = lambda d: {int(k): v for k, v in d.items()}
    return Champions(conv(cached["names"]), conv(cached.get("ids", {})),
                     conv(cached.get("tags", {})), cached.get("version"))


def load_champions(lang: str = "pt_BR", refresh: bool = False) -> Champions:
    cached = None
    if CHAMPS_CACHE.exists():
        try:
            cached = json.loads(CHAMPS_CACHE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cached = None
    try:
        version = requests.get(f"{DDRAGON}/api/versions.json", timeout=10).json()[0]
        if cached and cached.get("version") == version and "tags" in cached and not refresh:
            return _from_cache(cached)
        data = requests.get(f"{DDRAGON}/cdn/{version}/data/{lang}/champion.json", timeout=15).json()
        champs = data["data"].values()
        names = {int(c["key"]): c["name"] for c in champs}
        ids = {int(c["key"]): c["id"] for c in champs}
        tags = {int(c["key"]): c.get("tags", []) for c in champs}
        CHAMPS_CACHE.parent.mkdir(parents=True, exist_ok=True)
        CHAMPS_CACHE.write_text(json.dumps({"version": version, "names": names, "ids": ids, "tags": tags},
                                           ensure_ascii=False), encoding="utf-8")
        return Champions(names, ids, tags, version)
    except (requests.RequestException, ValueError, KeyError):
        if cached:
            return _from_cache(cached)
        print("Aviso: não foi possível baixar os nomes dos campeões; mostrando IDs.")
        return Champions({})
