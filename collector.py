"""Coleta de partidas focada em junglers do BR, por perfil de análise.

- Elo alto: listas de Desafiante, Grão-Mestre e (opcional) Mestre.
- Elo médio: páginas das listas de Diamante I–IV e Esmeralda I–IV.

1. Pega as listas de liga do perfil (já vêm com vitórias e derrotas).
2. Fica só com quem tem o winrate e as partidas mínimas na temporada.
3. Triagem: olha as partidas mais recentes de cada um para saber se é jungler.
   O resultado fica salvo e só é reconferido depois de alguns dias.
4. Para os junglers, baixa as partidas recentes.
"""
import time

import config
from database import (count_matches, has_match, jungle_share_recent, save_match,
                      upsert_player)
from riot_api import RiotClient

def refresh_players(client: RiotClient, conn, settings: dict, log=print):
    """Atualiza a tabela de jogadores com as listas de liga do perfil."""
    paginas = max(1, int(settings.get("paginas_por_divisao", 1)))
    for tier, division in config.league_sources(settings):
        nome = config.elo_name(tier, division)
        if division is None:
            entries = client.league_entries(tier)
        else:
            entries = []
            for page in range(1, paginas + 1):
                chunk = client.league_division(tier, division, page)
                entries.extend(chunk)
                if not chunk:
                    break
        log(f"{nome}: {len(entries)} jogadores")
        for e in entries:
            puuid = e.get("puuid")
            if not puuid and e.get("summonerId"):
                puuid = client.puuid_from_summoner_id(e["summonerId"])
            if puuid:
                lp = e.get("leaguePoints", 0)
                upsert_player(conn, puuid, nome, lp, e.get("wins", 0), e.get("losses", 0),
                              config.elo_score(tier, division, lp))
    conn.commit()


def candidates(conn, settings: dict) -> list[tuple]:
    """Jogadores que passam no filtro de winrate, do maior PDL para o menor."""
    elos = config.allowed_elos(settings)
    rows = conn.execute(
        """SELECT puuid, vitorias, derrotas, triagem_em, triagem_jungle, coletado_em, elo, janela_dias
           FROM jogadores ORDER BY COALESCE(ordem, 8000 + pdl) DESC""").fetchall()
    days = config.collect_days(settings)
    out = []
    for puuid, w, l, triagem_em, triagem_jungle, coletado_em, elo, janela in rows:
        if elo not in elos:
            continue
        total = (w or 0) + (l or 0)
        if total >= settings["partidas_minimas"] and w / total >= settings["winrate_minimo"]:
            if (janela or 28) < days:
                coletado_em = None   # janela aumentou: volta nele para pegar as partidas mais antigas
            out.append((puuid, triagem_em, triagem_jungle, coletado_em))
    return out


def _all_ids(client, puuid, start_time, limit) -> list[str]:
    """IDs das partidas recentes, em páginas de 100, até o limite."""
    ids = []
    while len(ids) < limit:
        page = client.match_ids(puuid, count=100, start=len(ids), start_time=start_time)
        ids.extend(page)
        if len(page) < 100:
            break
    return ids[:limit]


def _fetch(client, conn, match_ids, should_stop, progress=None) -> int:
    """Baixa e salva as partidas que ainda não estão no banco. Devolve quantas foram salvas.

    progress(feitas, total) é chamado a cada 20 partidas baixadas.
    """
    todo = [m for m in match_ids if not has_match(conn, m)]
    saved = 0
    for n, mid in enumerate(todo, 1):
        if should_stop():
            break
        match = client.match(mid)
        if match and save_match(conn, match):
            saved += 1
        if progress and n % 20 == 0:
            conn.commit()
            progress(n, len(todo))
    conn.commit()
    return saved


def _known_share(conn, puuid, since_ms) -> tuple[int, float]:
    """Função do jogador pelas partidas recentes dele que já estão no banco (custa 0 requisições)."""
    row = conn.execute(
        """SELECT COUNT(*), SUM(p.rota = 'JUNGLE') FROM participantes p
           JOIN partidas m ON m.match_id = p.match_id
           WHERE p.puuid = ? AND m.criada_em >= ?""", (puuid, since_ms)).fetchone()
    n = row[0]
    return n, ((row[1] or 0) / n if n else 0.0)


def collect(client: RiotClient, conn, settings: dict | None = None, max_new: int | None = None,
            log=print, should_stop=lambda: False) -> int:
    settings = settings or config.profile_settings()
    refresh_players(client, conn, settings, log)
    cands = candidates(conn, settings)
    log(f"Perfil: {config.PROFILES[settings['perfil']]['nome']}")
    log(f"Com winrate ≥ {settings['winrate_minimo']*100:.0f}% e ≥ {settings['partidas_minimas']} "
        f"partidas na temporada: {len(cands)} jogadores")
    log(f"Partidas já no banco: {count_matches(conn)}")

    now = time.time()
    start_time = int(now - config.collect_days(settings) * 86400)
    limit = config.max_matches_per_player(settings)
    log(f"Buscando partidas dos últimos {config.patches_window(settings)} patches "
        f"(~{config.collect_days(settings)} dias, até {limit} por jungler)")
    new_total = 0
    junglers = 0
    total = len(cands)
    try:
        for i, (puuid, triagem_em, triagem_jungle, coletado_em) in enumerate(cands, 1):
            if should_stop():
                log("Coleta parada. O que já foi baixado está salvo.")
                break
            tag = f"[{i}/{total}]"

            precisa_triagem = triagem_em is None or now - triagem_em > config.RECLASSIFY_DAYS * 86400
            if not precisa_triagem and (triagem_jungle or 0) < config.TRIAGE_MIN_SHARE:
                continue  # já sabemos que não é jungler
            if not precisa_triagem and coletado_em and now - coletado_em < config.RECOLLECT_HOURS * 3600:
                junglers += 1
                continue  # jungler já coletado há pouco tempo

            if precisa_triagem:
                # primeiro tenta saber a função pelas partidas que já baixamos de outros junglers
                n, share = _known_share(conn, puuid, start_time * 1000)
                if n < config.TRIAGE_MATCHES:
                    recentes = client.match_ids(puuid, count=config.TRIAGE_MATCHES, start_time=start_time)
                    new_total += _fetch(client, conn, recentes, should_stop)
                    n, share = jungle_share_recent(conn, puuid, recentes)
                conn.execute("UPDATE jogadores SET triagem_em = ?, triagem_jungle = ? WHERE puuid = ?",
                             (int(time.time()), share, puuid))
                conn.commit()
                if n == 0 or share < config.TRIAGE_MIN_SHARE:
                    log(f"{tag} não é jungler ({share*100:.0f}% na jungle)")
                    continue

            ids = _all_ids(client, puuid, start_time, limit)
            novas_dele = sum(1 for m in ids if not has_match(conn, m))
            junglers += 1
            log(f"{tag} jungler encontrado! Baixando {novas_dele} partidas novas dele...")
            new_total += _fetch(client, conn, ids, should_stop,
                                progress=lambda f, t: log(f"      {f}/{t} partidas"))
            conn.execute("UPDATE jogadores SET coletado_em = ?, janela_dias = ? WHERE puuid = ?",
                         (int(time.time()), config.collect_days(settings), puuid))
            conn.commit()
            log(f"{tag} junglers: {junglers} | partidas novas nesta coleta: {new_total} "
                f"| total no banco: {count_matches(conn)}")
            if max_new and new_total >= max_new:
                log(f"Limite de {max_new} partidas novas atingido.")
                break
    except KeyboardInterrupt:
        log("Coleta interrompida. O que já foi baixado está salvo.")
    finally:
        conn.commit()
    return new_total
