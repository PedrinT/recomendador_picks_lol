"""Leitura da seleção de campeões pela API local do cliente do LoL (LCU)."""
import re
from pathlib import Path

import requests
import urllib3

from recommender import Draft

# O cliente usa um certificado autoassinado em 127.0.0.1; o aviso é esperado.
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

LOCKFILE_PATHS = [
    Path(r"C:\Riot Games\League of Legends\lockfile"),
    Path(r"D:\Riot Games\League of Legends\lockfile"),
    Path("/Applications/League of Legends.app/Contents/LoL/lockfile"),
]

LCU_POSITIONS = {"top": "TOP", "jungle": "JUNGLE", "middle": "MIDDLE",
                 "bottom": "BOTTOM", "utility": "UTILITY"}


def find_credentials() -> tuple[int, str] | None:
    """Acha porta e senha do cliente: primeiro pelo processo, depois pelo lockfile."""
    try:
        import psutil
        for proc in psutil.process_iter(["name", "cmdline"]):
            if (proc.info["name"] or "").lower().startswith("leagueclientux"):
                cmd = " ".join(proc.info["cmdline"] or [])
                port = re.search(r"--app-port=(\d+)", cmd)
                token = re.search(r"--remoting-auth-token=([\w-]+)", cmd)
                if port and token:
                    return int(port.group(1)), token.group(1)
    except Exception:
        pass
    for path in LOCKFILE_PATHS:
        if path.exists():
            parts = path.read_text().split(":")
            if len(parts) >= 4:
                return int(parts[2]), parts[3]
    return None


class LCU:
    def __init__(self, port: int, token: str):
        self.base = f"https://127.0.0.1:{port}"
        self.session = requests.Session()
        self.session.auth = ("riot", token)
        self.session.verify = False

    @classmethod
    def connect(cls) -> "LCU | None":
        creds = find_credentials()
        return cls(*creds) if creds else None

    def get(self, path: str):
        r = self.session.get(self.base + path, timeout=5)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.json()

    def champ_select(self) -> dict | None:
        return self.get("/lol-champ-select/v1/session")


def parse_session(session: dict, rota_padrao: str | None = None) -> tuple[Draft | None, int]:
    """Converte a sessão do cliente num Draft. Devolve também o campeão que você já escolheu/está mostrando.

    rota_padrao é usada quando o cliente não informa sua rota (escolha às cegas, normal etc.).
    """
    me = session.get("localPlayerCellId")
    my_pos, my_champ = None, 0
    allies = []
    for p in session.get("myTeam", []):
        champ = p.get("championId") or 0
        pos = LCU_POSITIONS.get((p.get("assignedPosition") or "").lower())
        if p.get("cellId") == me:
            my_pos = pos
            my_champ = champ or p.get("championPickIntent") or 0
        elif champ > 0:
            allies.append((champ, pos))

    enemies = [p["championId"] for p in session.get("theirTeam", []) if (p.get("championId") or 0) > 0]

    bans = set()
    b = session.get("bans", {})
    bans.update(c for c in b.get("myTeamBans", []) + b.get("theirTeamBans", []) if c > 0)
    for group in session.get("actions", []):
        for a in group:
            if a.get("type") == "ban" and a.get("completed") and a.get("championId", 0) > 0:
                bans.add(a["championId"])

    my_pos = rota_padrao or my_pos
    if my_pos is None:
        return None, my_champ
    return Draft(rota=my_pos, aliados=allies, inimigos=enemies, banidos=bans), my_champ
