"""Coleta partidas ranqueadas de jogadores de elo alto."""
from database import (count_matches, has_match, mark_player_seen,
                      player_seen_recently, save_match)
from riot_api import RiotClient


def get_puuids(client: RiotClient, tiers: list[str], log=print) -> list[str]:
    puuids = []
    for tier in tiers:
        entries = client.league_entries(tier)
        log(f"{tier}: {len(entries)} jogadores")
        for e in entries:
            puuid = e.get("puuid")
            if not puuid and e.get("summonerId"):
                puuid = client.puuid_from_summoner_id(e["summonerId"])
            if puuid:
                puuids.append(puuid)
    # remove duplicados mantendo a ordem
    return list(dict.fromkeys(puuids))


def collect(client: RiotClient, conn, tiers: list[str], per_player: int = 20,
            max_new: int | None = None, log=print, should_stop=lambda: False):
    """should_stop: função que devolve True quando a coleta deve parar (usada pela interface)."""
    puuids = get_puuids(client, tiers, log)
    new_matches = 0
    log(f"Partidas já no banco: {count_matches(conn)}")
    try:
        for i, puuid in enumerate(puuids, 1):
            if should_stop():
                log("Coleta parada. O que já foi baixado está salvo.")
                break
            if player_seen_recently(conn, puuid):
                continue
            ids = client.match_ids(puuid, count=per_player)
            for match_id in ids:
                if should_stop():
                    break
                if has_match(conn, match_id):
                    continue
                match = client.match(match_id)
                if match and save_match(conn, match):
                    new_matches += 1
                if max_new and new_matches >= max_new:
                    conn.commit()
                    log(f"Limite de {max_new} partidas novas atingido.")
                    return new_matches
            mark_player_seen(conn, puuid)
            conn.commit()
            log(f"[{i}/{len(puuids)}] partidas novas nesta coleta: {new_matches} "
                  f"| total no banco: {count_matches(conn)}")
    except KeyboardInterrupt:
        log("Coleta interrompida. O que já foi baixado está salvo.")
    finally:
        conn.commit()
    return new_matches
