"""Interface web: monitor de investimentos com cotações em tempo real e sinais de compra/venda."""

from __future__ import annotations

from pathlib import Path
import threading

import streamlit as st
import plotly.graph_objects as go

from src.coleta import ATIVOS_PADRAO, buscar_cotacoes, CSV_PATH as COLETA_CSV
from src.analise import carregar, sinais, resumo_geral, ultimas_por_ticker
from src.coleta_continuo import loop_coletor, INTERVALO_PADRAO

ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = ROOT / "data" / "cotacoes.csv"

st.set_page_config(page_title="Monitor de Investimentos BR", page_icon="📈", layout="wide")

st.title("📈 Monitor de Investimentos — Brasil")
st.caption(
    "Raspagem de cotações em tempo real (Yahoo Finance), coleta contínua em CSV tratado e "
    "sinais de compra/venda por média de topo e mínima."
)

# --- estado da coleta contínua ------------------------------------------------
if "coletor_ativo" not in st.session_state:
    st.session_state.coletor_ativo = False
if "coletor_thread" not in st.session_state:
    st.session_state.coletor_thread = None

def _iniciar_coletor(intervalo: int):
    """Inicia a thread de coleta contínua em background."""
    if st.session_state.coletor_ativo:
        return
    st.session_state.coletor_ativo = True
    t = threading.Thread(
        target=loop_coletor,
        kwargs={"intervalo": intervalo},
        daemon=True,
    )
    t.start()
    st.session_state.coletor_thread = t

def _parar_coletor():
    """Marca para parar a coleta contínua."""
    st.session_state.coletor_ativo = False

# --- controles -----------------------------------------------------------------
col_a, col_b, col_c, col_d = st.columns([1.3, 1, 1, 1.4])

with col_a:
    if st.button("🔄 Atualizar cotações agora", use_container_width=True):
        with st.spinner("Buscando cotações..."):
            buscar_cotacoes(ATIVOS_PADRAO)
        st.success("Cotações atualizadas e salvas em data/cotacoes.csv")

with col_b:
    janela = st.number_input("Janela de análise (leituras)", min_value=2, max_value=100, value=10, step=1)

with col_c:
    intervalo = st.number_input("Intervalo coleta (segundos)", min_value=10, max_value=3600, value=INTERVALO_PADRAO, step=10)

with col_d:
    if st.session_state.coletor_ativo:
        if st.button("⏹️ Parar coleta automática", use_container_width=True, type="primary"):
            _parar_coletor()
            st.success("Coleta automática parada.")
    else:
        if st.button("▶️ Iniciar coleta automática", use_container_width=True, type="primary"):
            _iniciar_coletor(int(intervalo))
            st.success(f"Coleta automática iniciada (a cada {intervalo}s).")

st.divider()

# --- sinais --------------------------------------------------------------------
df_hist = carregar()
if df_hist.empty:
    st.info("Nenhuma cotação coletada ainda. Clique em **Atualizar cotações agora** ou inicie a coleta automática.")
else:
    df_sinais = sinais(df_hist, janela=int(janela))
    res = resumo_geral(df_sinais)

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Ativos analisados", res["total"])
    m2.metric("🟢 Sinais COMPRAR", res["comprar"], delta=None)
    m3.metric("🔴 Sinais VENDER", res["vender"], delta=None)
    m4.metric("🟡 Aguardar", res["aguardar"], delta=None)

    st.subheader("Tabela de sinais (médias de topo e mínima)")
    st.dataframe(
        df_sinais,
        use_container_width=True,
        hide_index=True,
        column_config={
            "ultimo": st.column_config.NumberColumn("Preço atual", format="R$ %.2f"),
            "media_topo": st.column_config.NumberColumn("Média do topo", format="R$ %.2f"),
            "media_base": st.column_config.NumberColumn("Média da mínima", format="R$ %.2f"),
            "variacao_acumulada_pct": st.column_config.NumberColumn("Variação acumulada (%)", format="%.2f%%"),
        },
    )

    st.subheader("Gráfico de variação por ativo")
    df_plot = ultimas_por_ticker(df_hist, n=30)
    if not df_plot.empty:
        ativos_opts = sorted(df_plot["ticker"].unique())
        escolha = st.multiselect("Escolha os ativos para o gráfico", ativos_opts, default=ativos_opts[:6])
        if escolha:
            fig = go.Figure()
            for ticker in escolha:
                sub = df_plot[df_plot["ticker"] == ticker].sort_index()
                fig.add_trace(go.Scatter(
                    x=list(range(len(sub))),
                    y=sub["ultimo"],
                    mode="lines+markers",
                    name=ticker,
                ))
            fig.update_layout(
                xaxis_title="Leitura (sequência)",
                yaxis_title="Preço (R$)",
                height=420,
                template="plotly_dark",
                legend_title="Ativo",
            )
            st.plotly_chart(fig, use_container_width=True)

    st.divider()
    st.subheader("Histórico completo (CSV tratado)")
    st.write(f"Arquivo: `{CSV_PATH}` — {len(df_hist)} linhas coletadas.")
    colunas_exibir = [c for c in df_hist.columns if c in ("timestamp", "ticker", "nome", "ultimo", "abertura", "maxima", "minima", "variacao_dia")]
    st.dataframe(df_hist[colunas_exibir].tail(50), use_container_width=True, hide_index=True)
    st.download_button(
        label="💾 Baixar CSV completo",
        data=df_hist.to_csv(index=False, encoding="utf-8"),
        file_name="cotacoes.csv",
        mime="text/csv",
    )

st.divider()
st.caption(
    "Regras de sinal: COMPRAR quando o preço está na ou abaixo da média das mínimas recentes; "
    "VENDER quando está na ou acima da média dos topos recentes; AGUARDAR entre as duas. "
    "Ferramenta de apoio à decisão, não recomendação de investimento."
)
