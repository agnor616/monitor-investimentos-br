# Monitor de Investimentos — Brasil

Interface web (Streamlit) que busca cotações em tempo real do dólar, Ibovespa, cripto e das principais ações da B3 no **Yahoo Finance**, grava um histórico tratado em CSV e aponta, por **média de topo e média de mínima**, os momentos de **comprar, vender ou aguardar**.

Repositório: https://github.com/agnor616/monitor-investimentos-br

## Funcionalidades

- **Cotações atuais via Yahoo Finance** (`yfinance`, sem chave de API): preço atual, abertura, máxima e mínima do dia e variação diária (calculada contra o **fechamento anterior**, padrão do mercado). As buscas são feitas **em paralelo** (carteira de 10 ativos carrega em ~1,5s).
- **Sinais claros e transparentes:**
  - 🟢 **COMPRAR** — preço na ou abaixo da média das mínimas (perto do fundo recente);
  - 🔴 **VENDER** — preço na ou acima da média das máximas (perto do topo recente);
  - 🟡 **AGUARDAR** — preço entre as duas médias (ou banda sem amplitude).
- **Duas bases de cálculo para os sinais:**
  - **Candles diários (Yahoo)** *(padrão)* — usa as máximas e mínimas diárias reais de negociação dos últimos 1, 3, 6 ou 12 meses. Entrega sinais confiáveis imediatamente, sem precisar esperar horas de coleta intradiária.
  - **Leituras coletadas (CSV)** — usa o histórico que você acumula localmente em `data/cotacoes.csv`.
- **Posição na banda (0% a 100%)** e **variação acumulada na janela** para enxergar o quão perto cada ativo está de um sinal.
- **Carteira personalizável:** escolha na barra lateral entre um catálogo de ativos (ações B3, dólar, euro, Ibovespa, Bitcoin) ou digite qualquer ticker (ex.: `BBAS3`, `RENT3`, `BTC-USD`). A carteira fica salva em `data/carteira.json`.
  - Digitação inteligente: `vale3` vira `VALE3.SA` automaticamente; `dolar` ou `usd brl` vira `BRL=X`; `ibov` vira `^BVSP`.
- **Coleta automática em background:**
  - Roda em uma thread gerenciada no processo (funciona em várias abas ao mesmo tempo).
  - Parada imediata e segura (`threading.Event`, sem travar esperando o timer).
  - Auto-atualização da tela opcional enquanto a coleta roda.
- **Coletor standalone (CLI):** `python -m src.coleta_continuo --intervalo 60` também funciona direto no terminal, encerrando de forma limpa com `Ctrl+C`.
- **CSV íntegro e consistente:**
  - Toda linha tem `timestamp` (CSVs antigos sem a coluna são migrados automaticamente na leitura).
  - Gravação **atômica** e protegida por lock contra escrita concorrente.
  - Cada coleta grava **uma única vez** (sem linhas duplicadas ou com timestamp nulo).
- **Gráficos comparativos bem escalonados:**
  - Modo **Variação (%) comparativa**: compara a performance de Ibovespa (~168 mil pontos), dólar (~R$ 5,60) e ações (~R$ 15 a 60) na mesma escala percentual.
  - Modo **Preço nominal por ativo**: evolução detalhada de um ativo específico.
- **Filtro de histórico por ticker e exportação CSV** compatível com Excel (`UTF-8` com BOM).
- **Resiliência a falhas de rede/tickers:** se um ticker falhar ou o Yahoo estiver instável, os demais continuam sendo coletados e os erros são exibidos de forma clara, sem derrubar o app.
- **21 testes automatizados com `pytest`** cobrindo coleta, CSV, sinais e threads de background.

## Telas da aplicação

### Painel de sinais e cotações
![Painel de sinais](docs/painel.png)

### Gráficos de evolução
![Gráficos](docs/graficos.png)

## De onde vêm os dados

Todas as cotações vêm do **Yahoo Finance** via `yfinance` (gratuito, sem chave de API). A carteira padrão contém:

| Ticker | Ativo | Unidade exibida |
|---|---|---|
| `BRL=X` | Dólar Comercial (USD/BRL) | R$ |
| `^BVSP` | Ibovespa | pts |
| `VALE3.SA` | Vale ON | R$ |
| `PETR4.SA` | Petrobras PN | R$ |
| `ITUB4.SA` | Itaú Unibanco PN | R$ |
| `BBDC4.SA` | Bradesco PN | R$ |
| `ABEV3.SA` | Ambev ON | R$ |
| `WEGE3.SA` | WEG ON | R$ |
| `SUZB3.SA` | Suzano ON | R$ |
| `MGLU3.SA` | Magazine Luiza ON | R$ |

> A unidade é tratada corretamente na tabela e nos gráficos (Ibovespa em **pts**, ações e câmbio em **R$**). Cotações de mercado podem ter atraso conforme a fonte.

## Como instalar e rodar

Requisitos: **Python 3.10+** e conexão com a internet (para buscar as cotações).

### Opção 1: script rápido (recomendado)

```bash
git clone https://github.com/agnor616/monitor-investimentos-br.git
cd monitor-investimentos-br
chmod +x run.sh
./run.sh
```

O `run.sh` cria automaticamente o ambiente virtual em `.venv` (pasta local do projeto), instala as dependências, faz uma coleta inicial (se ainda não houver CSV) e inicia a interface em `http://localhost:8501`.

Para usar outra porta ou outro ambiente virtual:

```bash
PORT=8503 ./run.sh
# ou reutilizando um venv existente:
VENV_DIR=~/.venvs/ml PORT=8503 ./run.sh
```

### Opção 2: passo a passo

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Primeira coleta manual (opcional — também pode ser feita pelo botão na interface)
python -m src.coleta

# Iniciar a interface web
streamlit run app.py
```

Abra `http://localhost:8501`.

## Rodando os testes

```bash
pip install -r requirements-dev.txt
pytest -v
```

Os testes cobrem:
- normalização de tickers e detecção de unidade;
- gravação única com timestamp, migração de CSV antigo e integridade sob escrita concorrente;
- fallback para candles diários quando `fast_info` vem incompleto;
- regras de sinal (`COMPRAR`, `VENDER`, `AGUARDAR`) e casos de banda plana;
- execução do `loop_coletor` em **thread secundária** (sem erro de `signal.signal`), parada rápida via `Event` e gerenciamento de ciclo de vida da thread (`GerenciadorColetor`).

### Ativando CI no GitHub Actions (opcional)

Se quiser rodar os testes automaticamente no GitHub a cada push, crie o arquivo `.github/workflows/testes.yml` diretamente pelo site do GitHub (**Add file → Create new file**, pois criar workflows exige o escopo `workflow` no token OAuth) colando:

<details>
<summary>Ver conteúdo do testes.yml</summary>

```yaml
name: Testes

on:
  push:
    branches: [master, main]
  pull_request:

jobs:
  pytest:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - name: Instalar dependências
        run: |
          python -m pip install --upgrade pip
          pip install -r requirements-dev.txt
      - name: Rodar testes
        run: python -m pytest -q
```

</details>

## Estrutura do projeto

| Arquivo | Função |
|---|---|
| `app.py` | Interface Streamlit (carteira, sinais, gráficos, histórico e controles) |
| `src/coleta.py` | Busca no Yahoo Finance, normalização de tickers, CSV atômico e `carteira.json` |
| `src/coleta_continuo.py` | Loop contínuo (`loop_coletor`), gerenciador de thread (`GerenciadorColetor`) e CLI |
| `src/analise.py` | Médias de topo/mínima, sinais de compra/venda, resumo e posição na banda |
| `.streamlit/config.toml` | Tema claro e configurações do servidor Streamlit |
| `tests/` | Testes automatizados (`pytest`, 21 testes) |
| `docs/` | Capturas de tela da interface |
| `pytest.ini` / `requirements-dev.txt` | Configuração e dependências de teste |
| `data/cotacoes.csv` | Histórico coletado *(gerado em execução, não versionado)* |
| `data/carteira.json` | Carteira personalizada do usuário *(gerada em execução, não versionada)* |
| `run.sh` | Script rápido de inicialização |
| `requirements.txt` / `requirements-dev.txt` | Dependências de produção e de desenvolvimento |

## Como funciona a lógica de compra e venda

Para cada ativo, na janela dos últimos **N** períodos (padrão: 10):

- **Média do topo (`media_topo`)** = média das máximas (`maxima`) na janela.
- **Média da base (`media_base`)** = média das mínimas (`minima`) na janela.
- **COMPRAR:** `preço atual <= média_base` (e a banda tem amplitude).
- **VENDER:** `preço atual >= média_topo` (e a banda tem amplitude).
- **AGUARDAR:** entre as duas médias — inclusive quando `media_topo == media_base` (evita falso sinal em mercado lateralizado parado).
- **Posição na banda:** `(preço - média_base) / (média_topo - média_base) × 100` — valores abaixo de 0% indicam preço abaixo do suporte médio; acima de 100%, acima da resistência média.

## Coleta contínua

Há duas formas de rodar a coleta contínua:

1. **Pela interface:** barra lateral → **▶️ Iniciar coleta automática**, escolhendo o intervalo (15s a 5 min). O estado da thread é compartilhado no processo, então abrir outra aba do navegador mostra corretamente que a coleta está ativa. Para encerrar, clique em **⏹️ Parar coleta automática**.
2. **Pelo terminal (processo separado do Streamlit):**

   ```bash
   python -m src.coleta_continuo --intervalo 60
   ```

   O coletor roda em foreground, imprime cada ciclo e pode ser parado com `Ctrl+C` (tratamento de `SIGINT`/`SIGTERM` registrado apenas na thread principal, onde o Python permite).

## Formato do CSV tratado

Arquivo: `data/cotacoes.csv` (codificação UTF-8, separador `,`)

```text
timestamp,ticker,nome,ultimo,abertura,maxima,minima,variacao_dia
2026-12-30 10:15:32,BRL=X,Dólar Comercial (USD/BRL),5.6543,5.6400,5.6700,5.6300,0.25
2026-12-30 10:15:32,^BVSP,Ibovespa,168512.30,168100.00,168900.00,167800.00,0.25
```

---

> **Aviso:** ferramenta educacional de apoio à análise. Não constitui recomendação de investimento, oferta ou solicitação de compra/venda de valores mobiliários.
