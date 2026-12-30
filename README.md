# Monitor de Investimentos — Brasil

Interface web simplificada (Streamlit) que raspa cotações em tempo real do dólar e das principais ações da B3, armazena tudo em um CSV tratado e aponta, por média de topo e média de mínima, os **bons momentos de comprar e vender**.

Repositório: https://github.com/agnor616/monitor-investimentos-br

## O que o projeto faz

- **Raspagem de dados:** busca cotações atuais (preço, abertura, máxima e mínima do dia) do Yahoo Finance para o dólar comercial, Ibovespa e as principais ações brasileiras.
- **Armazenamento tratado:** salva cada leitura em `data/cotacoes.csv`, um arquivo simples, pronto para análise de variação de preços.
- **Sinais de compra e venda:** calcula a média dos topos e a média das mínimas recentes de cada ativo e classifica:
  - 🟢 **COMPRAR** — preço na ou abaixo da média das mínimas (ativo perto do fundo);
  - 🔴 **VENDER** — preço na ou acima da média dos topos (ativo perto do topo);
  - 🟡 **AGUARDAR** — preço entre as duas médias.
- **Interface simplificada:** tabela de sinais, gráfico de variação por ativo e botão para baixar o CSV completo.

## De onde vêm os dados

Todas as cotações vêm do **Yahoo Finance** via biblioteca `yfinance` (gratuita, sem chave de API). Os ativos rastreados por padrão são:

| Ticker | Ativo |
|---|---|
| `BRL=X` | Dólar Comercial (USD/BRL) |
| `^BVSP` | Ibovespa |
| `VALE3.SA` | Vale |
| `PETR4.SA` | Petrobras PN |
| `ITUB4.SA` | Itaú Unibanco PN |
| `BBDC4.SA` | Bradesco PN |
| `ABEV3.SA` | Ambev |
| `WEGE3.SA` | WEG |
| `SUZB3.SA` | Suzano |
| `MGLU3.SA` | Magazine Luiza |

Você pode alterar a lista em `src/coleta.py` (`ATIVOS_PADRAO`).

## Como instalar e rodar

### Opção 1: script rápido (recomendado)

```bash
chmod +x run.sh
./run.sh
```

O script cria o ambiente virtual, instala as dependências, coleta as cotações iniciais e inicia a interface.

### Opção 2: passo a passo

```bash
python3 -m venv ~/.venvs/ml
~/.venvs/ml/bin/pip install -r requirements.txt

# Primeira coleta de cotações
~/.venvs/ml/bin/python -m src.coleta

# Iniciar a interface web
~/.venvs/ml/bin/streamlit run app.py
```

Abra `http://localhost:8501`. Clique em **"Atualizar cotações agora"** para buscar os preços atuais e salvar no CSV. Cada clique acrescenta uma nova linha ao histórico de cada ativo, permitindo acompanhar a variação ao longo do tempo.

## Estrutura do projeto

| Arquivo | Função |
|---|---|
| `app.py` | Interface Streamlit com tabela de sinais, gráfico de variação e controles de coleta |
| `src/coleta.py` | Raspagem de cotações sob demanda e gravação no CSV tratado |
| `src/coleta_continuo.py` | Coletor em loop contínuo (acumula leituras no CSV a cada N segundos) |
| `src/analise.py` | Médias de topo/mínima e geração de sinais de compra/venda |
| `data/cotacoes.csv` | Histórico coletado (gerado na primeira execução) |
| `requirements.txt` | Dependências Python |
| `run.sh` | Script rápido de inicialização |

## Como funciona a lógica de compra e venda

A análise usa a janela de leituras mais recentes (padrão: 10):

- **Média do topo** = média das máximas diárias recentes do ativo.
- **Média da mínima** = média das mínimas diárias recentes do ativo.
- **COMPRAR:** preço atual ≤ média da mínima → ativo está perto do fundo recente.
- **VENDER:** preço atual ≥ média do topo → ativo está perto do topo recente.
- **AGUARDAR:** preço entre as duas médias → sem sinal claro.

Esses parâmetros são simples, transparentes e fáceis de ajustar em `src/analise.py`.

## Coleta contínua (rotina automática)

Como as cotações mudam ao longo do dia, o projeto inclui um coletor contínuo (`src/coleta_continuo.py`) que roda em loop e acumula leituras no CSV a cada intervalo definido. Na interface você encontra:

- **▶️ Iniciar coleta automática** — começa a coletar cotações a cada N segundos (padrão: 60s) em background, acumulando histórico no `data/cotacoes.csv`.
- **⏹️ Parar coleta automática** — encerra o loop quando não precisar mais.

Cada linha gravada inclui um `timestamp`, então você pode analisar variação de preços ao longo do tempo e identificar padrões de compra e venda com base em histórico real, não apenas na cotação do momento.

## CSV tratado para análise

O arquivo `data/cotacoes.csv` guarda, por leitura:

`timestamp, ticker, nome, ultimo, abertura, maxima, minima, variacao_dia`

Pode ser aberto direto no Excel, Google Planilhas ou qualquer ferramenta de análise de dados para estudar variação de preços e encontrar padrões de compra e venda.

---

> Ferramenta de apoio à decisão. Não constitui recomendação de investimento. Cotações podem ter atraso dependendo da fonte.
