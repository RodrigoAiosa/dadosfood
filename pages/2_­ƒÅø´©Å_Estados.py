import pandas as pd
import plotly.express as px
import streamlit as st

from foodbi.config import load_settings
from foodbi.db import db_is_populated, get_conn, list_ufs, state_analysis

st.set_page_config(page_title="FoodBI - Estados", page_icon="🏛️", layout="wide")
settings = load_settings()

st.title("🏛️ Estados")
st.caption("Analise por UF: totais, top cidades do estado e distribuicao por categoria.")

if not db_is_populated(settings):
    st.warning("Nenhum dado carregado ainda. Volte para a pagina inicial para instrucoes.")
    st.stop()

with get_conn(settings) as conn:
    ufs = list_ufs(conn)

if not ufs:
    st.info("Nenhuma UF com dados ainda.")
    st.stop()

uf = st.selectbox("Escolha a UF", ufs)

with get_conn(settings) as conn:
    data = state_analysis(conn, uf)

summary = data["summary"]
if not summary:
    st.info(f"Sem dados para {uf}.")
    st.stop()

col1, col2, col3 = st.columns(3)
col1.metric("Estabelecimentos", f"{summary['establishments']:,}".replace(",", "."))
col2.metric("Cidades com dados", summary["cities"])
col3.metric("Categorias", summary["categories"])
st.caption(f"Ultima atualizacao: {summary['last_update_at'] or '—'}")

st.divider()

col_left, col_right = st.columns([3, 2])

with col_left:
    st.subheader(f"Top cidades em {uf}")
    top_cities = pd.DataFrame(data["top_cities"])
    if not top_cities.empty:
        fig = px.bar(
            top_cities.sort_values("total"),
            x="total",
            y="city",
            orientation="h",
            labels={"total": "Estabelecimentos", "city": "Cidade"},
        )
        fig.update_layout(height=max(320, 28 * len(top_cities)))
        st.plotly_chart(fig, width='stretch')
    else:
        st.info("Sem cidades para essa UF.")

with col_right:
    st.subheader("Distribuicao por categoria")
    categories = pd.DataFrame(data["categories"])
    if not categories.empty:
        fig = px.pie(categories, names="category", values="total", hole=0.45)
        fig.update_layout(height=380)
        st.plotly_chart(fig, width='stretch')
    else:
        st.info("Sem categorias para essa UF.")

st.divider()
st.subheader("Tabela: cidades e totais")
st.dataframe(
    pd.DataFrame(data["top_cities"]).rename(
        columns={"uf": "UF", "city": "Cidade", "total": "Estabelecimentos", "last_update_at": "Atualizado em"}
    ),
    width='stretch',
    hide_index=True,
)
