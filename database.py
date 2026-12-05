"""Armazenamento em SQLite: partidas, participantes e jogadores (candidatos a jungler)."""
import sqlite3
import time

from config import DATA_DIR, DB_PATH, MIN_DURATION, POSITIONS, SMITE_ID, allowed_elos

SCHEMA = """
CREATE TABLE IF NOT EXISTS partidas (
    match_id   TEXT PRIMARY KEY,
    patch      TEXT NOT NULL,
    criada_em  INTEGER NOT NULL,
    duracao    INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS participantes (
    match_id  TEXT NOT NULL,
    time      INTEGER NOT NULL,
    campeao   INTEGER NOT NULL,
    rota      TEXT NOT NULL,
    vitoria   INTEGER NOT NULL,
    puuid     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_part_match ON participantes(match_id);
CREATE INDEX IF NOT EXISTS idx_part_puuid ON participantes(puuid);

-- jogadores do BR vindos das listas de liga (elo alto e médio) e o que já sabemos deles
CREATE TABLE IF NOT EXISTS jogadores (
    puuid          TEXT PRIMARY KEY,
    nick           TEXT,
    elo            TEXT,
    pdl            INTEGER,
    vitorias       INTEGER,
    derrotas       INTEGER,
    atualizado_em  INTEGER,
    triagem_em     INTEGER,      -- quando a função foi conferida
    triagem_jungle REAL,         -- parte das partidas recentes na jungle
    coletado_em    INTEGER,      -- última vez que baixamos as partidas dele
    ordem          INTEGER,      -- para processar do elo mais alto ao mais baixo
    janela_dias    INTEGER       -- janela (em dias) usada na última coleta dele
);
"""


def connect(path=DB_PATH) -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30)
    conn.executescript(SCHEMA)
    # bancos criados por versões antigas não têm a coluna "ordem"
    cols = {r[1] for r in conn.execute("PRAGMA table_info(jogadores)")}
    for col in ("ordem", "janela_dias"):
        if col not in cols:
            conn.execute(f"ALTER TABLE jogadores ADD COLUMN {col} INTEGER")
    conn.commit()
    return conn


def has_match(conn, match_id: str) -> bool:
    return conn.execute("SELECT 1 FROM partidas WHERE match_id = ?", (match_id,)).fetchone() is not None


def validate_match(match: dict) -> tuple[bool, str]:
    """Confere se a partida serve para os dados. Devolve (ok, motivo)."""
    info = match.get("info", {})
    participants = info.get("participants", [])
    if len(participants) != 10:
        return False, "partida incompleta"
    if info.get("gameDuration", 0) < MIN_DURATION:
        return False, "menos de 15 minutos"
    for team in (100, 200):
        ps = [p for p in participants if p.get("teamId") == team]
        if sorted(p.get("teamPosition") or "" for p in ps) != sorted(POSITIONS):
            return False, "rotas incompletas"
        jg = next(p for p in ps if p["teamPosition"] == "JUNGLE")
        if SMITE_ID not in (jg.get("summoner1Id"), jg.get("summoner2Id")):
            return False, "jungler sem Golpear"
    return True, ""


def save_match(conn, match: dict) -> bool:
    """Salva a partida se passar nos filtros de qualidade."""
    ok, _ = validate_match(match)
    if not ok:
        return False
    meta, info = match["metadata"], match["info"]
    match_id = meta["matchId"]
    rows = [(match_id, p["teamId"], p["championId"], p["teamPosition"], 1 if p["win"] else 0, p["puuid"])
            for p in info["participants"]]
    patch = ".".join(info.get("gameVersion", "0.0").split(".")[:2])
    conn.execute("INSERT OR IGNORE INTO partidas VALUES (?, ?, ?, ?)",
                 (match_id, patch, int(info.get("gameCreation", 0)), int(info["gameDuration"])))
    conn.executemany("INSERT INTO participantes VALUES (?, ?, ?, ?, ?, ?)", rows)
    # aproveita para guardar o nick atual dos jogadores que acompanhamos
    for p in info["participants"]:
        name, tag = p.get("riotIdGameName"), p.get("riotIdTagline")
        if name:
            conn.execute("UPDATE jogadores SET nick = ? WHERE puuid = ?", (f"{name}#{tag}", p["puuid"]))
    return True


def upsert_player(conn, puuid, elo, pdl, wins, losses, ordem=None):
    conn.execute(
        """INSERT INTO jogadores (puuid, elo, pdl, vitorias, derrotas, atualizado_em, ordem)
           VALUES (?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(puuid) DO UPDATE SET elo=excluded.elo, pdl=excluded.pdl,
               vitorias=excluded.vitorias, derrotas=excluded.derrotas,
               atualizado_em=excluded.atualizado_em, ordem=excluded.ordem""",
        (puuid, elo, pdl, wins, losses, int(time.time()), ordem))


def jungle_share_recent(conn, puuid: str, match_ids: list[str]) -> tuple[int, float]:
    """Entre as partidas informadas (já salvas), quantas o jogador jogou e que parte na jungle."""
    if not match_ids:
        return 0, 0.0
    marks = ",".join("?" * len(match_ids))
    row = conn.execute(
        f"""SELECT COUNT(*), SUM(rota = 'JUNGLE') FROM participantes
            WHERE puuid = ? AND match_id IN ({marks})""", [puuid, *match_ids]).fetchone()
    n, j = row[0], row[1] or 0
    return n, (j / n if n else 0.0)


def count_matches(conn) -> int:
    return conn.execute("SELECT COUNT(*) FROM partidas").fetchone()[0]


def jungle_mains(conn, settings: dict) -> list[dict]:
    """Junglers do perfil que passam no filtro: elo, winrate, partidas e parte das partidas na jungle."""
    rows = conn.execute(
        """SELECT j.puuid, j.nick, j.elo, j.pdl, j.vitorias, j.derrotas, COALESCE(j.ordem, 8000 + j.pdl),
                  COUNT(p.match_id) AS jogos, SUM(p.rota = 'JUNGLE') AS jg
           FROM jogadores j JOIN participantes p ON p.puuid = j.puuid
           GROUP BY j.puuid""").fetchall()
    elos = allowed_elos(settings)
    mains = []
    for puuid, nick, elo, pdl, w, l, ordem, jogos, jg in rows:
        if elo not in elos:
            continue
        total = (w or 0) + (l or 0)
        if total < settings["partidas_minimas"]:
            continue
        wr = w / total
        share = (jg or 0) / jogos if jogos else 0
        if wr < settings["winrate_minimo"] or jogos < settings["jogos_main_minimos"] \
                or share < settings["jungle_minimo"]:
            continue
        mains.append({"puuid": puuid, "nick": nick or "?", "elo": elo, "pdl": pdl, "ordem": ordem,
                      "winrate": wr, "partidas_temporada": total, "jogos_coletados": jogos,
                      "jungle": share})
    mains.sort(key=lambda m: -(m["ordem"] or 0))
    return mains
