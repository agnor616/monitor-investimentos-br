"""Coletor contínuo: coleta cotações periodicamente com parada limpa e sem duplicar gravações."""

from __future__ import annotations

import signal
import threading
from datetime import datetime
from typing import Callable, Iterable

import pandas as pd

from src.coleta import ATIVOS_PADRAO, buscar_cotacoes

INTERVALO_PADRAO = 60


def coletar_uma_vez(tickers: Iterable[str] | None = None, salvar: bool = True) -> pd.DataFrame:
    """Faz uma coleta completa (já inclui `timestamp` e grava uma única vez no CSV)."""
    return buscar_cotacoes(tickers, salvar=salvar)


def loop_coletor(
    tickers: Iterable[str] | None = None,
    intervalo: int = INTERVALO_PADRAO,
    parar_event: threading.Event | None = None,
    max_iteracoes: int | None = None,
    on_ciclo: Callable[[int, pd.DataFrame], None] | None = None,
) -> int:
    """Executa coleta em loop até que `parar_event` seja acionado.

    - Seguro para rodar em thread secundária (não registra `signal.signal`).
    - A parada é imediata (`Event.wait` em vez de `time.sleep`).
    - `max_iteracoes` permite uso controlado em testes automatizados.
    - Retorna o número de ciclos executados.
    """
    intervalo = max(1, int(intervalo))
    evento = parar_event if parar_event is not None else threading.Event()
    lista = list(tickers) if tickers is not None else list(ATIVOS_PADRAO)

    ciclos = 0
    while not evento.is_set():
        ciclos += 1
        df = pd.DataFrame()
        try:
            df = coletar_uma_vez(lista)
        except Exception as exc:  # pragma: no cover - proteção extra de rede
            print(f"[coletor] erro na coleta: {exc}")

        if on_ciclo is not None:
            try:
                on_ciclo(ciclos, df)
            except Exception:
                pass

        if max_iteracoes is not None and ciclos >= max_iteracoes:
            break
        if evento.wait(timeout=intervalo):
            break

    return ciclos


class GerenciadorColetor:
    """Gerencia uma única thread de coleta por processo Python.

    Diferente de `st.session_state` (que é por aba do navegador e inacessível de forma
    confiável dentro da thread), este estado é global ao processo: funciona em várias
    abas e sobrevive aos reruns do Streamlit.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._parar: threading.Event | None = None
        self._iniciado_em: str | None = None
        self._ultima_coleta: str | None = None
        self._ciclos: int = 0
        self._intervalo: int = INTERVALO_PADRAO

    def _ao_ciclo(self, ciclos: int, df: pd.DataFrame) -> None:
        with self._lock:
            self._ciclos = ciclos
            if not df.empty:
                self._ultima_coleta = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def iniciar(self, intervalo: int = INTERVALO_PADRAO, tickers: Iterable[str] | None = None) -> bool:
        """Inicia a coleta em background. Retorna False se já estiver rodando."""
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return False
            parar = threading.Event()
            lista = list(tickers) if tickers is not None else list(ATIVOS_PADRAO)
            intervalo = max(5, int(intervalo))
            self._parar = parar
            self._ciclos = 0
            self._intervalo = intervalo
            self._iniciado_em = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self._thread = threading.Thread(
                target=loop_coletor,
                kwargs={
                    "tickers": lista,
                    "intervalo": intervalo,
                    "parar_event": parar,
                    "on_ciclo": self._ao_ciclo,
                },
                name="coletor-cotacoes",
                daemon=True,
            )
            self._thread.start()
            return True

    def parar(self, timeout: float = 5.0) -> bool:
        """Solicita parada e aguarda a thread terminar (interrompe a espera na hora)."""
        with self._lock:
            parar = self._parar
            thread = self._thread
            if parar is not None:
                parar.set()
        if thread is not None:
            thread.join(timeout=timeout)
        with self._lock:
            if self._thread is not None and not self._thread.is_alive():
                self._thread = None
                self._parar = None
                return True
            return self._thread is None

    def status(self) -> dict:
        with self._lock:
            ativo = self._thread is not None and self._thread.is_alive()
            return {
                "ativo": ativo,
                "intervalo": self._intervalo,
                "ciclos": self._ciclos,
                "ultima_coleta": self._ultima_coleta,
                "iniciado_em": self._iniciado_em,
            }


GERENCIADOR = GerenciadorColetor()


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Coletor contínuo de cotações")
    parser.add_argument(
        "--intervalo",
        type=int,
        default=INTERVALO_PADRAO,
        help=f"Segundos entre coletas (padrão: {INTERVALO_PADRAO})",
    )
    args = parser.parse_args()

    parar_event = threading.Event()

    def _tratar_sinal(signum, frame):
        print("\n[coletor] sinal de parada recebido. Encerrando com segurança...")
        parar_event.set()

    # Sinais só podem ser registrados na thread principal (modo CLI)
    signal.signal(signal.SIGINT, _tratar_sinal)
    signal.signal(signal.SIGTERM, _tratar_sinal)

    def _log_ciclo(ciclos: int, df: pd.DataFrame) -> None:
        agora = datetime.now().strftime("%H:%M:%S")
        print(f"[{agora}] ciclo #{ciclos}: {len(df)} ativos coletados")

    print(f"[coletor] iniciado (intervalo: {max(1, args.intervalo)}s). Pressione Ctrl+C para parar.")
    total = loop_coletor(intervalo=args.intervalo, parar_event=parar_event, on_ciclo=_log_ciclo)
    print(f"[coletor] encerrado após {total} ciclos.")


if __name__ == "__main__":
    main()
