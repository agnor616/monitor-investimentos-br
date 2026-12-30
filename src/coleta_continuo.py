"""Coletor contínuo: roda em loop, coleta cotações periodicamente e acumula no CSV."""

from __future__ import annotations

import signal
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Iterable

import pandas as pd

from src.coleta import ATIVOS_PADRAO, buscar_cotacoes, CSV_PATH

# Intervalo padrão entre coletas (segundos)
INTERVALO_PADRAO = 60


def coletar_uma_vez(tickers: Iterable[str]) -> pd.DataFrame:
    """Coleta cotações atuais e acrescenta timestamp à linha."""
    df = buscar_cotacoes(tickers)
    if df.empty:
        return df
    df["timestamp"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    # coloca timestamp como primeira coluna
    cols = ["timestamp"] + [c for c in df.columns if c != "timestamp"]
    return df[cols]


def loop_coletor(
    tickers: Iterable[str] | None = None,
    intervalo: int = INTERVALO_PADRAO,
    parar_event=None,
) -> None:
    """Executa coleta em loop até receber sinal de parada."""
    lista = list(tickers or ATIVOS_PADRAO)
    print(f"[coletor] iniciado: {len(lista)} ativos, coleta a cada {intervalo}s")
    print(f"[coletor] CSV: {CSV_PATH}")
    print("[coletor] pressione Ctrl+C para parar")

    def handle_sinal(signum, frame):
        print("\n[coletor] sinal de parada recebido. Encerrando...")
        if parar_event is not None:
            parar_event.set()
        sys.exit(0)

    signal.signal(signal.SIGINT, handle_sinal)
    signal.signal(signal.SIGTERM, handle_sinal)

    while True:
        try:
            df = coletar_uma_vez(lista)
            if not df.empty:
                # acumula no CSV existente (ou cria)
                if CSV_PATH.exists():
                    historico = pd.read_csv(CSV_PATH, encoding="utf-8")
                    historico = pd.concat([historico, df], ignore_index=True)
                else:
                    historico = df
                CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
                historico.to_csv(CSV_PATH, index=False, encoding="utf-8")
                agora = datetime.now().strftime("%H:%M:%S")
                print(f"[{agora}] coletado {len(df)} ativos -> {CSV_PATH.name}")
        except Exception as exc:  # pragma: no cover - rede externa
            print(f"[coletor] erro na coleta: {exc}")

        time.sleep(intervalo)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Coletor contínuo de cotações")
    parser.add_argument(
        "--intervalo",
        type=int,
        default=INTERVALO_PADRAO,
        help="Segundos entre coletas (padrão: 60)",
    )
    args = parser.parse_args()
    loop_coletor(intervalo=args.intervalo)
