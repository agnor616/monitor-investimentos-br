"""Camada de coleta: busca cotações no Yahoo Finance e mantém um CSV tratado e consistente.

Garantias:
- Todo registro salvo tem `timestamp` (migra CSVs antigos que não tinham a coluna).
- Gravação atômica e protegida por lock (segura para uso por thread e botão ao mesmo tempo).
- Nenhum ticker inválido derruba o lote inteiro: falhas são reportadas individualmente.
"""

from __future__ import annotations

import json
import math
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Iterable

import pandas as pd
import yfinance as yf

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
CSV_PATH = DATA_DIR / "cotacoes.csv"
CARTEIRA_PATH = DATA_DIR / "carteira.json"

COLUNAS_CSV = [
    "timestamp",
    "ticker",
    "nome",
    "ultimo",
    "abertura",
    "maxima",
    "minima",
    "variacao_dia",
]

# Carteira brasileira padrão: dólar, Ibovespa e as principais ações da B3
ATIVOS_PADRAO = [
    "BRL=X",     # Dólar comercial (USD/BRL)
    "^BVSP",     # Ibovespa
    "VALE3.SA",  # Vale
    "PETR4.SA",  # Petrobras PN
    "ITUB4.SA",  # Itaú Unibanco PN
    "BBDC4.SA",  # Bradesco PN
    "ABEV3.SA",  # Ambev
    "WEGE3.SA",  # WEG
    "SUZB3.SA",  # Suzano
    "MGLU3.SA",  # Magazine Luiza
]

# Catálogo para facilitar a escolha na interface: ticker -> nome amigável
CATALOGO_ATIVOS = {
    "BRL=X": "Dólar Comercial (USD/BRL)",
    "EURBRL=X": "Euro Comercial (EUR/BRL)",
    "^BVSP": "Ibovespa",
    "VALE3.SA": "Vale (VALE3)",
    "PETR4.SA": "Petrobras PN (PETR4)",
    "ITUB4.SA": "Itaú Unibanco PN (ITUB4)",
    "BBDC4.SA": "Bradesco PN (BBDC4)",
    "BBAS3.SA": "Banco do Brasil (BBAS3)",
    "ABEV3.SA": "Ambev (ABEV3)",
    "WEGE3.SA": "WEG (WEGE3)",
    "SUZB3.SA": "Suzano (SUZB3)",
    "MGLU3.SA": "Magazine Luiza (MGLU3)",
    "RENT3.SA": "Localiza (RENT3)",
    "PRIO3.SA": "PRIO (PRIO3)",
    "TAEE11.SA": "Taesa (TAEE11)",
    "EGIE3.SA": "Engie Brasil (EGIE3)",
    "BTC-USD": "Bitcoin (BTC/USD)",
}

_LOCK_CSV = threading.RLock()  # RLock: _anexar_ao_csv chama salvar_csv na mesma thread


def normalizar_ticker(ticker: str) -> str:
    """Normaliza entradas do usuário para o formato esperado pelo Yahoo Finance.

    Exemplos:
        'usd brl' -> 'BRL=X'   | 'ibov'  -> '^BVSP'
        'vale3'   -> 'VALE3.SA' | 'BTC USD' -> 'BTC-USD'
    """
    t = ticker.strip().upper()
    apelidos = {
        "USD BRL": "BRL=X",
        "USDBRL": "BRL=X",
        "USD/BRL": "BRL=X",
        "DOLAR": "BRL=X",
        "DÓLAR": "BRL=X",
        "IBOV": "^BVSP",
        "IBOVESPA": "^BVSP",
        "EUR BRL": "EURBRL=X",
        "EURBRL": "EURBRL=X",
        "EURO": "EURBRL=X",
    }
    if t in apelidos:
        return apelidos[t]
    if " " in t:
        t = t.replace(" ", "-")
    # Código padrão B3 (ex.: VALE3, PETR4, TAEE11) sem sufixo -> adiciona .SA
    partes_letras = t.rstrip("0123456789")
    numeros = t[len(partes_letras):]
    if (
        t not in ("BRL=X", "EURBRL=X")
        and "." not in t
        and partes_letras.isalpha()
        and len(partes_letras) == 4
        and numeros.isdigit()
        and len(numeros) in (1, 2)
    ):
        return f"{t}.SA"
    return t


def _nome_amigavel(ticker: str) -> str:
    return CATALOGO_ATIVOS.get(ticker, ticker)


def unidade_ativo(ticker: str) -> str:
    """Unidade de cotação exibida ao usuário ('R$', 'pts' ou 'US$')."""
    t = normalizar_ticker(ticker)
    if t.startswith("^"):
        return "pts"
    if t.endswith("-USD"):
        return "US$"
    return "R$"


def _numero_ou_none(valor) -> float | None:
    try:
        if valor is None:
            return None
        f = float(valor)
        if math.isnan(f) or math.isinf(f):
            return None
        return f
    except (TypeError, ValueError):
        return None


def _info_get(info, chave: str):
    if info is None:
        return None
    try:
        if hasattr(info, "get"):
            val = info.get(chave)
            if val is not None:
                return val
    except Exception:
        pass
    try:
        return getattr(info, chave, None)
    except Exception:
        return None


def _buscar_um(ticker: str) -> dict:
    """Busca os dados de um único ticker com fallbacks robustos.

    Usa `history` (candle diário atual) como fonte principal — evita o aviso de
    depreciação de `fast_info` no yfinance 1.x e fornece o fechamento anterior real
    para calcular a variação do dia. Se `history` falhar, tenta `fast_info`.
    """
    import warnings

    ativo = yf.Ticker(ticker)
    ultimo = abertura = maxima = minima = referencia_var = None

    try:
        hist = ativo.history(period="5d", interval="1d")
    except Exception:
        hist = None

    if hist is not None and not hist.empty and "Close" in hist.columns:
        fechamentos = hist["Close"].dropna()
        if not fechamentos.empty:
            ultimo = _numero_ou_none(fechamentos.iloc[-1])
            ultima_linha = hist.loc[fechamentos.index[-1]]
            abertura = _numero_ou_none(ultima_linha.get("Open")) or ultimo
            maxima = _numero_ou_none(ultima_linha.get("High")) or ultimo
            minima = _numero_ou_none(ultima_linha.get("Low")) or ultimo
            if len(fechamentos) >= 2:
                anterior = _numero_ou_none(fechamentos.iloc[-2])
                if anterior and anterior > 0:
                    referencia_var = anterior

    if ultimo is None:
        # Fallback: fast_info (suprimindo DeprecationWarning de versões novas do yfinance)
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", DeprecationWarning)
                info = ativo.fast_info
            ultimo = _numero_ou_none(_info_get(info, "last_price"))
            abertura = abertura or _numero_ou_none(_info_get(info, "open"))
            maxima = maxima or _numero_ou_none(_info_get(info, "day_high"))
            minima = minima or _numero_ou_none(_info_get(info, "day_low"))
        except Exception:
            pass

    if ultimo is None:
        raise ValueError("cotação indisponível no Yahoo Finance")

    abertura = abertura if abertura is not None else ultimo
    maxima = maxima if maxima is not None else max(ultimo, abertura)
    minima = minima if minima is not None else min(ultimo, abertura)
    # Garante consistência interna (máxima >= preço >= mínima)
    maxima = max(maxima, ultimo, abertura)
    minima = min(minima, ultimo, abertura)

    base_var = referencia_var if referencia_var is not None else abertura
    variacao_dia = ((ultimo - base_var) / base_var * 100) if base_var else 0.0
    casas = 4 if ultimo < 1 else 2

    return {
        "ticker": ticker,
        "nome": _nome_amigavel(ticker),
        "ultimo": round(ultimo, casas),
        "abertura": round(abertura, casas),
        "maxima": round(maxima, casas),
        "minima": round(minima, casas),
        "variacao_dia": round(variacao_dia, 2),
    }


def _dataframe_vazio() -> pd.DataFrame:
    return pd.DataFrame(columns=COLUNAS_CSV)


def ler_csv(caminho: str | Path | None = None) -> pd.DataFrame:
    """Lê o CSV tratado garantindo o schema oficial e ordenação cronológica.

    CSVs antigos sem a coluna `timestamp` são migrados na leitura usando a data
    de modificação do arquivo como referência.
    """
    path = Path(caminho) if caminho is not None else CSV_PATH
    if not path.exists() or path.stat().st_size == 0:
        return _dataframe_vazio()

    df = pd.read_csv(path, encoding="utf-8")
    if df.empty:
        return _dataframe_vazio()

    try:
        mtime = datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
    except OSError:
        mtime = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    if "timestamp" not in df.columns:
        df["timestamp"] = mtime
    else:
        df["timestamp"] = df["timestamp"].fillna(mtime)

    for col in COLUNAS_CSV:
        if col not in df.columns:
            df[col] = None

    for col in ("ultimo", "abertura", "maxima", "minima", "variacao_dia"):
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df["ticker"] = df["ticker"].astype(str).str.strip()
    df = df.dropna(subset=["ultimo"])
    df = df[df["ticker"].ne("") & df["ticker"].ne("nan")]
    df = df[COLUNAS_CSV].sort_values("timestamp", kind="mergesort").reset_index(drop=True)
    return df


def salvar_csv(df: pd.DataFrame, caminho: str | Path | None = None) -> None:
    """Grava o CSV de forma atômica (arquivo temporário + rename), evitando corrupção."""
    path = Path(caminho) if caminho is not None else CSV_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK_CSV:
        tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        try:
            df[COLUNAS_CSV].to_csv(tmp, index=False, encoding="utf-8")
            os.replace(tmp, path)
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass


def _anexar_ao_csv(novas: pd.DataFrame, caminho: str | Path | None = None) -> None:
    """Acrescenta novas leituras ao CSV de forma segura contra concorrência."""
    path = Path(caminho) if caminho is not None else CSV_PATH
    with _LOCK_CSV:
        historico = ler_csv(path)
        combinado = pd.concat([historico, novas[COLUNAS_CSV]], ignore_index=True)
        # Remove apenas duplicatas exatas de (timestamp, ticker) — ex.: duplo clique no mesmo segundo
        combinado = combinado.drop_duplicates(subset=["timestamp", "ticker"], keep="last")
        combinado = combinado.sort_values("timestamp", kind="mergesort").reset_index(drop=True)
        salvar_csv(combinado, path)


def buscar_cotacoes_detalhado(
    tickers: Iterable[str] | None = None,
    salvar: bool = True,
    caminho: str | Path | None = None,
) -> tuple[pd.DataFrame, dict[str, str]]:
    """Busca cotações e retorna (DataFrame tratado, dicionário de erros por ticker)."""
    entrada = tickers if tickers is not None else ATIVOS_PADRAO
    lista = list(dict.fromkeys(normalizar_ticker(t) for t in entrada if t and t.strip()))
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    linhas = []
    erros: dict[str, str] = {}

    def _tarefa(t: str) -> tuple[str, dict | None, str | None]:
        try:
            return t, _buscar_um(t), None
        except Exception as exc:  # rede externa / ticker inválido
            return t, None, str(exc)

    # Busca paralela: os ~10 ativos da carteira carregam juntos em ~1 segundo
    if len(lista) == 1:
        resultados = [_tarefa(lista[0])]
    elif lista:
        with ThreadPoolExecutor(max_workers=min(8, len(lista))) as executor:
            resultados = list(executor.map(_tarefa, lista))
    else:
        resultados = []

    for ticker, item, erro_msg in resultados:
        if item is not None:
            item["timestamp"] = timestamp
            linhas.append(item)
        else:
            erros[ticker] = erro_msg or "erro desconhecido"

    df = pd.DataFrame(linhas)
    if not df.empty:
        df = df[COLUNAS_CSV].reset_index(drop=True)
        if salvar:
            _anexar_ao_csv(df, caminho)
    else:
        df = _dataframe_vazio()
    return df, erros


def buscar_cotacoes(
    tickers: Iterable[str] | None = None,
    salvar: bool = True,
    caminho: str | Path | None = None,
) -> pd.DataFrame:
    """Busca cotações, salva no CSV (opcional) e retorna o DataFrame tratado."""
    df, _ = buscar_cotacoes_detalhado(tickers, salvar=salvar, caminho=caminho)
    return df


def buscar_historico_diario(
    tickers: Iterable[str] | None = None,
    periodo: str = "3mo",
) -> tuple[pd.DataFrame, dict[str, str]]:
    """Busca candles diários históricos (Yahoo Finance) para análise de topo/mínima.

    Útil porque as leituras manuais levam tempo para acumular, enquanto o histórico
    diário já fornece meses de máximas e mínimas reais imediatamente.
    """
    periodos_validos = {"1mo", "3mo", "6mo", "1y"}
    if periodo not in periodos_validos:
        periodo = "3mo"

    entrada = tickers if tickers is not None else ATIVOS_PADRAO
    lista = list(dict.fromkeys(normalizar_ticker(t) for t in entrada if t and t.strip()))

    def _historico_um(ticker: str) -> list[dict]:
        hist = yf.Ticker(ticker).history(period=periodo, interval="1d")
        if hist is None or hist.empty:
            raise ValueError("histórico vazio no Yahoo Finance")
        saida = []
        fech_anterior = None
        for idx, row in hist.iterrows():
            fech = _numero_ou_none(row.get("Close"))
            if fech is None:
                continue
            abert = _numero_ou_none(row.get("Open")) or fech
            maxi = _numero_ou_none(row.get("High")) or fech
            mini = _numero_ou_none(row.get("Low")) or fech
            ts = pd.Timestamp(idx).strftime("%Y-%m-%d %H:%M:%S")
            casas = 4 if fech < 1 else 2
            base_var = fech_anterior if fech_anterior else abert
            var = ((fech - base_var) / base_var * 100) if base_var else 0.0
            saida.append({
                "timestamp": ts,
                "ticker": ticker,
                "nome": _nome_amigavel(ticker),
                "ultimo": round(fech, casas),
                "abertura": round(abert, casas),
                "maxima": round(max(maxi, fech), casas),
                "minima": round(min(mini, fech), casas),
                "variacao_dia": round(var, 2),
            })
            fech_anterior = fech
        if not saida:
            raise ValueError("histórico sem preços válidos")
        return saida

    linhas = []
    erros: dict[str, str] = {}

    def _tarefa_h(t: str):
        try:
            return t, _historico_um(t), None
        except Exception as exc:
            return t, [], str(exc)

    if len(lista) == 1:
        res_h = [_tarefa_h(lista[0])]
    elif lista:
        with ThreadPoolExecutor(max_workers=min(8, len(lista))) as executor:
            res_h = list(executor.map(_tarefa_h, lista))
    else:
        res_h = []

    for _t, regs, msg_erro in res_h:
        linhas.extend(regs)
        if msg_erro is not None:
            erros[_t] = msg_erro

    df = pd.DataFrame(linhas, columns=COLUNAS_CSV)
    if not df.empty:
        df = df.sort_values("timestamp", kind="mergesort").reset_index(drop=True)
    return df, erros


def carregar_carteira(caminho: str | Path | None = None) -> list[str]:
    """Carrega a carteira escolhida pelo usuário (ou a carteira padrão)."""
    path = Path(caminho) if caminho is not None else CARTEIRA_PATH
    if not path.exists():
        return list(ATIVOS_PADRAO)
    try:
        dados = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(dados, list) and dados:
            return list(dict.fromkeys(normalizar_ticker(str(t)) for t in dados if str(t).strip()))
    except (ValueError, OSError):
        pass
    return list(ATIVOS_PADRAO)


def salvar_carteira(tickers: Iterable[str], caminho: str | Path | None = None) -> list[str]:
    """Salva a carteira do usuário em JSON."""
    path = Path(caminho) if caminho is not None else CARTEIRA_PATH
    lista = list(dict.fromkeys(normalizar_ticker(t) for t in tickers if t and t.strip()))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(lista, ensure_ascii=False, indent=2), encoding="utf-8")
    return lista


if __name__ == "__main__":
    df = buscar_cotacoes()
    print(df.to_string(index=False))
