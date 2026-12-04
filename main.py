"""Recomendador de picks para League of Legends.

Comandos:
  python main.py coletar        baixa partidas de elo alto pela API da Riot
  python main.py estatisticas   calcula counters e sinergias a partir das partidas
  python main.py lista ...      vê ou altera sua lista de campeões por rota
  python main.py simular ...    recomenda para um draft digitado à mão
  python main.py ao-vivo        acompanha a seleção de campeões do cliente aberto
  python main.py atualizar      baixa a versão mais recente do GitHub
"""
import argparse
import hashlib
import json
import os
import sys
import time

import config
from config import POSITION_NAMES, POSITIONS

ROTA_ALIASES = {
    "top": "TOP", "topo": "TOP",
    "jg": "JUNGLE", "jungle": "JUNGLE", "selva": "JUNGLE", "jungla": "JUNGLE",
    "mid": "MIDDLE", "meio": "MIDDLE", "middle": "MIDDLE",
    "adc": "BOTTOM", "bot": "BOTTOM", "bottom": "BOTTOM", "atirador": "BOTTOM",
    "sup": "UTILITY", "suporte": "UTILITY", "support": "UTILITY", "utility": "UTILITY",
}


def parse_rota(text: str | None) -> str | None:
    if not text:
        return None
    rota = ROTA_ALIASES.get(text.strip().lower())
    if not rota:
        sys.exit(f"Rota desconhecida: {text}. Use top, jg, mid, adc ou sup.")
    return rota


def print_recs(recs, champs, rota: str, usando_lista: bool, indisponiveis=()):
    titulo = "Sua lista" if usando_lista else "Melhores escolhas"
    print(f"\n{titulo} para {POSITION_NAMES[rota]}, da melhor pra pior:\n")
    if not recs:
        print("  Nenhum candidato disponível.")
    else:
        print(f"  {'#':>2}  {'Campeão':<16}{'WR est.':>8}  {'base':>6} {'rota':>6} {'inim.':>6} {'aliad.':>6}  jogos")
        for i, r in enumerate(recs, 1):
            p = r.partes
            aviso = "  (poucos dados)" if r.jogos < config.MIN_GAMES else ""
            print(f"  {i:>2}. {champs.name(r.campeao):<16}{r.winrate_estimado*100:>7.1f}%  "
                  f"{p['base']*100:>+6.1f} {p['rota']*100:>+6.1f} {p['inimigos']*100:>+6.1f} "
                  f"{p['aliados']*100:>+6.1f}  {r.jogos}{aviso}")
        top = recs[0]
        if top.detalhes:
            print(f"\n  Por que {champs.name(top.campeao)}: " + "; ".join(top.detalhes[:5]))
    if indisponiveis:
        print("\n  Indisponíveis (banidos ou já escolhidos): "
              + ", ".join(champs.name(c) for c in indisponiveis))


# ---------------- comandos ----------------
def cmd_coletar(args):
    from collector import collect
    from database import connect
    from riot_api import RiotClient

    key = config.load_api_key()
    if not key:
        sys.exit("Chave não encontrada. Crie o arquivo .env com RIOT_API_KEY=RGAPI-... (veja o README).")
    client = RiotClient(key, config.PLATFORM, config.REGION)
    conn = connect()
    tiers = [t.strip().lower() for t in args.elos.split(",")]
    novas = collect(client, conn, tiers, per_player=args.por_jogador, max_new=args.max)
    print(f"\nColeta finalizada: {novas} partidas novas.")


def cmd_estatisticas(args):
    from database import connect
    from stats import build_stats, save_stats

    conn = connect()
    stats = build_stats(conn, last_patches=args.patches)
    save_stats(stats)
    print(f"Estatísticas geradas com {stats['partidas']} partidas "
          f"(patches: {', '.join(stats['patches'])}).")


def cmd_lista(args):
    from champions import load_champions
    from my_pool import POOL_PATH, SECTION_NAMES, load_pool_names, save_pool_names

    pool = load_pool_names()

    if args.acao in (None, "ver"):
        if not POOL_PATH.exists():
            save_pool_names(pool)
        print(f"Arquivo: {POOL_PATH}\n")
        for pos in POSITIONS:
            nomes = ", ".join(pool[pos]) or "(vazia: considera todos os campeões)"
            print(f"  {SECTION_NAMES[pos]:<4} {nomes}")
        print("\nPara alterar: python main.py lista adicionar mid \"Ahri, Zed\""
              "\n              python main.py lista remover mid Zed"
              "\nou edite o arquivo direto num editor de texto.")
        return

    rota = parse_rota(args.rota)
    if rota is None:
        sys.exit("Informe a rota. Ex.: python main.py lista adicionar mid \"Ahri, Zed\"")

    if args.acao == "limpar":
        pool[rota] = []
        save_pool_names(pool)
        print(f"Lista de {SECTION_NAMES[rota]} esvaziada.")
        return

    if not args.campeoes:
        sys.exit("Informe os campeões, separados por vírgula.")
    champs = load_champions()
    nomes = [n.strip() for n in args.campeoes.split(",") if n.strip()]

    if args.acao == "adicionar":
        for n in nomes:
            cid = champs.find(n)
            if cid is None and champs.names:
                print(f"  Não reconheci '{n}', não foi adicionado.")
                continue
            nome = champs.name(cid) if cid is not None and champs.names else n
            if nome not in pool[rota]:
                pool[rota].append(nome)
                print(f"  + {nome}")
    else:  # remover
        for n in nomes:
            cid = champs.find(n)
            alvo = champs.name(cid) if cid is not None and champs.names else n
            antes = len(pool[rota])
            pool[rota] = [x for x in pool[rota]
                          if x.lower() != alvo.lower() and x.lower() != n.lower()]
            print(f"  - {alvo}" if len(pool[rota]) < antes else f"  '{n}' não estava na lista.")
    save_pool_names(pool)
    print(f"\n{SECTION_NAMES[rota]}: " + (", ".join(pool[rota]) or "(vazia)"))


def cmd_atualizar(args):
    from updater import update
    try:
        update()
    except Exception as e:
        sys.exit(f"Não foi possível atualizar: {e}")


def _load_model():
    from champions import load_champions
    from recommender import Recommender
    from stats import load_stats

    try:
        stats = load_stats()
    except FileNotFoundError as e:
        sys.exit(str(e))
    return Recommender(stats), load_champions()


def _load_pool(champs, ignorar: bool):
    if ignorar:
        return {p: [] for p in POSITIONS}
    from my_pool import load_pool_ids
    pool, unknown = load_pool_ids(champs)
    if unknown:
        print("Aviso: campeões não reconhecidos na sua lista: " + ", ".join(unknown))
    return pool


def _parse_list(text: str | None, champs) -> list[int]:
    if not text:
        return []
    out = []
    for item in text.split(","):
        if not item.strip():
            continue
        cid = champs.find(item)
        if cid is None:
            sys.exit(f"Campeão não reconhecido: '{item.strip()}'")
        out.append(cid)
    return out


def _run(model, champs, draft, pool, top):
    draft.lista = pool.get(draft.rota) or None
    limite = None if draft.lista else top  # com lista, mostra todos dela
    recs = model.recommend(draft, top=limite, nome=champs.name)
    print_recs(recs, champs, draft.rota, bool(draft.lista), model.unavailable(draft))


def cmd_simular(args):
    from recommender import Draft

    model, champs = _load_model()
    pool = _load_pool(champs, args.todos)
    draft = Draft(
        rota=parse_rota(args.rota),
        aliados=[(c, None) for c in _parse_list(args.aliados, champs)],
        inimigos=_parse_list(args.inimigos, champs),
        banidos=set(_parse_list(args.bans, champs)),
    )
    _run(model, champs, draft, pool, args.top)


def cmd_ao_vivo(args):
    from lcu import LCU, parse_session

    model, champs = _load_model()
    rota_padrao = parse_rota(args.rota)
    lcu, last_hash = None, None
    print("Aguardando o cliente do LoL... (Ctrl+C para sair)")
    try:
        while True:
            if lcu is None:
                lcu = LCU.connect()
                if lcu is None:
                    time.sleep(3)
                    continue
                print("Conectado ao cliente.")
            try:
                session = lcu.champ_select()
            except Exception:
                lcu = None
                print("Conexão com o cliente perdida, tentando de novo...")
                time.sleep(3)
                continue

            if not session:
                if last_hash != "fora":
                    print("\nFora da seleção de campeões. Esperando...")
                    last_hash = "fora"
                time.sleep(2)
                continue

            draft, my_champ = parse_session(session, rota_padrao)
            if draft is None:
                if last_hash != "semrota":
                    print("O cliente não informou sua rota. Rode de novo com --rota (ex.: --rota mid).")
                    last_hash = "semrota"
                time.sleep(2)
                continue

            h = hashlib.md5(json.dumps([draft.rota, draft.aliados, draft.inimigos,
                                        sorted(draft.banidos)]).encode()).hexdigest()
            if h != last_hash:
                last_hash = h
                # relê a lista a cada mudança: dá pra editar o arquivo com o programa aberto
                pool = _load_pool(champs, args.todos)
                os.system("cls" if os.name == "nt" else "clear")
                print("Aliados: " + (", ".join(champs.name(c) for c, _ in draft.aliados) or "-"))
                print("Inimigos: " + (", ".join(champs.name(c) for c in draft.inimigos) or "-"))
                print("Banidos: " + (", ".join(champs.name(c) for c in sorted(draft.banidos)) or "-"))
                if my_champ:
                    print(f"Sua escolha atual: {champs.name(my_champ)}")
                _run(model, champs, draft, pool, args.top)
            time.sleep(1.5)
    except KeyboardInterrupt:
        print("\nAté mais!")


def main():
    parser = argparse.ArgumentParser(description="Recomendador de picks para LoL")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("coletar", help="baixa partidas pela API da Riot")
    p.add_argument("--elos", default="challenger,grandmaster",
                   help="challenger, grandmaster e/ou master, separados por vírgula")
    p.add_argument("--por-jogador", type=int, default=20, help="partidas recentes por jogador")
    p.add_argument("--max", type=int, default=None, help="para depois de N partidas novas")
    p.set_defaults(func=cmd_coletar)

    p = sub.add_parser("estatisticas", help="calcula counters e sinergias")
    p.add_argument("--patches", type=int, default=None, help="usa só os N patches mais recentes")
    p.set_defaults(func=cmd_estatisticas)

    p = sub.add_parser("atualizar", help="baixa a versão mais recente do GitHub")
    p.set_defaults(func=cmd_atualizar)

    p = sub.add_parser("lista", help="vê ou altera sua lista de campeões")
    p.add_argument("acao", nargs="?", choices=["ver", "adicionar", "remover", "limpar"])
    p.add_argument("rota", nargs="?", help="top, jg, mid, adc ou sup")
    p.add_argument("campeoes", nargs="?", help="ex.: \"Ahri, Zed\"")
    p.set_defaults(func=cmd_lista)

    for nome, func, ajuda in (("simular", cmd_simular, "recomenda para um draft digitado"),
                              ("ao-vivo", cmd_ao_vivo, "acompanha a seleção de campeões do cliente")):
        p = sub.add_parser(nome, help=ajuda)
        if nome == "simular":
            p.add_argument("--rota", required=True, help="top, jg, mid, adc ou sup")
            p.add_argument("--aliados", help="ex.: \"Lee Sin,Thresh\"")
            p.add_argument("--inimigos", help="ex.: \"Ahri,Jinx\"")
            p.add_argument("--bans", help="ex.: \"Yasuo,Zed\"")
        else:
            p.add_argument("--rota", help="força sua rota (útil em partidas sem rota definida)")
        p.add_argument("--todos", action="store_true", help="ignora sua lista e considera todos os campeões")
        p.add_argument("--top", type=int, default=10, help="quantos mostrar quando não há lista")
        p.set_defaults(func=func)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
