"""Camada de análise: médias de topo e mínima, sinais de compra/venda e posição na banda."""

from __future__ import annotations

import pandas as pd

from src.coleta import COLUNAS_CSV, CSV_PATH, ler_csv, unidade_ativo

COLUNAS_SINAIS = [
    "ticker",
    "nome",
    "ultimo",
    "media_topo",
    "media_base",
    "media_preco",
    "sinal",
    "posicao_banda_pct",
    "variacao_acumulada_pct",
    "leituras",
    "unidade",
]


def carregar(caminho=None) -> pd.DataFrame:
    """Carrega o CSV tratado com schema garantido e ordenado por timestamp."""
    caminho = CSV_PATH if caminho is None else caminho
    return ler_csv(caminho)


def _ordenar_grupo(grupo: pd.DataFrame) -> pd.DataFrame:
    if "timestamp" in grupo.columns and grupo["timestamp"].notna().any():
        return grupo.sort_values("timestamp", kind="mergesort")
    return grupo.sort_index()


def ultimas_por_ticker(df: pd.DataFrame, n: int = 30) -> pd.DataFrame:
    """Mantém as últimas N leituras de cada ticker, em ordem cronológica."""
    if df is None or df.empty:
        return df if df is not None else pd.DataFrame(columns=COLUNAS_CSV)
    ordenado = _ordenar_grupo(df)
    return ordenado.groupby("ticker", group_keys=False, sort=True).tail(n).reset_index(drop=True)


def sinais(df: pd.DataFrame, janela: int = 10) -> pd.DataFrame:
    """Calcula médias de topo e mínima e gera sinal por ticker.

    Regras:
      - COMPRAR: preço atual <= média das mínimas recentes (perto do fundo)
      - VENDER:  preço atual >= média das máximas recentes (perto do topo)
      - AGUARDAR: entre as duas médias (ou banda sem amplitude)

    A coluna `posicao_banda_pct` mostra onde o preço está entre a média da mínima (0%)
    e a média do topo (100%), ajudando a enxergar o quão perto está de um sinal.
    """
    if df is None or df.empty:
        return pd.DataFrame(columns=COLUNAS_SINAIS)

    janela = max(1, int(janela))
    linhas = []
    for ticker, grupo in df.groupby("ticker", sort=True):
        g = _ordenar_grupo(grupo).tail(janela)
        if g.empty:
            continue

        ultimo = float(g["ultimo"].iloc[-1])
        media_maxima = float(g["maxima"].mean())
        media_minima = float(g["minima"].mean())
        media_preco = float(g["ultimo"].mean())

        if media_maxima <= media_minima:
            sinal = "AGUARDAR"
            posicao = 50.0
        else:
            posicao = (ultimo - media_minima) / (media_maxima - media_minima) * 100
            if ultimo <= media_minima:
                sinal = "COMPRAR"
            elif ultimo >= media_maxima:
                sinal = "VENDER"
            else:
                sinal = "AGUARDAR"

        primeiro = float(g["ultimo"].iloc[0])
        variacao_acumulada = ((ultimo - primeiro) / primeiro * 100) if primeiro else 0.0

        linhas.append({
            "ticker": ticker,
            "nome": str(g["nome"].iloc[-1]) if pd.notna(g["nome"].iloc[-1]) else ticker,
            "ultimo": round(ultimo, 2),
            "media_topo": round(media_maxima, 2),
            "media_base": round(media_minima, 2),
            "media_preco": round(media_preco, 2),
            "sinal": sinal,
            "posicao_banda_pct": round(posicao, 1),
            "variacao_acumulada_pct": round(variacao_acumulada, 2),
            "leituras": int(len(g)),
            "unidade": unidade_ativo(ticker),
        })

    saida = pd.DataFrame(linhas, columns=COLUNAS_SINAIS)
    if not saida.empty:
        ordem = {"COMPRAR": 0, "AGUARDAR": 1, "VENDER": 2}
        saida["_ordem"] = saida["sinal"].map(ordem)
        saida = saida.sort_values(["_ordem", "ticker"]).drop(columns="_ordem").reset_index(drop=True)
    return saida


def resumo_geral(df_sinais: pd.DataFrame) -> dict:
    if df_sinais is None or df_sinais.empty:
        return {"comprar": 0, "vender": 0, "aguardar": 0, "total": 0}
    contagem = df_sinais["sinal"].value_counts().to_dict()
    return {
        "comprar": int(contagem.get("COMPRAR", 0)),
        "vender": int(contagem.get("VENDER", 0)),
        "aguardar": int(contagem.get("AGUARDAR", 0)),
        "total": int(len(df_sinais)),
    }


def formatar_preco(valor: float, unidade: str) -> str:
    """Formata preço com unidade correta (ex.: R$ 39,46 / 168.515,16 pts)."""
    texto = f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{texto} {unidade}" if unidade == "pts" else f"{unidade} {texto}"
