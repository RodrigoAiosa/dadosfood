"""Download/localizacao dos ZIPs oficiais de CNPJ da Receita Federal.

Adaptado do subprojeto foodbi-etl original. Segue a mesma logica:
1. tenta o indice publico direto (RECEITA_BASE_URL);
2. se falhar, orienta a usar o compartilhamento publico (Nextcloud)
   e uma pasta local com os ZIPs baixados manualmente.

Referencia oficial:
https://arquivos.receitafederal.gov.br/dados/cnpj/dados_abertos_cnpj/

Compartilhamento publico (usado quando o indice direto retorna 404):
https://arquivos.receitafederal.gov.br/index.php/s/gn672Ad4CF8N6TK?dir=/Dados/Cadastros/CNPJ
"""

from __future__ import annotations

import logging
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin

import requests

LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class ReceitaRelease:
    name: str
    url: str


def latest_release(base_url: str) -> ReceitaRelease:
    response = requests.get(base_url, timeout=30)
    response.raise_for_status()
    releases = sorted(set(re.findall(r'href="(\d{4}-\d{2})/"', response.text)))
    if not releases:
        raise RuntimeError(
            f"Nenhuma pasta mensal encontrada em {base_url}. "
            "Use --local-dir com arquivos baixados manualmente pelo compartilhamento publico."
        )
    name = releases[-1]
    return ReceitaRelease(name=name, url=urljoin(base_url, f"{name}/"))


def list_release_files(release: ReceitaRelease) -> list[str]:
    response = requests.get(release.url, timeout=30)
    response.raise_for_status()
    return sorted(set(re.findall(r'href="([^"]+\.zip)"', response.text, flags=re.IGNORECASE)))


def wanted_files(files: list[str], include_companies: bool = True) -> list[str]:
    prefixes = ["Estabelecimentos", "Municipios", "Cnaes"]
    if include_companies:
        prefixes.append("Empresas")
    return [
        name
        for name in files
        if any(name.lower().startswith(prefix.lower()) for prefix in prefixes)
    ]


def list_local_zip_files(local_dir: Path, extract_dir: Path | None = None) -> list[Path]:
    """Localiza os ZIPs esperados numa pasta local baixada manualmente.

    Aceita tanto os ZIPs soltos (Estabelecimentos0.zip, Empresas0.zip,
    Municipios.zip, Cnaes.zip) quanto um pacote unico (ex: 2026-06.zip)
    contendo esses arquivos dentro, extraindo apenas os necessarios.
    """
    if not local_dir.exists():
        raise RuntimeError(f"Pasta local nao encontrada: {local_dir}")
    files = sorted(p for p in local_dir.iterdir() if p.is_file() and p.suffix.lower() == ".zip")
    wanted_names = set(wanted_files([p.name for p in files]))
    selected = [p for p in files if p.name in wanted_names]
    if selected:
        return selected

    nested: list[Path] = []
    for package in files:
        try:
            with zipfile.ZipFile(package) as archive:
                members = [n for n in archive.namelist() if n.lower().endswith(".zip")]
                wanted_nested = [
                    m for m in members if Path(m).name in set(wanted_files([Path(m).name]))
                ]
                if wanted_nested:
                    if extract_dir is None:
                        raise RuntimeError("extract_dir e obrigatorio para ZIP externo com ZIPs internos.")
                    extract_dir.mkdir(parents=True, exist_ok=True)
                    LOGGER.info("Extraindo seletivamente ZIPs internos de %s", package.name)
                    for member in wanted_nested:
                        target = extract_dir / Path(member).name
                        if not target.exists() or target.stat().st_size == 0:
                            with archive.open(member) as source, target.open("wb") as dest:
                                while True:
                                    chunk = source.read(1024 * 1024)
                                    if not chunk:
                                        break
                                    dest.write(chunk)
                        nested.append(target)
        except zipfile.BadZipFile:
            LOGGER.warning("Ignorando ZIP invalido: %s", package)
    if nested:
        return sorted(nested)

    raise RuntimeError(
        f"Nenhum ZIP esperado encontrado em {local_dir}. "
        "Coloque Estabelecimentos0.zip..Estabelecimentos9.zip, "
        "Empresas0.zip..Empresas9.zip, Municipios.zip e Cnaes.zip nessa pasta "
        "(ou um unico ZIP contendo todos eles)."
    )


def download_file(url: str, destination: Path, force: bool = False) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and destination.stat().st_size > 0 and not force:
        LOGGER.info("Reusando arquivo existente: %s", destination)
        return destination

    tmp = destination.with_suffix(destination.suffix + ".part")
    LOGGER.info("Baixando %s", url)
    with requests.get(url, stream=True, timeout=(30, 120)) as response:
        response.raise_for_status()
        with tmp.open("wb") as handle:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    handle.write(chunk)
    tmp.replace(destination)
    return destination


def download_release_files(
    release: ReceitaRelease, files: list[str], download_dir: Path, force: bool = False
) -> list[Path]:
    return [
        download_file(urljoin(release.url, name), download_dir / name, force=force)
        for name in files
    ]
