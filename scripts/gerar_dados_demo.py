#!/usr/bin/env python3
"""Gera dados de DEMONSTRACAO (sinteticos) para testar o dashboard sem
precisar baixar os ZIPs oficiais da Receita Federal (que somam varios GB).

Isso NAO e dado real. Serve apenas para validar rapidamente as telas do
Streamlit. Para dados reais, use scripts/carregar_dados.py conforme o
README (que baixa/le os ZIPs oficiais e faz a carga de verdade).
"""

from __future__ import annotations

import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from foodbi.cnaes import FOOD_CNAES
from foodbi.config import load_settings
from foodbi.db import connect, init_db
from foodbi.parser import rebuild_aggregates

# (uf, cidade, ibge_code, lat, lon)
CIDADES_DEMO = [
    ("SP", "Sao Paulo", 3550308, -23.5505, -46.6333),
    ("SP", "Campinas", 3509502, -22.9099, -47.0626),
    ("SP", "Osasco", 3534401, -23.5329, -46.7918),
    ("RJ", "Rio de Janeiro", 3304557, -22.9068, -43.1729),
    ("RJ", "Niteroi", 3303302, -22.8833, -43.1036),
    ("MG", "Belo Horizonte", 3106200, -19.9167, -43.9345),
    ("MG", "Uberlandia", 3170206, -18.9186, -48.2772),
    ("BA", "Salvador", 2927408, -12.9777, -38.5016),
    ("PR", "Curitiba", 4106902, -25.4284, -49.2733),
    ("RS", "Porto Alegre", 4314902, -30.0346, -51.2177),
    ("PE", "Recife", 2611606, -8.0476, -34.8770),
    ("CE", "Fortaleza", 2304400, -3.7319, -38.5267),
    ("DF", "Brasilia", 5300108, -15.7939, -47.8828),
    ("SC", "Florianopolis", 4205407, -27.5954, -48.5480),
    ("GO", "Goiania", 5208707, -16.6869, -49.2648),
    ("AM", "Manaus", 1302603, -3.1190, -60.0217),
    ("PA", "Belem", 1501402, -1.4558, -48.4902),
    ("ES", "Vitoria", 3205309, -20.3155, -40.3128),
    ("MT", "Cuiaba", 5103403, -15.6014, -56.0979),
    ("MS", "Campo Grande", 5002704, -20.4697, -54.6201),
]

FIRST_NAMES = [
    "Sabor", "Ponto", "Cantinho", "Casa", "Recanto", "Espaco", "Bistro",
    "Sao Jorge", "Dona Maria", "Vila", "Fazenda", "Trattoria", "Boteco",
    "Empório", "Cozinha", "Estacao",
]
SECOND_NAMES = [
    "do Chef", "da Esquina", "Real", "Mineiro", "Paulista", "Carioca",
    "do Bairro", "Gourmet", "Popular", "Tropical", "Central", "Sabor Bom",
    "da Praca", "do Porto", "Delicia",
]


def gerar_estabelecimentos(conn, n_por_cidade_min=40, n_por_cidade_max=400, seed=42):
    random.seed(seed)
    cnaes = list(FOOD_CNAES.items())
    rows = []
    cnpj_seq = 10000000

    for uf, cidade, ibge_code, lat, lon in CIDADES_DEMO:
        conn.execute(
            """
            INSERT INTO cities (uf, name, ibge_code, latitude, longitude, collection_status, last_update_at)
            VALUES (?, ?, ?, ?, ?, 'fresh', datetime('now'))
            ON CONFLICT(uf, name) DO UPDATE SET
              ibge_code = excluded.ibge_code,
              latitude = excluded.latitude,
              longitude = excluded.longitude,
              collection_status = 'fresh',
              last_update_at = datetime('now')
            """,
            (uf, cidade, ibge_code, lat, lon),
        )

        qtd = random.randint(n_por_cidade_min, n_por_cidade_max)
        for _ in range(qtd):
            cnae, categoria = random.choice(cnaes)
            nome = f"{random.choice(FIRST_NAMES)} {random.choice(SECOND_NAMES)}"
            cnpj_seq += random.randint(3, 97)
            cnpj = f"{cnpj_seq:08d}000{random.randint(1,9)}{random.randint(10,99)}"
            dias_atras = random.randint(30, 4000)
            abertura = (datetime.now() - timedelta(days=dias_atras)).strftime("%Y-%m-%d")
            rows.append(
                (
                    cnpj,
                    nome,
                    cnae,
                    categoria,
                    "Ativa",
                    abertura,
                    uf,
                    cidade,
                    "Centro",
                    "Rua das Flores",
                    str(random.randint(1, 2000)),
                    f"{random.randint(10000,99999)}-{random.randint(100,999)}",
                    "2026-06-01 00:00:00",
                )
            )

    conn.executemany(
        """
        INSERT INTO establishments
          (cnpj, trade_name, cnae, category, registration_status, opening_date,
           uf, municipality, neighborhood, address, address_number, zip_code,
           source, source_updated_at, collected_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'receita_federal_dados_abertos', ?, datetime('now'))
        ON CONFLICT(cnpj) DO NOTHING
        """,
        rows,
    )
    conn.commit()
    return len(rows)


def main() -> int:
    settings = load_settings()
    init_db(settings)
    conn = connect(settings)
    try:
        total = gerar_estabelecimentos(conn)
        rebuild_aggregates(conn)
        conn.execute(
            """
            INSERT INTO etl_metadata
              (source, source_release, mode, only_uf, import_only_active,
               establishments_read, establishments_imported, companies_read, companies_matched,
               started_at, finished_at, notes)
            VALUES ('receita_federal_dados_abertos', 'DEMO', 'demo-seed', NULL, 1, ?, ?, 0, 0,
                    datetime('now'), datetime('now'), 'Dados sinteticos de demonstracao, nao oficiais.')
            """,
            (total, total),
        )
        conn.commit()
        print(f"Dados de demonstracao gerados: {total} estabelecimentos em {len(CIDADES_DEMO)} cidades.")
        print(f"Banco: {settings.db_path}")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
