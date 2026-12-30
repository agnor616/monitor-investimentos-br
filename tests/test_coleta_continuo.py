import threading
import time

import pandas as pd
import pytest

from src import coleta_continuo
from src.coleta_continuo import GerenciadorColetor, loop_coletor


def _df_fake():
    return pd.DataFrame([
        {
            "timestamp": "2026-12-30 12:00:00",
            "ticker": "BRL=X",
            "nome": "Dólar",
            "ultimo": 5.6,
            "abertura": 5.6,
            "maxima": 5.6,
            "minima": 5.6,
            "variacao_dia": 0.0,
        }
    ])


def test_loop_roda_em_thread_secundaria_e_para_rapido(monkeypatch):
    """Regressão: loop_coletor não pode chamar signal.signal fora da thread principal,
    e precisa interromper a espera de intervalo imediatamente ao receber parar_event."""
    monkeypatch.setattr(coleta_continuo, "coletar_uma_vez", lambda lista: _df_fake())

    parar_event = threading.Event()
    ciclos_feitos = threading.Event()

    def contar_ciclos(ciclos, df):
        if ciclos == 1:
            ciclos_feitos.set()

    t = threading.Thread(
        target=loop_coletor,
        kwargs={
            "tickers": ["BRL=X"],
            "intervalo": 60,  # 60 segundos: se não fosse interrompível, o teste travaria
            "parar_event": parar_event,
            "on_ciclo": contar_ciclos,
        },
    )
    t.start()
    assert ciclos_feitos.wait(timeout=3), "Primeira coleta não ocorreu em 3s"

    t0 = time.monotonic()
    parar_event.set()
    t.join(timeout=3)
    decorrido = time.monotonic() - t0

    assert not t.is_alive(), "Thread não parou após parar_event.set()"
    assert decorrido < 2.0, f"Parada demorou {decorrido:.2f}s (espera não foi interrompida)"


def test_loop_max_iteracoes(monkeypatch):
    monkeypatch.setattr(coleta_continuo, "coletar_uma_vez", lambda lista: _df_fake())
    ciclos = loop_coletor(intervalo=1, max_iteracoes=3)
    assert ciclos == 3


def test_gerenciador_inicia_e_para_sem_duplicar_threads(monkeypatch):
    monkeypatch.setattr(coleta_continuo, "coletar_uma_vez", lambda lista: _df_fake())

    ger = GerenciadorColetor()
    assert ger.iniciar(intervalo=60, tickers=["BRL=X"]) is True
    # Tentar iniciar de novo não deve criar outra thread
    assert ger.iniciar(intervalo=60, tickers=["BRL=X"]) is False

    time.sleep(0.3)
    st = ger.status()
    assert st["ativo"] is True
    assert st["ciclos"] >= 1

    assert ger.parar(timeout=3) is True
    assert ger.status()["ativo"] is False
