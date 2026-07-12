"""Parser dos arquivos oficiais de CNPJ (layout fixo da Receita Federal).

Adaptado do foodbi-etl original. A diferenca principal e que aqui gravamos
direto num SQLite final (em vez de SQLite de staging + MySQL), pois o
dashboard Streamlit le esse mesmo arquivo.
"""

from __future__ import annotations

import csv
import io
import logging
import sqlite3
import zipfile
from pathlib import Path

from .cnaes import FOOD_CNAES

LOGGER = logging.getLogger(__name__)

ACTIVE_STATUS_CODE = "02"


def _rows_from_zip(path: Path):
    with zipfile.ZipFile(path) as archive:
        members = [name for name in archive.namelist() if not name.endswith("/")]
        if not members:
            return
        with archive.open(members[0]) as raw:
            text = io.TextIOWrapper(raw, encoding="latin1", newline="")
            reader = csv.reader(text, delimiter=";", quotechar='"')
            for row in reader:
                yield row


def parse_municipalities(zip_path: Path) -> dict[str, str]:
    municipalities: dict[str, str] = {}
    for row in _rows_from_zip(zip_path):
        if len(row) >= 2:
            municipalities[row[0].strip()] = row[1].strip()
    LOGGER.info("Municipios carregados: %s", len(municipalities))
    return municipalities


def date_or_none(value: str) -> str | None:
    value = (value or "").strip()
    if len(value) != 8 or value == "00000000":
        return None
    return f"{value[0:4]}-{value[4:6]}-{value[6:8]}"


def load_establishments(
    conn: sqlite3.Connection,
    zip_paths: list[Path],
    municipalities: dict[str, str],
    only_uf: str | None,
    import_only_active: bool,
    release: str,
    dry_run: bool = False,
) -> dict[str, int]:
    """Le os ZIPs 'Estabelecimentos*.zip', filtra pelos CNAEs de alimentacao
    e grava (ou apenas conta, se dry_run) direto nas tabelas finais
    establishments/cities.
    """
    stats = {"read": 0, "filtered": 0}
    cities_seen: dict[tuple[str, str], str] = {}

    insert_sql = """
        INSERT INTO establishments
          (cnpj, trade_name, legal_name, cnae, category, registration_status,
           opening_date, uf, municipality, neighborhood, address, address_number,
           zip_code, source, source_updated_at, collected_at)
        VALUES (?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'receita_federal_dados_abertos', ?, datetime('now'))
        ON CONFLICT(cnpj) DO UPDATE SET
          trade_name = excluded.trade_name,
          cnae = excluded.cnae,
          category = excluded.category,
          registration_status = excluded.registration_status,
          opening_date = excluded.opening_date,
          uf = excluded.uf,
          municipality = excluded.municipality,
          neighborhood = excluded.neighborhood,
          address = excluded.address,
          address_number = excluded.address_number,
          zip_code = excluded.zip_code,
          source_updated_at = excluded.source_updated_at,
          collected_at = datetime('now')
    """

    for zip_path in zip_paths:
        batch = []
        LOGGER.info("Processando estabelecimentos: %s", zip_path.name)
        for row in _rows_from_zip(zip_path):
            stats["read"] += 1
            if len(row) < 28:
                continue
            cnae = row[11].strip()
            uf = row[19].strip().upper()
            status = row[5].strip()
            if cnae not in FOOD_CNAES:
                continue
            if only_uf and uf != only_uf:
                continue
            if import_only_active and status != ACTIVE_STATUS_CODE:
                continue

            cnpj_base = row[0].strip().zfill(8)
            cnpj = f"{cnpj_base}{row[1].strip().zfill(4)}{row[2].strip().zfill(2)}"
            municipality_code = row[20].strip()
            municipality = municipalities.get(municipality_code)
            if not municipality:
                continue
            street_type = row[13].strip()
            street = row[14].strip()
            address = " ".join(part for part in [street_type, street] if part) or None

            cities_seen[(uf, municipality)] = municipality_code

            batch.append(
                (
                    cnpj,
                    row[4].strip() or None,
                    cnae,
                    FOOD_CNAES[cnae],
                    "Ativa" if status == ACTIVE_STATUS_CODE else status,
                    date_or_none(row[10]),
                    uf,
                    municipality,
                    row[17].strip() or None,
                    address,
                    row[15].strip() or None,
                    row[18].strip() or None,
                    f"{release}-01 00:00:00",
                )
            )
            stats["filtered"] += 1
            if len(batch) >= 5000:
                if not dry_run:
                    conn.executemany(insert_sql, batch)
                    conn.commit()
                batch.clear()
        if batch and not dry_run:
            conn.executemany(insert_sql, batch)
            conn.commit()

    if not dry_run:
        _upsert_cities(conn, cities_seen)

    LOGGER.info("Estabelecimentos lidos=%s filtrados=%s", stats["read"], stats["filtered"])
    return stats


def _upsert_cities(conn: sqlite3.Connection, cities_seen: dict[tuple[str, str], str]) -> None:
    rows = [
        (uf, name, int(code) if code and code.isdigit() else None)
        for (uf, name), code in cities_seen.items()
    ]
    conn.executemany(
        """
        INSERT INTO cities (uf, name, ibge_code, collection_status, last_update_at)
        VALUES (?, ?, ?, 'fresh', datetime('now'))
        ON CONFLICT(uf, name) DO UPDATE SET
          ibge_code = COALESCE(excluded.ibge_code, ibge_code),
          collection_status = 'fresh',
          last_update_at = datetime('now'),
          last_error = NULL
        """,
        rows,
    )
    conn.commit()


def rebuild_aggregates(conn: sqlite3.Connection, only_uf: str | None = None) -> None:
    """Recalcula city_aggregates a partir de establishments (equivalente a
    rebuildAggregates do foodbi-etl original)."""
    if only_uf:
        conn.execute(
            """
            DELETE FROM city_aggregates
            WHERE city_id IN (SELECT id FROM cities WHERE uf = ?)
            """,
            (only_uf,),
        )
    else:
        conn.execute("DELETE FROM city_aggregates")

    conn.execute(
        """
        INSERT INTO city_aggregates (city_id, uf, municipality, category, total, last_update_at)
        SELECT c.id, e.uf, e.municipality, e.category, COUNT(*), datetime('now')
        FROM establishments e
        JOIN cities c ON c.uf = e.uf AND c.name = e.municipality
        WHERE (:only_uf IS NULL OR e.uf = :only_uf)
        GROUP BY c.id, e.uf, e.municipality, e.category
        """,
        {"only_uf": only_uf},
    )
    conn.execute(
        """
        UPDATE cities
        SET collection_status = 'fresh',
            last_update_at = datetime('now'),
            last_error = NULL
        WHERE id IN (SELECT DISTINCT city_id FROM city_aggregates)
          AND (:only_uf IS NULL OR uf = :only_uf)
        """,
        {"only_uf": only_uf},
    )
    conn.commit()
