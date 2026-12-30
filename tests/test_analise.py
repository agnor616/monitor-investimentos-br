import pandas as pd

from src.analise import (
    COLUNAS_SINAIS,
    carregar,
    formatar_preco,
    resumo_geral,
    sinais,
    ultimas_por_ticker,
)


def _linhas_ticker(ticker, ultimos, maxima=110.0, minima=90.0):
    return [
        {
            "timestamp": f"2026-12-30 10:{i:02d}:00",
            "ticker": ticker,
            "nome": f"Nome {ticker}",
            "ultimo": u,
            "abertura": u,
            "maxima": maxima,
            "minima": minima,
            "variacao_dia": 0.0,
        }
        for i, u in enumerate(ultimos)
    ]


def test_sinal_comprar_quando_abaixo_media_minima():
    # média das mínimas = 90; último = 89 <= 90 -> COMPRAR
    df = pd.DataFrame(_linhas_ticker("AAAA3.SA", [100, 102, 104, 89]))
    s = sinais(df, janela=10)
    assert len(s) == 1
    assert s.iloc[0]["sinal"] == "COMPRAR"
    assert s.iloc[0]["posicao_banda_pct"] < 0


def test_sinal_vender_quando_acima_media_topo():
    # média do topo = 110; último = 112 >= 110 -> VENDER
    df = pd.DataFrame(_linhas_ticker("BBBB4.SA", [100, 101, 99, 112]))
    s = sinais(df, janela=10)
    assert s.iloc[0]["sinal"] == "VENDER"
    assert s.iloc[0]["posicao_banda_pct"] > 100


def test_sinal_aguardar_no_meio_da_banda():
    # média min = 90, média max = 110, último = 100 -> AGUARDAR, posição 50%
    df = pd.DataFrame(_linhas_ticker("CCCC3.SA", [100, 100, 100]))
    s = sinais(df, janela=10)
    assert s.iloc[0]["sinal"] == "AGUARDAR"
    assert s.iloc[0]["posicao_banda_pct"] == 50.0


def test_banda_sem_amplitude_nao_gera_falso_comprar():
    # maxima == minima == ultimo -> AGUARDAR (banda plana)
    df = pd.DataFrame(_linhas_ticker("FLAT3.SA", [50, 50, 50], maxima=50.0, minima=50.0))
    s = sinais(df, janela=5)
    assert s.iloc[0]["sinal"] == "AGUARDAR"
    assert s.iloc[0]["posicao_banda_pct"] == 50.0


def test_janela_e_ordenacao_cronologica():
    linhas = _linhas_ticker("AAAA3.SA", [100, 100, 100, 100, 89])
    # Embaralha a ordem das linhas no DataFrame para provar ordenação por timestamp
    df = pd.DataFrame(linhas).iloc[::-1].reset_index(drop=True)
    s = sinais(df, janela=2)
    assert s.iloc[0]["leituras"] == 2
    assert s.iloc[0]["sinal"] == "COMPRAR"


def test_vazio_retorna_colunas_esperadas():
    s = sinais(pd.DataFrame(), janela=10)
    assert s.empty
    assert list(s.columns) == COLUNAS_SINAIS
    assert resumo_geral(s) == {"comprar": 0, "vender": 0, "aguardar": 0, "total": 0}


def test_resumo_geral_e_ordem_tabela():
    df = pd.DataFrame(
        _linhas_ticker("VENDE.SA", [100, 112], maxima=110, minima=90)
        + _linhas_ticker("COMPRA.SA", [100, 88], maxima=110, minima=90)
        + _linhas_ticker("AGUARDA.SA", [100, 100], maxima=110, minima=90)
    )
    s = sinais(df, janela=10)
    assert list(s["sinal"]) == ["COMPRAR", "AGUARDAR", "VENDER"]
    r = resumo_geral(s)
    assert r == {"comprar": 1, "vender": 1, "aguardar": 1, "total": 3}


def test_ultimas_por_ticker_limita_por_ativo():
    linhas = _linhas_ticker("A.SA", list(range(1, 21))) + _linhas_ticker("B.SA", list(range(1, 6)))
    df = pd.DataFrame(linhas)
    out = ultimas_por_ticker(df, n=5)
    assert len(out[out["ticker"] == "A.SA"]) == 5
    assert len(out[out["ticker"] == "B.SA"]) == 5
    assert out[out["ticker"] == "A.SA"]["ultimo"].tolist() == [16, 17, 18, 19, 20]


def test_carregar_arquivo_inexistente(tmp_path):
    df = carregar(tmp_path / "nao_existe.csv")
    assert df.empty


def test_formatar_preco():
    assert formatar_preco(39.46, "R$") == "R$ 39,46"
    assert formatar_preco(168515.16, "pts") == "168.515,16 pts"
