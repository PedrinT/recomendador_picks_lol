# Recomendador de Junglers (LoL)

Sugere o melhor jungler para cada draft, com base nos picks e bans da partida:
counter contra o jungler inimigo, confrontos com as outras rotas inimigas e
sinergia com os aliados (principalmente mid e suporte). Funciona ao vivo, lendo a
seleção de campeões do cliente aberto.

Os dados vêm só de **junglers mains do BR** com bom winrate na temporada, em dois
perfis de análise, cada um com sua coleta, seu filtro e suas estatísticas:

- **Elo alto**: Desafiante e Grão-Mestre (e Mestre, se quiser).
- **Elo médio**: Esmeralda IV até Diamante I, onde a quantidade de partidas é bem maior.

O seletor **Análise**, no topo do app, troca o perfil de todas as abas.

## Instalação

Precisa de Python 3.10 ou mais novo.

1. Baixe o projeto em **Code → Download ZIP** nesta página e extraia.
2. Rode `pip install -r requirements.txt`.
3. Crie a chave da Riot em https://developer.riotgames.com (a "Development API Key",
   que começa com `RGAPI-`). Copie o arquivo `.env.example` com o nome `.env` e cole:

```
RIOT_API_KEY=RGAPI-xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx
```

A chave de desenvolvimento **expira a cada 24h**. Quando a coleta reclamar de chave
recusada, gere outra no site e atualize o `.env`.

## Usando

Dê dois cliques em **`Abrir recomendador.bat`** (ou rode `python app.py`).

- **Ao vivo**: com o LoL aberto, mostra durante a seleção de campeões os junglers
  da melhor pra pior escolha, com destaque para o melhor e o porquê de cada nota.
- **Campeões**: winrate, partidas, vitórias e presença de cada jungler (clique no
  título da coluna para ordenar). Ao selecionar um campeão, mostra os melhores e
  piores confrontos contra o jungler inimigo e as melhores duplas com mid e suporte.
- **Minha lista**: clique nas fotos para montar sua lista de junglers. Dá pra
  filtrar por classe, buscar pelo nome e mostrar só os campeões jogados na jungle.
  Com a lista vazia, o app considera todos os junglers.
- **Dados**: coleta de partidas, cálculo das estatísticas, ajustes do filtro e a
  lista dos junglers que estão sendo usados.

Na primeira vez: aba **Dados → Coletar partidas**, deixe rodando (de preferência
algumas horas), depois **Parar → Calcular estatísticas**.

## Como a coleta funciona

1. Pega as listas de liga do perfil, que já trazem vitórias e derrotas:
   - Elo alto: Desafiante e Grão-Mestre (e Mestre, com **Incluir Mestre** marcado).
   - Elo médio: Diamante I–IV e Esmeralda I–IV. Cada divisão é paginada
     (~205 jogadores por página); quantas páginas pegar é ajustável na aba Dados.
   Os jogadores são processados do elo mais alto para o mais baixo.
2. Fica com quem tem **winrate ≥ 54%** e **≥ 100 partidas** na temporada.
3. **Triagem**: olha as 5 partidas mais recentes de cada um para saber se é jungler.
   Quem não é fica marcado e só é reconferido depois de 7 dias.
4. Para os junglers, baixa as partidas ranqueadas dos patches escolhidos (até 5
   patches para trás, ~77 dias): 100 partidas por patch, até 500 por jungler.
   Se você aumentar o número de patches, a próxima coleta volta nos junglers já
   coletados para buscar as partidas mais antigas.

Filtros de qualidade em cada partida: só soloq, sem partidas com menos de 15
minutos, e jungler sem Golpear descarta a partida (rota registrada errada).

O limite da chave (100 requisições a cada 2 minutos) rende cerca de **2.500
partidas por hora**. A coleta pode ser parada e retomada quando quiser.

## Filtro de jungle main

Na hora de calcular as estatísticas, só contam os junglers que:

- têm o winrate e as partidas mínimas na temporada;
- jogaram jungle em **pelo menos 70%** das partidas coletadas (mínimo de 10).

Todos esses números, e quantos patches recentes usar, podem ser mudados na aba
Dados. Depois de mudar, clique em **Calcular estatísticas** (não precisa coletar
de novo). Filtro mais rígido = dados mais "de elite", porém em menor quantidade.

## Como a nota é calculada

```
nota = (winrate do campeão na jungle − 50%)
     + 1,0  × vantagem contra o jungler inimigo
     + 0,45 × vantagem contra o mid inimigo
     + 0,35 × contra o top · 0,3 × contra o atirador · 0,3 × contra o suporte
     + 0,6  × sinergia com o mid e com o suporte aliados
     + 0,35 × sinergia com o top e com o atirador aliados
```

- **Vantagem/sinergia** = winrate do campeão naquela situação menos o winrate normal dele.
- **Suavização**: confrontos com poucas partidas são puxados para perto da média.
- **Rotas dos inimigos** são deduzidas pelos campeões, já que o cliente não as mostra.

A coluna "WR est." é 50% + a nota. Os pesos ficam em `config.py`.

## Nota blind (escolher antes do jungler inimigo)

Mede quão seguro é escolher o campeão sem saber o jungler inimigo, supondo que o
inimigo pega o melhor counter em 30% das vezes:

```
nota blind = 70% × winrate contra o jungler inimigo "médio" (ponderado pela popularidade)
           + 30% × winrate contra o pior counter popular
```

- Só junglers com pelo menos 2% de presença contam como inimigos possíveis.
- Um confronto só conta como counter com pelo menos 20 partidas (com menos, o "pior
  confronto" entre tantos adversários costuma ser só azar).
- Na aba **Campeões** aparece a coluna **Blind** e os counters que mais pesam.
- No **Ao vivo**, enquanto o jungler inimigo não foi escolhido, as sugestões usam a
  nota blind no lugar do winrate base.

## Atualizações

Quando sai versão nova, aparece uma faixa no topo do app com **Atualizar agora**
(ou use **Verificar atualização** na aba Dados, ou `python main.py atualizar`).
Suas partidas (`dados/`), a chave (`.env`) e a lista (`meus_campeoes.txt`) nunca
são alteradas e não vão para o GitHub.

## Linha de comando

```
python main.py coletar --perfil medio   # coleta do elo médio (--mestre inclui Mestre no alto)
python main.py estatisticas         # calcula
python main.py junglers             # lista os junglers do filtro
python main.py lista adicionar "Lee Sin, Viego"
python main.py simular --inimigos "Vi,Ahri" --aliados "Orianna"
python main.py atualizar
```

## Arquivos

| Arquivo | O que faz |
|---|---|
| `app.py` | interface gráfica |
| `main.py` | linha de comando |
| `collector.py` | coleta focada em junglers GM+ |
| `riot_api.py` | acesso à API da Riot com controle de limite |
| `database.py` | banco SQLite (`dados/jungle.db`) e filtro de mains |
| `stats.py` | contagem de confrontos e sinergias |
| `recommender.py` | o modelo de recomendação |
| `lcu.py` | leitura da seleção de campeões do cliente |
| `champions.py` | nomes, classes e fotos dos campeões (Data Dragon) |
| `my_pool.py` | sua lista de junglers |
| `updater.py` | atualização automática pelo GitHub |
| `config.py` | parâmetros da coleta e do modelo |
