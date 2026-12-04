"""Armazenamento das partidas em SQLite."""
import sqlite3
import time

from config import DATA_DIR, DB_PATH, POSITIONS

SCHEMA = """
CREATE TABLE IF NOT EXISTS partidas (
    match_id   TEXT PRIMARY KEY,
    patch      TEXT NOT NULL,
    criada_em  INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS participantes (
    match_id  TEXT NOT NULL,
    time      INTEGER NOT NULL,
    campeao   INTEGER NOT NULL,
    rota      TEXT NOT NULL,
    vitoria   INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_participantes_match ON participantes(match_id);
CREATE TABLE IF NOT EXISTS jogadores_vistos (
    puuid     TEXT PRIMARY KEY,
    visto_em  INTEGER NOT NULL
);
"""


def connect(path=DB_PATH) -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    return conn


def has_match(conn, match_id: str) -> bool:
    return conn.execute("SELECT 1 FROM partidas WHERE match_id = ?", (match_id,)).fetchone() is not None


def save_match(conn, match: dict) -> bool:
    """Salva uma partida da match-v5. Ignora remakes e partidas com rotas incompletas."""
    meta, info = match.get("metadata", {}), match.get("info", {})
    match_id = meta.get("matchId")
    participants = info.get("participants", [])
    if not match_id or len(participants) != 10:
        return False
    if info.get("gameDuration", 0) < 300:  # remake
        return False

    rows = []
    for p in participants:
        pos = p.get("teamPosition") or ""
        if pos not in POSITIONS:
            return False
        rows.append((match_id, p["teamId"], p["championId"], pos, 1 if p["win"] else 0))

    # cada time precisa ter exatamente uma pessoa por rota
    for team in (100, 200):
        if sorted(r[3] for r in rows if r[1] == team) != sorted(POSITIONS):
            return False

    patch = ".".join(info.get("gameVersion", "0.0").split(".")[:2])
    created = int(info.get("gameCreation", 0))
    conn.execute("INSERT OR IGNORE INTO partidas VALUES (?, ?, ?)", (match_id, patch, created))
    conn.executemany("INSERT INTO participantes VALUES (?, ?, ?, ?, ?)", rows)
    return True


def mark_player_seen(conn, puuid: str):
    conn.execute("INSERT OR REPLACE INTO jogadores_vistos VALUES (?, ?)", (puuid, int(time.time())))


def player_seen_recently(conn, puuid: str, hours: float = 12) -> bool:
    row = conn.execute("SELECT visto_em FROM jogadores_vistos WHERE puuid = ?", (puuid,)).fetchone()
    return bool(row) and time.time() - row[0] < hours * 3600


def count_matches(conn) -> int:
    return conn.execute("SELECT COUNT(*) FROM partidas").fetchone()[0]
