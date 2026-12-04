# Recomendador de Picks (LoL)

Sugere o melhor campeão para a sua rota com base nos picks e bans da partida:
counters contra os inimigos, sinergia com os aliados e força do campeão no patch.
Funciona ao vivo, lendo a seleção de campeões do cliente aberto.

## Instalação

Precisa de Python 3.10 ou mais novo.

```
pip install -r requirements.txt
```

## Jeito mais fácil: a interface

Dê dois cliques em **`Abrir recomendador.bat`** (ou rode `python app.py`).
A janela tem três abas:

- **Ao vivo**: com o LoL aberto, mostra as sugestões durante a seleção de
  campeões, da melhor pra pior, com a foto de cada campeão e um destaque pra
  melhor escolha. Clique num campeão pra ver o porquê da nota.
- **Minha lista**: escolha a rota e clique nas fotos dos campeões pra colocar ou
  tirar da lista, como na seleção do jogo. Dá pra filtrar por classe (Lutador,
  Tanque, Mago, Assassino, Atirador, Suporte), buscar pelo nome e mostrar só os
  campeões que realmente são jogados naquela rota. Salva na hora.

Na primeira vez que abrir, o app baixa as fotos dos campeões (leva alguns segundos).
- **Dados**: botões pra coletar partidas, parar e calcular as estatísticas.

Os passos abaixo explicam o mesmo processo pela linha de comando.

## Atualizações

Quando sai uma versão nova, aparece uma faixa no topo do app com o botão
**Atualizar agora**. Também dá pra verificar na aba Dados ou rodar
`python main.py atualizar`.

A atualização troca só os arquivos de código. Suas partidas coletadas (`dados/`),
a chave (`.env`) e a lista de campeões (`meus_campeoes.txt`) nunca são
alteradas, e esses arquivos também não vão para o GitHub.

## Instalando do zero

Baixe o projeto em **Code → Download ZIP** nesta página do GitHub, extraia,
rode `pip install -r requirements.txt` e crie o `.env` com a sua chave
(passo 1 abaixo).

## 1. Chave da Riot

1. Entre em https://developer.riotgames.com com sua conta Riot.
2. Copie a "Development API Key" (começa com `RGAPI-`).
3. Copie o arquivo `.env.example` com o nome `.env` e cole a chave:

```
RIOT_API_KEY=RGAPI-xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx
```

A chave de desenvolvimento **expira a cada 24h**. Quando a coleta reclamar de
chave recusada, gere outra no site e atualize o `.env`.

## 2. Coletar partidas

```
python main.py coletar
```

Baixa as partidas ranqueadas recentes dos jogadores Desafiante e Grão-Mestre do BR.
O limite da chave de desenvolvimento é de 100 requisições a cada 2 minutos, então
rendem umas **2.500 partidas por hora**. Dá pra deixar rodando e parar com
Ctrl+C a qualquer momento: o que já foi baixado fica salvo, e na próxima vez a
coleta continua de onde parou.

Opções úteis:
- `--elos challenger,grandmaster,master` inclui Mestre (mais partidas, elo um pouco menor)
- `--max 500` para depois de 500 partidas novas

Quanto mais partidas, melhor: com ~10 mil já aparecem os counters mais fortes
dos campeões populares; com 50 mil ou mais o modelo fica bem mais confiável.

## 3. Calcular as estatísticas

```
python main.py estatisticas
```

Rode de novo sempre que coletar mais partidas. Com `--patches 2` ele usa só os
dois patches mais recentes (recomendado depois que já tiver bastante dado).

## 4. Montar sua lista de campeões

Você escolhe quais campeões quer ver em cada rota, e o programa ordena só eles,
do melhor pro pior para cada draft. A lista fica salva no arquivo
`meus_campeoes.txt` e só muda quando você mudar.

```
python main.py lista                                  # mostra a lista
python main.py lista adicionar mid "Ahri, Syndra, Zed"
python main.py lista remover mid Zed
python main.py lista limpar mid
```

Também dá pra abrir o `meus_campeoes.txt` no Bloco de Notas e editar à mão:
um campeão por linha, abaixo da rota (`[top]`, `[jg]`, `[mid]`, `[adc]`, `[sup]`).
Se a lista de uma rota estiver vazia, o programa sugere entre todos os campeões.

## 5. Usar

**Ao vivo:** com o cliente do LoL aberto, rode:

```
python main.py ao-vivo
```

Ao entrar na seleção de campeões, a lista se atualiza a cada pick e ban, mostrando
os campeões da sua lista do melhor pro pior. Os que foram banidos ou escolhidos
por outra pessoa aparecem separados no fim. Dá pra editar a lista com o programa
aberto: ela é relida a cada mudança no draft.

Use `--todos` pra ignorar sua lista e ver os melhores entre todos os campeões.
Em modos sem rota definida, informe a sua com `--rota mid`.

**Simulando um draft:**

```
python main.py simular --rota mid --inimigos "Ahri,Lee Sin" --aliados "Thresh" --bans "Yasuo"
```

Rotas aceitas: `top`, `jg`, `mid`, `adc`, `sup`.

## Como a nota é calculada

Para cada campeão disponível na sua rota:

```
nota = (winrate do campeão na rota − 50%)
     + 1,0 × vantagem contra o adversário de rota
     + 0,5 × vantagem contra cada outro inimigo
     + 0,5 × sinergia com cada aliado
```

- **Vantagem/sinergia** = winrate do campeão naquela situação menos o winrate normal dele.
- **Suavização:** confrontos com poucas partidas são puxados pra perto da média,
  pra que 5 vitórias em 6 jogos não virem "83% de winrate".
- **Rotas dos inimigos** são deduzidas pelos campeões, já que o cliente não as mostra.

A coluna "WR est." é 50% + a nota: uma estimativa de chance de vitória da escolha.
Todos os pesos ficam em `config.py` para você ajustar.

## Arquivos

| Arquivo | O que faz |
|---|---|
| `app.py` | interface gráfica |
| `main.py` | comandos da linha de comando |
| `riot_api.py` | acesso à API da Riot com controle de limite |
| `collector.py` | coleta de partidas de elo alto |
| `database.py` | banco SQLite (`dados/partidas.db`) |
| `stats.py` | contagem de confrontos e sinergias |
| `recommender.py` | o modelo de recomendação |
| `lcu.py` | leitura da seleção de campeões do cliente |
| `champions.py` | nomes dos campeões (Data Dragon) |
| `my_pool.py` | sua lista de campeões (`meus_campeoes.txt`) |
| `updater.py` | atualização automática pelo GitHub |
| `config.py` | servidor, pesos e parâmetros |
