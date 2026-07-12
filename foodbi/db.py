"""Camada de dados do FoodBI (Python).

Reproduz, em SQLite, o mesmo modelo de dados e as mesmas consultas de
negocio do backend original em Node.js + MySQL
(src/services/*.js e src/db/migrations/001_initial_schema.sql),
para que o dashboard em Streamlit tenha exatamente as mesmas metricas.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path

from .cnaes import CNAE_DESCRIPTIONS, FOOD_CNAES
from .config import Settings, load_settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS cities (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  uf TEXT NOT NULL,
  name TEXT NOT NULL,
  ibge_code INTEGER,
  latitude REAL,
  longitude REAL,
  collection_status TEXT NOT NULL DEFAULT 'never_collected',
  last_update_at TEXT,
  last_error TEXT,
  UNIQUE (uf, name)
);
CREATE INDEX IF NOT EXISTS idx_cities_uf ON cities (uf);
CREATE INDEX IF NOT EXISTS idx_cities_ibge ON cities (ibge_code);

CREATE TABLE IF NOT EXISTS cnae_categories (
  cnae TEXT PRIMARY KEY,
  category TEXT NOT NULL,
  description TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS establishments (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  cnpj TEXT NOT NULL UNIQUE,
  trade_name TEXT,
  legal_name TEXT,
  cnae TEXT NOT NULL,
  category TEXT NOT NULL,
  registration_status TEXT,
  opening_date TEXT,
  uf TEXT NOT NULL,
  municipality TEXT NOT NULL,
  neighborhood TEXT,
  address TEXT,
  address_number TEXT,
  zip_code TEXT,
  source TEXT NOT NULL,
  source_updated_at TEXT,
  collected_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_est_uf_city ON establishments (uf, municipality);
CREATE INDEX IF NOT EXISTS idx_est_cnae ON establishments (cnae);
CREATE INDEX IF NOT EXISTS idx_est_category ON establishments (category);
CREATE INDEX IF NOT EXISTS idx_est_name ON establishments (trade_name, legal_name);

CREATE TABLE IF NOT EXISTS city_aggregates (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  city_id INTEGER NOT NULL REFERENCES cities (id) ON DELETE CASCADE,
  uf TEXT NOT NULL,
  municipality TEXT NOT NULL,
  category TEXT NOT NULL,
  total INTEGER NOT NULL DEFAULT 0,
  last_update_at TEXT NOT NULL,
  UNIQUE (city_id, category)
);
CREATE INDEX IF NOT EXISTS idx_agg_uf_city ON city_aggregates (uf, municipality);
CREATE INDEX IF NOT EXISTS idx_agg_category ON city_aggregates (category);

CREATE TABLE IF NOT EXISTS data_sources (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source_key TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  base_url TEXT NOT NULL,
  supports_city_search INTEGER NOT NULL DEFAULT 0,
  supports_uf_search INTEGER NOT NULL DEFAULT 0,
  supports_cnae_filter INTEGER NOT NULL DEFAULT 0,
  supports_pagination INTEGER NOT NULL DEFAULT 0,
  is_enabled INTEGER NOT NULL DEFAULT 1,
  known_limit TEXT,
  status TEXT NOT NULL DEFAULT 'available',
  notes TEXT,
  updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS etl_metadata (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source TEXT NOT NULL,
  source_release TEXT,
  mode TEXT NOT NULL,
  only_uf TEXT,
  import_only_active INTEGER NOT NULL DEFAULT 1,
  establishments_read INTEGER NOT NULL DEFAULT 0,
  establishments_imported INTEGER NOT NULL DEFAULT 0,
  companies_read INTEGER NOT NULL DEFAULT 0,
  companies_matched INTEGER NOT NULL DEFAULT 0,
  started_at TEXT NOT NULL,
  finished_at TEXT NOT NULL,
  notes TEXT
);
"""


def get_db_path(settings: Settings | None = None) -> Path:
    settings = settings or load_settings()
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    return settings.db_path


def connect(settings: Settings | None = None) -> sqlite3.Connection:
    path = get_db_path(settings)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def get_conn(settings: Settings | None = None):
    conn = connect(settings)
    try:
        yield conn
    finally:
        conn.close()


def init_db(settings: Settings | None = None) -> None:
    """Cria as tabelas (se necessario) e semeia CNAEs e a fonte oficial."""
    with get_conn(settings) as conn:
        conn.executescript(SCHEMA)
        for code, category in FOOD_CNAES.items():
            conn.execute(
                """
                INSERT INTO cnae_categories (cnae, category, description)
                VALUES (?, ?, ?)
                ON CONFLICT(cnae) DO UPDATE SET
                    category = excluded.category,
                    description = excluded.description
                """,
                (code, category, CNAE_DESCRIPTIONS[code]),
            )
        conn.execute(
            """
            INSERT INTO data_sources
              (source_key, name, base_url, supports_city_search, supports_uf_search,
               supports_cnae_filter, supports_pagination, is_enabled, known_limit, status, notes)
            VALUES
              ('receita_federal_dados_abertos', 'Receita Federal Dados Abertos CNPJ',
               'https://arquivos.receitafederal.gov.br/dados/cnpj/dados_abertos_cnpj/',
               1, 1, 1, 1, 1,
               'Download local manual dos ZIPs oficiais.',
               'available',
               'Fonte oficial processada localmente pelo foodbi_streamlit; nao roda em servidor.')
            ON CONFLICT(source_key) DO UPDATE SET
                status = excluded.status, notes = excluded.notes, updated_at = datetime('now')
            """
        )
        conn.commit()


def db_is_populated(settings: Settings | None = None) -> bool:
    path = get_db_path(settings)
    if not path.exists():
        return False
    with get_conn(settings) as conn:
        try:
            row = conn.execute("SELECT COUNT(*) AS n FROM establishments").fetchone()
        except sqlite3.OperationalError:
            return False
        return bool(row and row["n"] > 0)


# ---------------------------------------------------------------------------
# Consultas de negocio (equivalentes a src/services/*.js)
# ---------------------------------------------------------------------------

def totals(conn: sqlite3.Connection) -> dict:
    row = conn.execute(
        """
        SELECT
          (SELECT COUNT(DISTINCT cnpj) FROM establishments) AS establishments,
          (SELECT COUNT(DISTINCT uf) FROM cities WHERE latitude IS NOT NULL AND longitude IS NOT NULL) AS states,
          (SELECT COUNT(DISTINCT uf || '|' || name) FROM cities) AS cities,
          (SELECT COUNT(DISTINCT category) FROM establishments) AS categories,
          (SELECT MAX(collected_at) FROM establishments) AS last_update_at
        """
    ).fetchone()
    return dict(row)


def category_totals(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        """
        SELECT category, SUM(total) AS total, MAX(last_update_at) AS last_update_at
        FROM city_aggregates
        GROUP BY category
        ORDER BY total DESC
        """
    ).fetchall()
    return [dict(r) for r in rows]


def map_rollups(conn: sqlite3.Connection, level: str = "city", uf: str | None = None, category: str | None = None) -> list[dict]:
    uf = uf or None
    category = category or None

    if level == "country":
        row = conn.execute(
            """
            SELECT
              'BR' AS id, 'Brasil' AS name, NULL AS uf,
              -14.2350 AS latitude, -51.9253 AS longitude,
              SUM(total) AS total,
              COUNT(DISTINCT uf || '|' || municipality) AS cities
            FROM city_aggregates
            WHERE (:uf IS NULL OR uf = :uf)
              AND (:category IS NULL OR category = :category)
            """,
            {"uf": uf, "category": category},
        ).fetchone()
        result = dict(row) if row else {}
        return [result] if result and (result.get("total") or 0) > 0 else []

    if level == "state":
        rows = conn.execute(
            """
            SELECT
              a.uf AS id, a.uf AS name, a.uf AS uf,
              SUM(c.latitude * a.total) * 1.0 / SUM(a.total) AS latitude,
              SUM(c.longitude * a.total) * 1.0 / SUM(a.total) AS longitude,
              SUM(a.total) AS total,
              COUNT(DISTINCT a.municipality) AS cities
            FROM city_aggregates a
            JOIN cities c ON c.id = a.city_id
            WHERE c.latitude IS NOT NULL AND c.longitude IS NOT NULL
              AND (:uf IS NULL OR a.uf = :uf)
              AND (:category IS NULL OR a.category = :category)
            GROUP BY a.uf
            ORDER BY total DESC
            """,
            {"uf": uf, "category": category},
        ).fetchall()
        return [dict(r) for r in rows]

    rows = conn.execute(
        """
        SELECT
          c.id, c.name, c.uf, c.latitude, c.longitude,
          SUM(a.total) AS total, 1 AS cities
        FROM city_aggregates a
        JOIN cities c ON c.id = a.city_id
        WHERE c.latitude IS NOT NULL AND c.longitude IS NOT NULL
          AND (:uf IS NULL OR a.uf = :uf)
          AND (:category IS NULL OR a.category = :category)
        GROUP BY c.id
        ORDER BY total DESC
        """,
        {"uf": uf, "category": category},
    ).fetchall()
    return [dict(r) for r in rows]


def ranking(conn: sqlite3.Connection, limit: int = 10, uf: str | None = None) -> list[dict]:
    limit = min(int(limit or 10), 200)
    rows = conn.execute(
        """
        SELECT uf, municipality AS city, SUM(total) AS total, MAX(last_update_at) AS last_update_at
        FROM city_aggregates
        WHERE (:uf IS NULL OR uf = :uf)
        GROUP BY uf, municipality
        ORDER BY total DESC
        LIMIT :limit
        """,
        {"uf": uf or None, "limit": limit},
    ).fetchall()
    return [dict(r) for r in rows]


def state_analysis(conn: sqlite3.Connection, uf: str) -> dict:
    summary_row = conn.execute(
        """
        SELECT uf, SUM(total) AS establishments, COUNT(DISTINCT municipality) AS cities,
               COUNT(DISTINCT category) AS categories, MAX(last_update_at) AS last_update_at
        FROM city_aggregates
        WHERE uf = :uf
        GROUP BY uf
        """,
        {"uf": uf},
    ).fetchone()
    top_cities = ranking(conn, limit=50, uf=uf)
    categories = conn.execute(
        """
        SELECT category, SUM(total) AS total
        FROM city_aggregates
        WHERE uf = :uf
        GROUP BY category
        ORDER BY total DESC
        """,
        {"uf": uf},
    ).fetchall()
    return {
        "summary": dict(summary_row) if summary_row else None,
        "top_cities": top_cities,
        "categories": [dict(r) for r in categories],
    }


def city_aggregates(conn: sqlite3.Connection, uf: str, city: str) -> list[dict]:
    rows = conn.execute(
        """
        SELECT category, total, last_update_at
        FROM city_aggregates
        WHERE uf = :uf AND municipality = :city
        ORDER BY total DESC
        """,
        {"uf": uf, "city": city},
    ).fetchall()
    return [dict(r) for r in rows]


def city_national_rank(conn: sqlite3.Connection, uf: str, city: str) -> dict | None:
    rows = conn.execute(
        """
        SELECT uf, municipality, SUM(total) AS total
        FROM city_aggregates
        GROUP BY uf, municipality
        ORDER BY total DESC, uf, municipality
        """
    ).fetchall()
    for idx, row in enumerate(rows, start=1):
        if row["uf"] == uf and row["municipality"] == city:
            return {"national_rank": idx, "total": row["total"]}
    return None


def list_cities(conn: sqlite3.Connection, uf: str | None = None, category: str | None = None) -> list[dict]:
    query = "SELECT DISTINCT c.id, c.uf, c.name, c.latitude, c.longitude, c.collection_status FROM cities c"
    params: dict = {}
    joins = []
    where = []
    if category:
        joins.append("JOIN city_aggregates a ON a.city_id = c.id")
        where.append("a.category = :category")
        params["category"] = category
    if uf:
        where.append("c.uf = :uf")
        params["uf"] = uf
    if joins:
        query += " " + " ".join(joins)
    if where:
        query += " WHERE " + " AND ".join(where)
    query += " ORDER BY c.uf, c.name"
    rows = conn.execute(query, params).fetchall()
    return [dict(r) for r in rows]


def search_cities(conn: sqlite3.Connection, uf: str | None, q: str | None) -> list[dict]:
    query = "SELECT id, uf, name, latitude, longitude FROM cities WHERE 1=1"
    params: dict = {}
    if uf:
        query += " AND uf = :uf"
        params["uf"] = uf
    if q:
        query += " AND name LIKE :q"
        params["q"] = f"%{q}%"
    query += " ORDER BY uf, name LIMIT 50"
    rows = conn.execute(query, params).fetchall()
    return [dict(r) for r in rows]


def find_city(conn: sqlite3.Connection, uf: str, city: str) -> dict | None:
    row = conn.execute(
        "SELECT * FROM cities WHERE uf = :uf AND name = :city",
        {"uf": uf, "city": city},
    ).fetchone()
    return dict(row) if row else None


def list_establishments(
    conn: sqlite3.Connection,
    uf: str,
    city: str,
    category: str | None = None,
    q: str | None = None,
    page: int = 1,
    page_size: int = 25,
) -> dict:
    page_size = min(max(int(page_size or 25), 1), 200)
    page = max(int(page or 1), 1)
    offset = (page - 1) * page_size

    where = ["uf = :uf", "municipality = :city"]
    params: dict = {"uf": uf, "city": city}
    if category:
        where.append("category = :category")
        params["category"] = category
    if q:
        where.append("(trade_name LIKE :q OR legal_name LIKE :q)")
        params["q"] = f"%{q}%"

    where_sql = " AND ".join(where)
    total_row = conn.execute(
        f"SELECT COUNT(*) AS n FROM establishments WHERE {where_sql}", params
    ).fetchone()

    rows = conn.execute(
        f"""
        SELECT * FROM establishments
        WHERE {where_sql}
        ORDER BY COALESCE(trade_name, legal_name), cnpj
        LIMIT :limit OFFSET :offset
        """,
        {**params, "limit": page_size, "offset": offset},
    ).fetchall()

    return {
        "data": [dict(r) for r in rows],
        "page": page,
        "page_size": page_size,
        "total": total_row["n"] if total_row else 0,
    }


def list_data_sources(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT * FROM data_sources ORDER BY id").fetchall()
    return [dict(r) for r in rows]


def list_etl_runs(conn: sqlite3.Connection, limit: int = 20) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM etl_metadata ORDER BY id DESC LIMIT :limit", {"limit": limit}
    ).fetchall()
    return [dict(r) for r in rows]


def list_ufs(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        "SELECT DISTINCT uf FROM city_aggregates ORDER BY uf"
    ).fetchall()
    return [r["uf"] for r in rows]
