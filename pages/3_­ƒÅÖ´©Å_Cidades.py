import pandas as pd
import plotly.express as px
import streamlit as st

from foodbi.config import load_settings
from foodbi.db import (
    city_aggregates,
    city_national_rank,
    db_is_populated,
    get_conn,
    list_establishments,
    list_ufs,
    ranking,
)

st.set_page_config(page_title="FoodBI - Cidades", page_icon="🏙️", layout="wide")
settings = load_settings()

st.title("🏙️ Cidades")
st.caption("Ranking nacional, detalhe da cidade, categorias e tabela paginada de estabelecimentos.")

if not db_is_populated(settings):
    st.warning("Nenhum dado carregado ainda. Volte para a pagina inicial para instrucoes.")
    st.stop()

with get_conn(settings) as conn:
    ufs = list_ufs(conn)
    national_ranking = ranking(conn, limit=50)

st.subheader("Ranking nacional de cidades")
df_rank = pd.DataFrame(national_ranking)
if df_rank.empty:
    st.info("Nenhuma cidade com dados ainda.")
    st.stop()

df_rank.insert(0, "#", range(1, len(df_rank) + 1))
st.dataframe(
    df_rank.rename(
        columns={"uf": "UF", "city": "Cidade", "total": "Estabelecimentos", "last_update_at": "Atualizado em"}
    ),
    width='stretch',
    hide_index=True,
    height=320,
)

st.divider()
st.subheader("Detalhe de uma cidade")

col1, col2 = st.columns(2)
with col1:
    uf_sel = st.selectbox("UF", ufs)
with col2:
    with get_conn(settings) as conn:
        cities_in_uf = sorted(
            {row["city"] for row in ranking(conn, limit=200, uf=uf_sel)}
        )
    city_sel = st.selectbox("Cidade", cities_in_uf) if cities_in_uf else None

if not city_sel:
    st.info("Nenhuma cidade encontrada para essa UF.")
    st.stop()

with get_conn(settings) as conn:
    aggregates = city_aggregates(conn, uf_sel, city_sel)
    rank_info = city_national_rank(conn, uf_sel, city_sel)

total_city = sum(row["total"] for row in aggregates)
col_a, col_b = st.columns(2)
col_a.metric(f"Estabelecimentos em {city_sel}/{uf_sel}", f"{total_city:,}".replace(",", "."))
if rank_info:
    col_b.metric("Posicao no ranking nacional", f"{rank_info['national_rank']}º")

col_left, col_right = st.columns([2, 3])
with col_left:
    st.markdown("**Categorias**")
    df_cat = pd.DataFrame(aggregates)
    if not df_cat.empty:
        fig = px.bar(
            df_cat.sort_values("total"),
            x="total",
            y="category",
            orientation="h",
            labels={"total": "Estabelecimentos", "category": "Categoria"},
        )
        fig.update_layout(height=max(280, 32 * len(df_cat)))
        st.plotly_chart(fig, width='stretch')

with col_right:
    st.markdown("**Buscar estabelecimentos**")
    search_col1, search_col2, search_col3 = st.columns([2, 2, 1])
    with search_col1:
        q = st.text_input("Buscar por nome (razao social ou fantasia)", key="q_est")
    categories_available = ["Todas"] + [row["category"] for row in aggregates]
    with search_col2:
        cat_sel = st.selectbox("Categoria", categories_available, key="cat_est")
    with search_col3:
        page = st.number_input("Pagina", min_value=1, value=1, step=1)

    category_param = None if cat_sel == "Todas" else cat_sel
    with get_conn(settings) as conn:
        result = list_establishments(
            conn,
            uf=uf_sel,
            city=city_sel,
            category=category_param,
            q=q or None,
            page=page,
            page_size=25,
        )

    st.caption(f"{result['total']} estabelecimentos encontrados — pagina {result['page']}")
    df_est = pd.DataFrame(result["data"])
    if not df_est.empty:
        show_cols = [
            "trade_name",
            "legal_name",
            "category",
            "registration_status",
            "opening_date",
            "neighborhood",
            "address",
            "cnpj",
        ]
        show_cols = [c for c in show_cols if c in df_est.columns]
        st.dataframe(
            df_est[show_cols].rename(
                columns={
                    "trade_name": "Nome fantasia",
                    "legal_name": "Razao social",
                    "category": "Categoria",
                    "registration_status": "Situacao",
                    "opening_date": "Abertura",
                    "neighborhood": "Bairro",
                    "address": "Endereco",
                    "cnpj": "CNPJ",
                }
            ),
            width='stretch',
            hide_index=True,
        )
    else:
        st.info("Nenhum estabelecimento encontrado para esse filtro.")
