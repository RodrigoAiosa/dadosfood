import pandas as pd
import streamlit as st

from foodbi.cnaes import CNAE_DESCRIPTIONS, FOOD_CNAES
from foodbi.config import load_settings
from foodbi.db import db_is_populated, get_conn, list_data_sources, list_etl_runs, totals

st.set_page_config(page_title="FoodBI - Dados", page_icon="📊", layout="wide")
settings = load_settings()

st.title("📊 Dados")
st.caption("Fonte, escopo e metodologia da carga, igual a tela 'Dados' original.")

st.markdown(
    """
## Fonte oficial

**Receita Federal — Dados Abertos de CNPJ**

- Indice direto: `https://arquivos.receitafederal.gov.br/dados/cnpj/dados_abertos_cnpj/`
- Compartilhamento publico (usado quando o indice direto retorna 404):
  `https://arquivos.receitafederal.gov.br/index.php/s/gn672Ad4CF8N6TK?dir=/Dados/Cadastros/CNPJ`

O carregador (`scripts/carregar_dados.py`) baixa (ou le localmente) apenas os
arquivos necessarios: `Estabelecimentos*.zip` e `Municipios.zip`, filtra
estabelecimentos **ativos** dos CNAEs de alimentacao abaixo e grava tudo num
banco SQLite tratado (`data/foodbi.db`), sem depender de MySQL ou de servico
externo em tempo real.
"""
)

st.subheader("Escopo: CNAEs de alimentacao considerados")
df_cnaes = pd.DataFrame(
    [
        {"CNAE": code, "Categoria": FOOD_CNAES[code], "Descricao": CNAE_DESCRIPTIONS[code]}
        for code in FOOD_CNAES
    ]
)
st.dataframe(df_cnaes, width='stretch', hide_index=True)

st.divider()

if not db_is_populated(settings):
    st.warning("Nenhum dado carregado ainda. Volte para a pagina inicial para instrucoes.")
    st.stop()

with get_conn(settings) as conn:
    resumo = totals(conn)
    sources = list_data_sources(conn)
    runs = list_etl_runs(conn, limit=20)

st.subheader("Estado atual dos dados")
col1, col2, col3, col4 = st.columns(4)
col1.metric("Estabelecimentos", f"{resumo['establishments']:,}".replace(",", "."))
col2.metric("Estados", resumo["states"])
col3.metric("Cidades", resumo["cities"])
col4.metric("Categorias", resumo["categories"])
st.caption(f"Ultima atualizacao: {resumo['last_update_at'] or '—'}")

st.divider()

st.subheader("Fontes registradas")
if sources:
    st.dataframe(
        pd.DataFrame(sources)[
            [
                "name",
                "base_url",
                "supports_uf_search",
                "supports_city_search",
                "supports_cnae_filter",
                "supports_pagination",
                "status",
                "notes",
            ]
        ].rename(
            columns={
                "name": "Fonte",
                "base_url": "URL base",
                "supports_uf_search": "Busca por UF",
                "supports_city_search": "Busca por cidade",
                "supports_cnae_filter": "Filtro por CNAE",
                "supports_pagination": "Paginacao",
                "status": "Status",
                "notes": "Notas",
            }
        ),
        width='stretch',
        hide_index=True,
    )
else:
    st.info("Nenhuma fonte registrada ainda.")

st.divider()

st.subheader("Historico de cargas (etl_metadata)")
if runs:
    st.dataframe(
        pd.DataFrame(runs)[
            [
                "source_release",
                "mode",
                "only_uf",
                "establishments_read",
                "establishments_imported",
                "started_at",
                "finished_at",
                "notes",
            ]
        ].rename(
            columns={
                "source_release": "Competencia",
                "mode": "Modo",
                "only_uf": "UF filtrada",
                "establishments_read": "Lidos",
                "establishments_imported": "Importados",
                "started_at": "Inicio",
                "finished_at": "Fim",
                "notes": "Notas",
            }
        ),
        width='stretch',
        hide_index=True,
    )
else:
    st.info("Nenhuma carga registrada ainda.")

st.divider()

st.markdown(
    """
## Metodologia e limites

- O app **nunca** consulta a internet em tempo real: le somente o SQLite
  local ja tratado, assim como o dashboard original le somente o MySQL.
- Sao importados apenas estabelecimentos com **situacao cadastral ativa**
  (codigo `02` no layout da Receita) e pertencentes aos CNAEs de alimentacao
  listados acima.
- Nao sao importados socios, dados do Simples Nacional, natureza juridica,
  motivos de situacao cadastral ou os arquivos brutos da Receita.
- A base oficial nao traz latitude/longitude de municipios — por isso as
  coordenadas sao enriquecidas via `scripts/carregar_dados.py import-coords`
  a partir de um CSV pequeno de municipios brasileiros (campo `siafi_id`
  equivalente ao codigo municipal da Receita).
"""
)
