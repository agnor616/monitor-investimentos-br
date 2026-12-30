"""Camada de análise: médias de topo e mínima, sinais de compra e venda."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = ROOT / "data" / "cotacoes.csv"


def carregar() -> pd.DataFrame:
    if not CSV_PATH.exists():
        return pd.DataFrame()
    return pd.read_csv(CSV_PATH, encoding="utf-8")


def ultimas_por_ticker(df: pd.DataFrame, n: int = 30) -> pd.DataFrame:
    """Mantém as últimas N leituras de cada ticker, ordenadas por linha."""
    if df.empty:
        return df
    return df.groupby("ticker", group_keys=False).tail(n).reset_index(drop=True)


def sinais(df: pd.DataFrame, janela: int = 10) -> pd.DataFrame:
    """Calcula médias de topo e mínima e gera sinal de compra/venda por ticker.

    Regras simples e claras:
      - COMPRAR: preço atual <= media das mínimas recentes (ativo perto do fundo)
      - VENDER: preço atual >= media das máximas recentes (ativo perto do topo)
      - AGUARDAR: entre as duas médias
    """
    if df.empty:
        return df

    linhas = []
    for ticker, grupo in df.groupby("ticker", group_keys=False):
        g = grupo.sort_index().tail(janela)
        if len(g) < 2:
            continue

        ultimo = float(g["ultimo"].iloc[-1])
        media_maxima = float(g["maxima"].tail(janela).mean())
        media_minima = float(g["minima"].tail(janela).mean())
        media_preco = float(g["ultimo"].tail(janela).mean())

        if ultimo <= media_minima:
            sinal = "COMPRAR"
        elif ultimo >= media_maxima:
            sinal = "VENDER"
        else:
            sinal = "AGUARDAR"

        variacao_acumulada = round(((ultimo - g["ultimo"].iloc[0]) / g["ultimo"].iloc[0] * 100), 2) if len(g) > 1 else 0.0

        linhas.append({
            "ticker": ticker,
            "nome": g["nome"].iloc[-1],
            "ultimo": round(ultimo, 2),
            "media_topo": round(media_maxima, 2),
            "media_base": round(media_minima, 2),
            "media_preco": round(media_preco, 2),
            "sinal": sinal,
            "variacao_acumulada_pct": variacao_acumulada,
            "leituras": len(g),
        })

    saida = pd.DataFrame(linhas)
    if not saida.empty:
        ordem = {"COMPRAR": 0, "AGUARDAR": 1, "VENDER": 2}
        saida["_ordem"] = saida["sinal"].map(ordem)
        saida = saida.sort_values(["_ordem", "ticker"]).drop(columns="_ordem").reset_index(drop=True)
    return saida


def resumo_geral(df_sinais: pd.DataFrame) -> dict:
    if df_sinais.empty:
        return {"comprar": 0, "vender": 0, "aguardar": 0, "total": 0}
    contagem = df_sinais["sinal"].value_counts().to_dict()
    return {
        "comprar": int(contagem.get("COMPRAR", 0)),
        "vender": int(contagem.get("VENDER", 0)),
        "aguardar": int(contagem.get("AGUARDAR", 0)),
        "total": int(len(df_sinais)),
    }
