"""Recomendador de junglers para League of Legends (linha de comando).

O jeito mais fácil é a interface: python app.py
Comandos:
  python main.py coletar        baixa partidas dos junglers do BR (--perfil alto|medio)
  python main.py estatisticas   calcula counters e sinergias
  python main.py junglers       mostra os junglers que passam no filtro
  python main.py lista ...      vê ou altera sua lista de junglers
  python main.py simular ...    recomenda para um draft digitado à mão
  python main.py atualizar      baixa a versão mais recente do GitHub
"""
import argparse
import sys

import config


def _settings(args):
    s = config.profile_settings(perfil=getattr(args, "perfil", None))
    if getattr(args, "winrate", None) is not None:
        s["winrate_minimo"] = args.winrate / 100
    if getattr(args, "mestre", False):
        s["incluir_mestre"] = True
    return s


def cmd_coletar(args):
    from collector import collect
    from database import connect
    from riot_api import RiotClient

    key = config.load_api_key()
    if not key:
        sys.exit("Chave não encontrada. Crie o arquivo .env com RIOT_API_KEY=RGAPI-... (veja o README).")
    client = RiotClient(key, config.PLATFORM, config.REGION)
    novas = collect(client, connect(), _settings(args), max_new=args.max)
    print(f"\nColeta finalizada: {novas} partidas novas.")


def cmd_estatisticas(args):
    from database import connect
    from stats import build_stats, save_stats

    s = build_stats(connect(), _settings(args))
    save_stats(s)
    print(f"[{config.PROFILES[s['perfil']]['nome']}] "
          f"Estatísticas geradas: {s['lados_validos']} partidas de {s['junglers']} junglers "
          f"(patches: {', '.join(s['patches'])}).")


def cmd_junglers(args):
    from database import connect, jungle_mains

    st = _settings(args)
    mains = jungle_mains(connect(), st)
    print(f"[{config.PROFILES[st['perfil']]['nome']}] {len(mains)} junglers no filtro atual:\n")
    for m in mains:
        print(f"  {m['nick']:<28} {m['elo']:<12} {m['pdl']:>5} PDL   WR {m['winrate']*100:5.1f}%   "
              f"jungle {m['jungle']*100:3.0f}%   {m['jogos_coletados']} partidas")


def cmd_lista(args):
    from champions import load_champions
    from my_pool import POOL_PATH, load_pool_names, save_pool_names

    pool = load_pool_names()
    if args.acao in (None, "ver"):
        print(f"Arquivo: {POOL_PATH}\n")
        print("  " + (", ".join(pool) or "(vazia: considera todos os junglers)"))
        return
    if args.acao == "limpar":
        save_pool_names([])
        print("Lista esvaziada.")
        return
    if not args.campeoes:
        sys.exit("Informe os campeões, separados por vírgula.")
    champs = load_champions()
    for n in (x.strip() for x in args.campeoes.split(",") if x.strip()):
        cid = champs.find(n)
        nome = champs.name(cid) if cid is not None and champs.names else n
        if args.acao == "adicionar":
            if cid is None and champs.names:
                print(f"  Não reconheci '{n}'.")
            elif nome not in pool:
                pool.append(nome)
                print(f"  + {nome}")
        else:
            antes = len(pool)
            pool = [x for x in pool if x.lower() not in (nome.lower(), n.lower())]
            print(f"  - {nome}" if len(pool) < antes else f"  '{n}' não estava na lista.")
    save_pool_names(pool)
    print("\nLista: " + (", ".join(pool) or "(vazia)"))


def _parse_list(text, champs) -> list[int]:
    out = []
    for item in (text or "").split(","):
        if item.strip():
            cid = champs.find(item)
            if cid is None:
                sys.exit(f"Campeão não reconhecido: '{item.strip()}'")
            out.append(cid)
    return out


def cmd_simular(args):
    from champions import load_champions
    from my_pool import load_pool_ids
    from recommender import Draft, Recommender
    from stats import load_stats

    try:
        model = Recommender(load_stats(_settings(args)["perfil"]))
    except FileNotFoundError as e:
        sys.exit(str(e))
    champs = load_champions()
    lista = [] if args.todos else load_pool_ids(champs)[0]
    draft = Draft(aliados=[(c, None) for c in _parse_list(args.aliados, champs)],
                  inimigos=_parse_list(args.inimigos, champs),
                  banidos=set(_parse_list(args.bans, champs)), lista=lista or None)
    recs = model.recommend(draft, top=None if draft.lista else args.top, nome=champs.name)
    print(f"\nJungle: {'sua lista' if draft.lista else 'todos os junglers'}, da melhor pra pior:\n")
    print(f"  {'#':>2}  {'Campeão':<16}{'WR est.':>8}  {'base':>6} {'vs jg':>6} {'inim.':>6} {'aliad.':>6}  jogos")
    for i, r in enumerate(recs, 1):
        p = r.partes
        print(f"  {i:>2}. {champs.name(r.campeao):<16}{r.winrate_estimado*100:>7.1f}%  "
              f"{p['base']*100:>+6.1f} {p['jungler']*100:>+6.1f} {p['inimigos']*100:>+6.1f} "
              f"{p['aliados']*100:>+6.1f}  {r.jogos}")
    if recs and recs[0].detalhes:
        print(f"\n  Por que {champs.name(recs[0].campeao)}: " + "; ".join(recs[0].detalhes[:5]))
    unav = model.unavailable(draft)
    if unav:
        print("\n  Indisponíveis: " + ", ".join(champs.name(c) for c in unav))


def cmd_atualizar(args):
    from updater import update
    try:
        update()
    except Exception as e:
        sys.exit(f"Não foi possível atualizar: {e}")


def main():
    parser = argparse.ArgumentParser(description="Recomendador de junglers para LoL")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("coletar", help="baixa partidas dos junglers do BR")
    p.add_argument("--winrate", type=float, help="winrate mínimo na temporada, em %% (padrão: o do app)")
    p.add_argument("--max", type=int, default=None, help="para depois de N partidas novas")
    p.add_argument("--mestre", action="store_true", help="inclui jogadores Mestre")
    p.add_argument("--perfil", choices=list(config.PROFILES), help="alto ou medio (padrão: o ativo no app)")
    p.set_defaults(func=cmd_coletar)

    p = sub.add_parser("estatisticas", help="calcula counters e sinergias")
    p.add_argument("--winrate", type=float, help="winrate mínimo na temporada, em %%")
    p.add_argument("--mestre", action="store_true", help="inclui jogadores Mestre")
    p.add_argument("--perfil", choices=list(config.PROFILES), help="alto ou medio (padrão: o ativo no app)")
    p.set_defaults(func=cmd_estatisticas)

    p = sub.add_parser("junglers", help="mostra os junglers que passam no filtro")
    p.add_argument("--winrate", type=float, help="winrate mínimo na temporada, em %%")
    p.add_argument("--mestre", action="store_true", help="inclui jogadores Mestre")
    p.add_argument("--perfil", choices=list(config.PROFILES), help="alto ou medio (padrão: o ativo no app)")
    p.set_defaults(func=cmd_junglers)

    p = sub.add_parser("lista", help="vê ou altera sua lista de junglers")
    p.add_argument("acao", nargs="?", choices=["ver", "adicionar", "remover", "limpar"])
    p.add_argument("campeoes", nargs="?", help="ex.: \"Lee Sin, Viego\"")
    p.set_defaults(func=cmd_lista)

    p = sub.add_parser("simular", help="recomenda para um draft digitado")
    p.add_argument("--aliados", help="ex.: \"Ahri,Thresh\"")
    p.add_argument("--inimigos", help="ex.: \"Viego,Jinx\"")
    p.add_argument("--bans", help="ex.: \"Lee Sin\"")
    p.add_argument("--todos", action="store_true", help="ignora sua lista")
    p.add_argument("--top", type=int, default=10)
    p.add_argument("--perfil", choices=list(config.PROFILES), help="alto ou medio (padrão: o ativo no app)")
    p.set_defaults(func=cmd_simular)

    p = sub.add_parser("atualizar", help="baixa a versão mais recente do GitHub")
    p.set_defaults(func=cmd_atualizar)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
