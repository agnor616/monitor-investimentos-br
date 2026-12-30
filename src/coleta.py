"""Camada de coleta: busca cotações atuais no Yahoo Finance e armazena em CSV tratado."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

import pandas as pd
import yfinance as yf

ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = ROOT / "data" / "cotacoes.csv"

# Carteira brasileira padrão: dólar, Ibovespa e as principais ações da B3
ATIVOS_PADRAO = [
    "USD BRL",        # Dólar comercial
    "^BVSP",          # Ibovespa
    "VALE3.SA",       # Vale
    "PETR4.SA",       # Petrobras PN
    "ITUB4.SA",       # Itaú Unibanco PN
    "BBDC4.SA",       # Bradesco PN
    "ABEV3.SA",       # Ambev
    "WEGE3.SA",       # WEG
    "SUZB3.SA",       # Suzano
    "MGLU3.SA",       # Magazine Luiza
]


def normalizar_ticker(ticker: str) -> str:
    t = ticker.strip().upper()
    if t == "USD BRL":
        return "BRL=X"
    if " " in t:
        return t.replace(" ", "-")
    return t


def buscar_cotacoes(tickers: Iterable[str] | None = None) -> pd.DataFrame:
    """Busca cotação atual de cada ticker e retorna DataFrame tratado."""
    lista = [normalizar_ticker(t) for t in (tickers or ATIVOS_PADRAO)]
    linhas = []

    for t in lista:
        try:
            ativo = yf.Ticker(t)
            info = ativo.fast_info
            ultimo = info.get("last_price")
            if ultimo is None:
                hist = ativo.history(period="1d")
                if hist.empty:
                    continue
                ultimo = float(hist["Close"].iloc[-1])
                abertura = float(hist["Open"].iloc[-1])
                maxima = float(hist["High"].iloc[-1])
                minima = float(hist["Low"].iloc[-1])
            else:
                abertura = float(info.get("open", ultimo))
                maxima = float(info.get("day_high", ultimo))
                minima = float(info.get("day_low", ultimo))

            linhas.append({
                "ticker": t,
                "nome": _nome_amigavel(t),
                "ultimo": round(float(ultimo), 2),
                "abertura": round(abertura, 2),
                "maxima": round(maxima, 2),
                "minima": round(minima, 2),
                "variacao_dia": round(((float(ultimo) - abertura) / abertura * 100) if abertura else 0, 2),
            })
        except Exception as exc:  # pragma: no cover - rede externa
            print(f"[coleta] falha em {t}: {exc}")

    df = pd.DataFrame(linhas)
    if not df.empty:
        df = df.sort_values("ticker").reset_index(drop=True)
        _salvar(df)
    return df


def _salvar(df: pd.DataFrame) -> None:
    """Acrescenta a linha ao histórico CSV (ou cria o arquivo)."""
    CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    if CSV_PATH.exists():
        historico = pd.read_csv(CSV_PATH)
        historico = pd.concat([historico, df], ignore_index=True)
    else:
        historico = df
    historico.to_csv(CSV_PATH, index=False, encoding="utf-8")


def historico() -> pd.DataFrame:
    if not CSV_PATH.exists():
        return pd.DataFrame()
    return pd.read_csv(CSV_PATH, encoding="utf-8")


def _nome_amigavel(ticker: str):
    nomes = {
        "BRL=X": "Dólar Comercial (USD/BRL)",
        "^BVSP": "Ibovespa",
        "VALE3.SA": "Vale (VALE3)",
        "PETR4.SA": "Petrobras PN (PETR4)",
        "ITUB4.SA": "Itaú Unibanco PN (ITUB4)",
        "BBDC4.SA": "Bradesco PN (BBDC4)",
        "ABEV3.SA": "Ambev (ABEV3)",
        "WEGE3.SA": "WEG (WEGE3)",
        "SUZB3.SA": "Suzano (SUZB3)",
        "MGLU3.SA": "Magazine Luiza (MGLU3)",
    }
    return nomes.get(ticker, ticker)


if __name__ == "__main__":
    df = buscar_cotacoes()
    print(df.to_string(index=False))
