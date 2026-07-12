#!/usr/bin/env python3
"""CLI de carga de dados do FoodBI (Python + Streamlit).

Equivalente ao `foodbi-etl full-load` do projeto original, mas grava
direto num SQLite unico usado pelo dashboard Streamlit (sem MySQL).

Exemplos
--------
Testar com uma UF, usando arquivos baixados manualmente:

    python scripts/carregar_dados.py full-load --local-dir downloads/2026-06 --only-uf SP --dry-run

Carga completa de uma UF:

    python scripts/carregar_dados.py full-load --local-dir downloads/2026-06 --only-uf SP

Carga full Brasil (demora e usa varios GB), tentando o indice oficial direto:

    python scripts/carregar_dados.py full-load

Importar coordenadas (latitude/longitude) dos municipios depois da carga:

    python scripts/carregar_dados.py import-coords /tmp/municipios.csv
"""

from __future__ import annotations

import argparse
import logging
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from foodbi.config import load_settings
from foodbi.coords import import_coords
from foodbi.db import connect, init_db
from foodbi.downloader import (
    download_release_files,
    latest_release,
    list_local_zip_files,
    list_release_files,
    wanted_files,
)
from foodbi.parser import load_establishments, parse_municipalities, rebuild_aggregates

LOGGER = logging.getLogger("carregar_dados")


def setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="carregar_dados")
    parser.add_argument("--verbose", action="store_true", help="Exibe logs detalhados.")
    sub = parser.add_subparsers(dest="command", required=True)

    full = sub.add_parser("full-load", help="Baixa/processa a base oficial e grava no SQLite do dashboard.")
    full.add_argument("--only-uf", help="Filtra uma UF para teste ou carga parcial, ex: SP.")
    full.add_argument("--release", help="Usa uma pasta mensal especifica, ex: 2026-06. Por padrao usa a mais recente.")
    full.add_argument("--local-dir", help="Usa uma pasta local com ZIPs ja baixados manualmente da Receita.")
    full.add_argument("--keep-downloads", action="store_true", help="Mantem ZIPs e arquivos temporarios ao final.")
    full.add_argument("--force-download", action="store_true", help="Baixa novamente mesmo se o ZIP ja existir.")
    full.add_argument("--dry-run", action="store_true", help="So conta os registros filtrados, sem gravar no banco final.")

    coords = sub.add_parser("import-coords", help="Importa latitude/longitude de municipios a partir de CSV pequeno.")
    coords.add_argument("csv_path", help="CSV com colunas incluindo siafi_id (ou ibge_code), latitude, longitude.")
    return parser


def run_full_load(args: argparse.Namespace) -> int:
    settings = load_settings()
    init_db(settings)
    started_at = datetime.now(timezone.utc)
    only_uf = args.only_uf.upper() if args.only_uf else None

    local_dir = Path(args.local_dir).expanduser() if args.local_dir else None
    release_name = args.release or (local_dir.name if local_dir else None)
    run_dir = settings.temp_dir / f"run-{started_at.strftime('%Y%m%d-%H%M%S')}"
    download_dir = run_dir / "downloads"
    run_dir.mkdir(parents=True, exist_ok=True)

    try:
        if local_dir:
            LOGGER.info("Usando ZIPs locais em: %s", local_dir)
            paths = list_local_zip_files(local_dir, extract_dir=run_dir / "local-zips")
            release_name = release_name or local_dir.name
        else:
            LOGGER.info(
                "Nenhum --local-dir informado. Tentando indice oficial direto: %s",
                settings.receita_base_url,
            )
            LOGGER.info(
                "Se isso falhar (404), baixe manualmente pelo compartilhamento publico: %s",
                settings.receita_share_url,
            )
            release = latest_release(settings.receita_base_url)
            if args.release:
                release = type(release)(
                    name=args.release,
                    url=f"{settings.receita_base_url.rstrip('/')}/{args.release}/",
                )
            release_name = release.name
            LOGGER.info("Release Receita selecionado: %s", release.name)
            files = wanted_files(list_release_files(release))
            LOGGER.info("Arquivos selecionados: %s", ", ".join(files))
            paths = download_release_files(release, files, download_dir, force=args.force_download)

        by_name = {path.name.lower(): path for path in paths}
        municipios_zip = next(path for name, path in by_name.items() if name.startswith("municipios"))
        establishment_zips = [path for name, path in by_name.items() if name.startswith("estabelecimentos")]

        municipalities = parse_municipalities(municipios_zip)

        conn = connect(settings)
        try:
            stats = load_establishments(
                conn,
                establishment_zips,
                municipalities,
                only_uf=only_uf,
                import_only_active=settings.import_only_active,
                release=release_name,
                dry_run=args.dry_run,
            )
            if args.dry_run:
                LOGGER.info("Dry-run finalizado. Registros filtrados: %s", stats["filtered"])
            else:
                rebuild_aggregates(conn, only_uf=only_uf)
                conn.execute(
                    """
                    INSERT INTO etl_metadata
                      (source, source_release, mode, only_uf, import_only_active,
                       establishments_read, establishments_imported, companies_read, companies_matched,
                       started_at, finished_at, notes)
                    VALUES (?, ?, 'full-load', ?, ?, ?, ?, 0, 0, ?, ?, ?)
                    """,
                    (
                        "receita_federal_dados_abertos",
                        release_name,
                        only_uf,
                        1 if settings.import_only_active else 0,
                        stats["read"],
                        stats["filtered"],
                        started_at.strftime("%Y-%m-%d %H:%M:%S"),
                        datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
                        "Carga local filtrada por CNAEs de alimentacao e situacao ativa.",
                    ),
                )
                conn.commit()
                LOGGER.info("Carga concluida. Estabelecimentos importados: %s", stats["filtered"])
        finally:
            conn.close()
    finally:
        if args.keep_downloads:
            LOGGER.info("Arquivos mantidos em: %s", run_dir)
        else:
            shutil.rmtree(run_dir, ignore_errors=True)
            LOGGER.info("Arquivos temporarios removidos.")
    return 0


def run_import_coords(args: argparse.Namespace) -> int:
    settings = load_settings()
    init_db(settings)
    conn = connect(settings)
    try:
        import_coords(conn, Path(args.csv_path).expanduser())
    finally:
        conn.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    setup_logging(args.verbose)
    if args.command == "full-load":
        return run_full_load(args)
    if args.command == "import-coords":
        return run_import_coords(args)
    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
