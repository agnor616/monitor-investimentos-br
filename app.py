"""Interface web: monitor de investimentos com cotações em tempo real e sinais de compra/venda."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src.coleta import (
    ATIVOS_PADRAO,
    CATALOGO_ATIVOS,
    CSV_PATH,
    buscar_cotacoes_detalhado,
    buscar_historico_diario,
    carregar_carteira,
    normalizar_ticker,
    salvar_carteira,
)
from src.analise import carregar, resumo_geral, sinais, ultimas_por_ticker
from src.coleta_continuo import GERENCIADOR

ROOT = Path(__file__).resolve().parent

st.set_page_config(page_title="Monitor de Investimentos BR", page_icon="📈", layout="wide")

st.markdown(
    """
    <style>
      .block-container { padding-top: 2rem; }
      .badge-ativo { color: #15803d; font-weight: 600; }
      .badge-parado { color: #64748b; font-weight: 600; }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_data(ttl=300, show_spinner=False)
def _historico_diario_cache(tickers_tupla: tuple[str, ...], periodo: str) -> tuple[pd.DataFrame, dict]:
    df, erros = buscar_historico_diario(list(tickers_tupla), periodo=periodo)
    return df, erros


def _obter_carteira() -> list[str]:
    if "carteira" not in st.session_state:
        st.session_state.carteira = carregar_carteira()
    return st.session_state.carteira


carteira = _obter_carteira()

# ============================================================
# Barra lateral
# ============================================================
with st.sidebar:
    st.header("⚙️ Controles")

    # --- Coleta contínua ---
    st.subheader("Coleta automática")
    intervalo = st.select_slider(
        "Intervalo entre coletas",
        options=[15, 30, 60, 120, 300],
        value=60,
        format_func=lambda s: f"{s} segundos",
        disabled=GERENCIADOR.status()["ativo"],
    )

    status_coletor = GERENCIADOR.status()
    if status_coletor["ativo"]:
        st.markdown('<p class="badge-ativo">🟢 Coleta automática ATIVA</p>', unsafe_allow_html=True)
        if st.button("⏹️ Parar coleta automática", type="primary", use_container_width=True):
            GERENCIADOR.parar()
            st.rerun()
    else:
        st.markdown('<p class="badge-parado">⚪ Coleta automática parada</p>', unsafe_allow_html=True)
        if st.button("▶️ Iniciar coleta automática", type="primary", use_container_width=True):
            GERENCIADOR.iniciar(intervalo=int(intervalo), tickers=carteira)
            st.rerun()

    if status_coletor["ciclos"] or status_coletor["ultima_coleta"]:
        st.caption(
            f"Ciclos concluídos: **{status_coletor['ciclos']}**  \n"
            f"Última coleta: {status_coletor['ultima_coleta'] or '—'}"
        )

    st.divider()

    # --- Carteira de ativos ---
    st.subheader("Carteira de ativos")
    opcoes_catalogo = sorted(CATALOGO_ATIVOS.keys())
    todas_opcoes = sorted(set(opcoes_catalogo) | set(carteira))

    selecionados = st.multiselect(
        "Ativos acompanhados",
        options=todas_opcoes,
        default=[t for t in carteira if t in todas_opcoes],
        format_func=lambda t: f"{t} — {CATALOGO_ATIVOS.get(t, 'Personalizado')}",
    )
    extras_txt = st.text_input(
        "Adicionar outros tickers",
        placeholder="Ex.: BBAS3, PETR4, BTC-USD",
        help="Separe por vírgula. Tickers de 4 letras + número sem sufixo recebem .SA automaticamente.",
    )
    if st.button("💾 Salvar carteira", use_container_width=True):
        extras = [normalizar_ticker(p) for p in extras_txt.split(",") if p.strip()]
        nova_lista = list(dict.fromkeys(list(selecionados) + extras))
        if not nova_lista:
            st.error("Selecione ao menos um ativo para a carteira.")
        else:
            st.session_state.carteira = salvar_carteira(nova_lista)
            st.toast("Carteira salva com sucesso!", icon="✅")
            st.rerun()

    st.caption("A coleta automática usa a carteira salva no momento do início.")


# ============================================================
# Cabeçalho e ações principais
# ============================================================
st.title("📈 Monitor de Investimentos — Brasil")
st.caption(
    "Cotações via Yahoo Finance • Histórico tratado em CSV • Sinais por média de topo e mínima"
)

col_acao, col_fonte, col_janela, col_auto = st.columns([1.4, 2.2, 1, 1.2])

with col_acao:
    atualizar = st.button("🔄 Atualizar cotações agora", type="primary", use_container_width=True)

with col_fonte:
    fonte_calc = st.radio(
        "Base para médias de topo/mínima",
        options=["Candles diários (Yahoo)", "Leituras coletadas (CSV)"],
        horizontal=True,
        help=(
            "Candles diários usa as máximas/mínimas diárias reais do Yahoo Finance (sinais imediatos). "
            "Leituras coletadas usa o histórico que você acumula no CSV."
        ),
    )

with col_janela:
    janela = st.number_input("Janela (N períodos)", min_value=2, max_value=60, value=10, step=1)

with col_auto:
    auto_atualizar_tela = st.checkbox("Auto-atualizar tela", value=True)

# Coleta manual sob demanda
if atualizar:
    with st.spinner("Buscando cotações atuais no Yahoo Finance..."):
        df_novo, erros = buscar_cotacoes_detalhado(carteira, salvar=True)
    if not df_novo.empty:
        st.success(f"{len(df_novo)} cotações coletadas e salvas em `data/cotacoes.csv`.")
    if erros:
        st.warning("Não foi possível obter: " + ", ".join(f"{t} ({m})" for t, m in erros.items()))

st.divider()


# ============================================================
# Conteúdo (fragmento reativo com auto-atualização opcional)
# ============================================================
def _render_conteudo() -> None:
    tickers_tupla = tuple(carteira)
    periodo_label = {"1mo": "1 mês", "3mo": "3 meses", "6mo": "6 meses", "1y": "1 ano"}

    if fonte_calc == "Candles diários (Yahoo)":
        col_p, col_info = st.columns([1, 3])
        with col_p:
            periodo_hist = st.selectbox(
                "Período do histórico diário",
                options=["1mo", "3mo", "6mo", "1y"],
                index=1,
                format_func=lambda p: periodo_label[p],
            )
        with col_info:
            st.caption(
                "Sinais calculados sobre as máximas e mínimas **diárias reais** de negociação. "
                "Ideal para decisões de curto/médio prazo sem precisar esperar horas de coleta intradiária."
            )
        with st.spinner("Carregando histórico diário..."):
            df_base, erros_hist = _historico_diario_cache(tickers_tupla, periodo_hist)
        if erros_hist:
            st.warning("Sem histórico para: " + ", ".join(erros_hist.keys()))
    else:
        df_csv_atual = carregar()
        periodo_hist = None
        if df_csv_atual.empty:
            df_base = df_csv_atual
        else:
            df_base = df_csv_atual[df_csv_atual["ticker"].isin(carteira)]
        st.caption(
            "Sinais calculados sobre as leituras que você acumulou no CSV. "
            "Com poucas leituras intradiárias, experimente a base **Candles diários** para maior referência."
        )

    df_sinais = sinais(df_base, janela=int(janela))

    if df_sinais.empty:
        st.info(
            "Ainda não há leituras suficientes para calcular sinais. "
            "Clique em **🔄 Atualizar cotações agora** ou use a base **Candles diários (Yahoo)**."
        )
        df_csv_historico = carregar()
    else:
        res = resumo_geral(df_sinais)
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Ativos analisados", res["total"])
        m2.metric("🟢 COMPRAR", res["comprar"])
        m3.metric("🔴 VENDER", res["vender"])
        m4.metric("🟡 AGUARDAR", res["aguardar"])

        st.subheader("Tabela de sinais (médias de topo e mínima)")
        mapa_emoji = {"COMPRAR": "🟢 COMPRAR", "VENDER": "🔴 VENDER", "AGUARDAR": "🟡 AGUARDAR"}
        df_exib = df_sinais.copy()
        df_exib["sinal"] = df_exib["sinal"].map(mapa_emoji).fillna(df_exib["sinal"])

        st.dataframe(
            df_exib,
            use_container_width=True,
            hide_index=True,
            column_order=(
                "ticker",
                "nome",
                "ultimo",
                "unidade",
                "media_topo",
                "media_base",
                "posicao_banda_pct",
                "variacao_acumulada_pct",
                "sinal",
                "leituras",
            ),
            column_config={
                "ticker": st.column_config.TextColumn("Ticker"),
                "nome": st.column_config.TextColumn("Ativo"),
                "ultimo": st.column_config.NumberColumn("Preço atual", format="%.2f"),
                "unidade": st.column_config.TextColumn("Unid.", help="Unidade da cotação"),
                "media_topo": st.column_config.NumberColumn("Média do topo", format="%.2f"),
                "media_base": st.column_config.NumberColumn("Média da mínima", format="%.2f"),
                "posicao_banda_pct": st.column_config.NumberColumn(
                    "Posição na banda",
                    format="%.1f%%",
                    help="0% = média da mínima (zona de compra), 100% = média do topo (zona de venda).",
                ),
                "variacao_acumulada_pct": st.column_config.NumberColumn(
                    "Variação na janela", format="%.2f%%"
                ),
                "sinal": st.column_config.TextColumn("Sinal"),
                "leituras": st.column_config.NumberColumn("Leituras", format="%d"),
            },
        )

        # --- Gráficos ---
        st.subheader("Evolução das cotações")
        tickers_no_grafico = [t for t in sorted(df_base["ticker"].unique()) if t in carteira] or sorted(
            df_base["ticker"].unique()
        )
        df_plot = ultimas_por_ticker(
            df_base[df_base["ticker"].isin(tickers_no_grafico)],
            n=max(30, int(janela) * 3),
        )
        if not df_plot.empty:
            df_plot = df_plot.copy()
            df_plot["dt"] = pd.to_datetime(df_plot["timestamp"], errors="coerce")
            df_plot = df_plot.dropna(subset=["dt"]).sort_values("dt")

            modo_grafico = st.radio(
                "Tipo de visualização",
                options=["Variação (%) comparativa", "Preço nominal por ativo"],
                horizontal=True,
                help="A variação (%) permite comparar ativos de escalas muito diferentes, como Ibovespa e Dólar.",
            )

            if modo_grafico == "Variação (%) comparativa":
                default_sel = [t for t in tickers_no_grafico if t != "^BVSP"][:5] or tickers_no_grafico[:5]
                escolha = st.multiselect(
                    "Ativos no gráfico",
                    options=tickers_no_grafico,
                    default=default_sel,
                )
                if escolha:
                    fig = go.Figure()
                    for ticker in escolha:
                        sub = df_plot[df_plot["ticker"] == ticker].sort_values("dt")
                        if sub.empty or sub["ultimo"].iloc[0] == 0:
                            continue
                        pct = (sub["ultimo"] / sub["ultimo"].iloc[0] - 1) * 100
                        fig.add_trace(
                            go.Scatter(
                                x=sub["dt"],
                                y=pct,
                                mode="lines",
                                name=ticker,
                                line=dict(width=2),
                            )
                        )
                    fig.add_hline(y=0, line_dash="dot", line_color="#94a3b8")
                    fig.update_layout(
                        xaxis_title="Data / Horário",
                        yaxis_title="Variação acumulada (%)",
                        height=420,
                        template="plotly_white",
                        hovermode="x unified",
                        legend_title="Ativo",
                        margin=dict(l=20, r=20, t=30, b=20),
                    )
                    st.plotly_chart(fig, use_container_width=True)
            else:
                ativo_sel = st.selectbox("Escolha o ativo", options=tickers_no_grafico)
                sub = df_plot[df_plot["ticker"] == ativo_sel].sort_values("dt")
                if not sub.empty:
                    fig = go.Figure()
                    fig.add_trace(
                        go.Scatter(
                            x=sub["dt"],
                            y=sub["ultimo"],
                            mode="lines+markers",
                            name=ativo_sel,
                            line=dict(width=2, color="#2563eb"),
                        )
                    )
                    fig.update_layout(
                        xaxis_title="Data / Horário",
                        yaxis_title=f"Cotação ({sub['ticker'].iloc[-1]})",
                        height=420,
                        template="plotly_white",
                        hovermode="x unified",
                        margin=dict(l=20, r=20, t=30, b=20),
                    )
                    st.plotly_chart(fig, use_container_width=True)

    # --- Histórico CSV ---
    st.divider()
    st.subheader("Histórico coletado (CSV tratado)")
    df_csv_historico = carregar()
    caminho_relativo = "data/cotacoes.csv"

    if df_csv_historico.empty:
        st.info(f"Nenhuma leitura no arquivo `{caminho_relativo}` ainda.")
    else:
        f1, f2 = st.columns([2.5, 1])
        with f1:
            filtro_tickers = st.multiselect(
                "Filtrar por ticker no histórico",
                options=sorted(df_csv_historico["ticker"].unique()),
                default=[],
                placeholder="Todos os tickers",
            )
        with f2:
            qtd_exibir = st.selectbox("Linhas exibidas", options=[25, 50, 100, 200], index=1)

        df_filtrado = (
            df_csv_historico[df_csv_historico["ticker"].isin(filtro_tickers)]
            if filtro_tickers
            else df_csv_historico
        )
        st.caption(
            f"Arquivo: `{caminho_relativo}` — **{len(df_csv_historico)}** linhas no total "
            f"(exibindo até {qtd_exibir} mais recentes do filtro)."
        )
        st.dataframe(
            df_filtrado.sort_values("timestamp", ascending=False).head(qtd_exibir),
            use_container_width=True,
            hide_index=True,
            column_config={
                "ultimo": st.column_config.NumberColumn("Preço atual", format="%.2f"),
                "abertura": st.column_config.NumberColumn("Abertura", format="%.2f"),
                "maxima": st.column_config.NumberColumn("Máxima", format="%.2f"),
                "minima": st.column_config.NumberColumn("Mínima", format="%.2f"),
                "variacao_dia": st.column_config.NumberColumn("Var. dia", format="%.2f%%"),
            },
        )

    # Exportação compatível com Excel (UTF-8 com BOM)
    df_para_exportar = df_csv_historico if not df_csv_historico.empty else df_base
    if not df_para_exportar.empty:
        st.download_button(
            label="💾 Baixar CSV completo",
            data=df_para_exportar.to_csv(index=False, encoding="utf-8-sig"),
            file_name="cotacoes.csv",
            mime="text/csv",
        )


intervalo_refresh = 10 if (auto_atualizar_tela and GERENCIADOR.status()["ativo"]) else (
    30 if auto_atualizar_tela else None
)
st.fragment(run_every=intervalo_refresh)(_render_conteudo)()

st.divider()
st.caption(
    "Regras de sinal: COMPRAR quando o preço está na ou abaixo da média das mínimas recentes; "
    "VENDER quando está na ou acima da média dos topos recentes; AGUARDAR entre as duas. "
    "Ferramenta educacional de apoio à decisão — não constitui recomendação de investimento."
)
