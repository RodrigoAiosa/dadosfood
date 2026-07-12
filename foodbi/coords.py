"""Enriquecimento de coordenadas municipais.

A base de dados abertos de CNPJ da Receita Federal nao traz latitude/
longitude dos municipios. Assim como no foodbi-etl original, usamos um
CSV pequeno de municipios brasileiros (campo `siafi_id` equivalente ao
codigo municipal da Receita) para popular cities.latitude/longitude e
permitir desenhar as bolhas no mapa.

Fonte sugerida (mesma do projeto original):
https://raw.githubusercontent.com/kelvins/Municipios-Brasileiros/main/csv/municipios.csv
"""

from __future__ import annotations

import csv
import logging
import sqlite3
from pathlib import Path

LOGGER = logging.getLogger(__name__)


def import_coords(conn: sqlite3.Connection, csv_path: Path) -> int:
    updated = 0
    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            ibge_code = (row.get("siafi_id") or row.get("ibge_code") or row.get("codigo_ibge") or "").strip()
            lat = row.get("latitude")
            lon = row.get("longitude")
            if not ibge_code or not lat or not lon:
                continue
            cursor = conn.execute(
                """
                UPDATE cities
                SET latitude = ?, longitude = ?
                WHERE ibge_code = ?
                """,
                (float(lat), float(lon), int(ibge_code) if ibge_code.isdigit() else ibge_code),
            )
            updated += cursor.rowcount
    conn.commit()
    LOGGER.info("Cidades com coordenadas atualizadas: %s", updated)
    return updated
