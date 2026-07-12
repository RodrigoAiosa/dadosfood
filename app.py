import streamlit as st

from foodbi.config import load_settings
from foodbi.db import db_is_populated, get_conn, init_db, totals

st.set_page_config(
    page_title="FoodBI",
    page_icon="🍽️",
    layout="wide",
)

settings = load_settings()
init_db(settings)

st.title("🍽️ FoodBI")
st.caption(
    "MVP open-source em Python + Streamlit para analisar estabelecimentos de "
    "alimentacao por cidade no Brasil, usando dados abertos de CNPJ da Receita Federal."
)

if not db_is_populated(settings):
    st.warning(
        "Ainda nao ha dados carregados. Gere dados de demonstracao para testar o "
        "dashboard ou faca a carga oficial (veja o README)."
    )
    col1, col2 = st.columns(2)
    with col1:
        st.markdown("**Opcao rapida (dados sinteticos, so para testar o app):**")
        st.code("python scripts/gerar_dados_demo.py", language="bash")
    with col2:
        st.markdown("**Carga oficial (dados reais da Receita Federal):**")
        st.code(
            "python scripts/carregar_dados.py full-load --local-dir downloads/2026-06 --only-uf SP",
            language="bash",
        )
    st.stop()

with get_conn(settings) as conn:
    data = totals(conn)

col1, col2, col3, col4 = st.columns(4)
col1.metric("Estabelecimentos", f"{data['establishments']:,}".replace(",", "."))
col2.metric("Estados com dados", data["states"])
col3.metric("Cidades com dados", data["cities"])
col4.metric("Categorias", data["categories"])

st.markdown(f"**Ultima atualizacao dos dados:** {data['last_update_at'] or '—'}")

st.divider()

st.markdown(
    """
Use o menu lateral para navegar entre as telas, igual ao dashboard original:

- **🗺️ Mapa** — visao geografica com bolhas agregadas por estado ou cidade.
- **🏛️ Estados** — analise por UF, com totais, top cidades e distribuicao por categoria.
- **🏙️ Cidades** — ranking nacional, detalhe de cidade, categorias e lista de estabelecimentos.
- **📊 Dados** — fonte, escopo e metodologia da carga.
"""
)

st.info(
    "Este app le apenas o banco SQLite tratado localmente (`data/foodbi.db`). "
    "Ele nao consulta a internet em tempo real."
)
