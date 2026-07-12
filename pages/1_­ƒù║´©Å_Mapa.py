import math

import pandas as pd
import pydeck as pdk
import streamlit as st

from foodbi.cnaes import FOOD_CNAES
from foodbi.config import load_settings
from foodbi.db import db_is_populated, get_conn, list_ufs, map_rollups

st.set_page_config(page_title="FoodBI - Mapa", page_icon="🗺️", layout="wide")
settings = load_settings()

st.title("🗺️ Mapa")
st.caption("Visao geografica com bolhas agregadas por estado ou cidade, igual a tela 'Mapa' original.")

if not db_is_populated(settings):
    st.warning("Nenhum dado carregado ainda. Volte para a pagina inicial para instrucoes.")
    st.stop()

with get_conn(settings) as conn:
    ufs = list_ufs(conn)

col_a, col_b, col_c = st.columns([1, 1, 1])
with col_a:
    level = st.radio("Nivel de agregacao", ["Estado (UF)", "Cidade"], horizontal=True)
with col_b:
    uf_filter = st.selectbox("Filtrar por UF", ["Todos"] + ufs)
with col_c:
    category_options = ["Todas"] + list(dict.fromkeys(FOOD_CNAES.values()))
    category_filter = st.selectbox("Categoria", category_options)

level_key = "state" if level.startswith("Estado") else "city"
uf_param = None if uf_filter == "Todos" else uf_filter
category_param = None if category_filter == "Todas" else category_filter

with get_conn(settings) as conn:
    rows = map_rollups(conn, level=level_key, uf=uf_param, category=category_param)

if not rows:
    st.info("Nenhum estabelecimento encontrado para esse filtro.")
    st.stop()

df = pd.DataFrame(rows)
max_total = df["total"].max() or 1
df["radius"] = df["total"].apply(lambda t: 8000 + math.sqrt(t / max_total) * 60000)
df["label"] = df.apply(
    lambda r: f"{r['name']} ({r.get('uf') or ''}) — {int(r['total'])} estabelecimentos",
    axis=1,
)

layer = pdk.Layer(
    "ScatterplotLayer",
    data=df,
    get_position="[longitude, latitude]",
    get_radius="radius",
    get_fill_color="[230, 84, 44, 160]",
    pickable=True,
    stroked=True,
    get_line_color="[180, 40, 10, 200]",
    line_width_min_pixels=1,
)

view_state = pdk.ViewState(latitude=-14.235, longitude=-51.9253, zoom=3.4, pitch=0)

st.pydeck_chart(
    pdk.Deck(
        layers=[layer],
        initial_view_state=view_state,
        tooltip={"text": "{label}"},
        map_style=None,
    )
)

st.divider()
st.subheader("Dados do mapa")
st.dataframe(
    df[["name", "uf", "total", "cities"]].sort_values("total", ascending=False).rename(
        columns={"name": "Local", "uf": "UF", "total": "Estabelecimentos", "cities": "Cidades"}
    ),
    width='stretch',
    hide_index=True,
)
