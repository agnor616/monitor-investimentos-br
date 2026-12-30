from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import pytest

from src import coleta


class FakeFastInfo(dict):
    pass


class FakeTicker:
    """Substituto de yf.Ticker para testes sem acesso à rede."""

    def __init__(self, symbol, respostas, falhas):
        self.symbol = symbol
        self.respostas = respostas
        self.falhas = falhas
        if symbol in falhas:
            raise RuntimeError(f"Ticker {symbol} indisponível")

    @property
    def fast_info(self):
        return self.respostas[self.symbol]["fast_info"]

    def history(self, period="1d", interval="1d"):
        dados = self.respostas[self.symbol].get("history")
        if dados is None:
            return pd.DataFrame()
        return pd.DataFrame(dados, index=pd.to_datetime(["2026-12-29", "2026-12-30"][: len(dados["Close"])]))


@pytest.fixture
def mock_yahoo(monkeypatch):
    respostas = {
        "BRL=X": {
            "fast_info": {"last_price": 5.65, "open": 5.64, "day_high": 5.70, "day_low": 5.62}
        },
        "VALE3.SA": {
            "fast_info": {"last_price": 54.0, "open": 53.5, "day_high": 54.5, "day_low": 53.0}
        },
        "SEMINFO.SA": {
            "fast_info": {"last_price": None, "open": None, "day_high": None, "day_low": None},
            "history": {"Close": [20.0, 21.5], "Open": [19.5, 21.0], "High": [20.5, 22.0], "Low": [19.0, 20.8]},
        },
    }
    falhas = {"FALHA.SA"}

    def fake_ticker(symbol):
        return FakeTicker(symbol, respostas, falhas)

    monkeypatch.setattr(coleta.yf, "Ticker", fake_ticker)
    return respostas


def test_normalizar_ticker():
    assert coleta.normalizar_ticker("usd brl") == "BRL=X"
    assert coleta.normalizar_ticker("Dólar") == "BRL=X"
    assert coleta.normalizar_ticker("ibov") == "^BVSP"
    assert coleta.normalizar_ticker("vale3") == "VALE3.SA"
    assert coleta.normalizar_ticker("TAEE11") == "TAEE11.SA"
    assert coleta.normalizar_ticker("VALE3.SA") == "VALE3.SA"
    assert coleta.normalizar_ticker("BRL=X") == "BRL=X"
    assert coleta.normalizar_ticker("^BVSP") == "^BVSP"
    assert coleta.normalizar_ticker(" BTC USD ") == "BTC-USD"


def test_unidade_ativo():
    assert coleta.unidade_ativo("^BVSP") == "pts"
    assert coleta.unidade_ativo("BRL=X") == "R$"
    assert coleta.unidade_ativo("VALE3") == "R$"
    assert coleta.unidade_ativo("BTC-USD") == "US$"


def test_ativos_padrao_usa_brl_x_sem_espaco():
    assert "BRL=X" in coleta.ATIVOS_PADRAO
    assert "USD BRL" not in coleta.ATIVOS_PADRAO


def test_buscar_cotacoes_grava_uma_unica_vez_com_timestamp(tmp_path, mock_yahoo):
    csv_tmp = tmp_path / "cotacoes.csv"
    tickers = ["BRL=X", "VALE3.SA", "SEMINFO.SA", "FALHA.SA"]

    df, erros = coleta.buscar_cotacoes_detalhado(tickers, salvar=True, caminho=csv_tmp)

    # 3 sucessos, 1 falha reportada sem quebrar o lote
    assert len(df) == 3
    assert set(erros.keys()) == {"FALHA.SA"}
    assert list(df.columns) == coleta.COLUNAS_CSV
    assert df["timestamp"].notna().all()

    # Regressão: não pode dobrar linhas ao salvar
    salvo = coleta.ler_csv(csv_tmp)
    assert len(salvo) == 3
    assert salvo["timestamp"].isna().sum() == 0

    # Ticker que usa history (primário): Close=[20.0, 21.5], fechamento anterior=20.0
    # variacao_dia deve ser (21.5 - 20.0) / 20.0 * 100 = 7.5%
    linha_fb = salvo[salvo["ticker"] == "SEMINFO.SA"].iloc[0]
    assert linha_fb["ultimo"] == pytest.approx(21.5)
    assert linha_fb["maxima"] >= linha_fb["ultimo"] >= linha_fb["minima"]
    assert linha_fb["variacao_dia"] == pytest.approx(7.5)


def test_buscar_historico_diario_paralelo_e_erros(monkeypatch, mock_yahoo):
    # history existe para SEMINFO.SA e para BRL=X? No mock BRL=X só tem fast_info (history vazio -> erro)
    df, erros = coleta.buscar_historico_diario(["SEMINFO.SA", "BRL=X", "FALHA.SA"], periodo="3mo")
    assert len(df) == 2
    assert set(df["ticker"]) == {"SEMINFO.SA"}
    assert "BRL=X" in erros and "FALHA.SA" in erros
    assert list(df.columns) == coleta.COLUNAS_CSV


def test_leitura_migra_csv_antigo_sem_timestamp(tmp_path):
    csv_antigo = tmp_path / "antigo.csv"
    pd.DataFrame([
        {"ticker": "VALE3.SA", "nome": "Vale", "ultimo": 54.0, "abertura": 53.5, "maxima": 54.5, "minima": 53.0, "variacao_dia": 0.9}
    ]).to_csv(csv_antigo, index=False)

    df = coleta.ler_csv(csv_antigo)
    assert len(df) == 1
    assert "timestamp" in df.columns
    assert pd.notna(df["timestamp"].iloc[0])
    assert list(df.columns) == coleta.COLUNAS_CSV


def test_gravacao_concorrente_nao_corrompe_csv(tmp_path, mock_yahoo):
    csv_tmp = tmp_path / "concorrente.csv"

    def trabalho(i):
        coleta.buscar_cotacoes(["BRL=X"], salvar=True, caminho=csv_tmp)

    # Executa em paralelo (testa integridade estrutural) e em lote separado no tempo
    # (testa acúmulo sem perda de linhas).
    import time
    with ThreadPoolExecutor(max_workers=4) as ex:
        list(ex.map(trabalho, range(8)))
        time.sleep(1.05)
        list(ex.map(trabalho, range(8)))

    df = coleta.ler_csv(csv_tmp)
    assert not df.empty
    assert df["ultimo"].notna().all()
    assert set(df["ticker"]) == {"BRL=X"}
    # Sem linhas duplicadas exatas de (timestamp, ticker)
    assert df.duplicated(subset=["timestamp", "ticker"]).sum() == 0


def test_carteira_salvar_e_carregar(tmp_path):
    path = tmp_path / "carteira.json"
    salvos = coleta.salvar_carteira(["vale3", "VALE3", "petr4"], caminho=path)
    assert salvos == ["VALE3.SA", "PETR4.SA"]
    assert coleta.carregar_carteira(caminho=path) == salvos

    # JSON corrompido -> volta ao padrão
    path.write_text("{invalido", encoding="utf-8")
    assert coleta.carregar_carteira(caminho=path) == coleta.ATIVOS_PADRAO
