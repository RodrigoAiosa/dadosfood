from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def load_dotenv(path: Path) -> None:
    """Carrega variaveis de um arquivo .env simples (KEY=VALUE por linha)."""
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def env_bool(key: str, default: bool) -> bool:
    value = os.environ.get(key)
    if value is None:
        return default
    return value.lower() in {"1", "true", "yes", "sim", "y"}


@dataclass(frozen=True)
class Settings:
    db_path: Path
    receita_base_url: str
    receita_share_url: str
    temp_dir: Path
    import_only_active: bool
    municipality_coords_csv: Path | None


def load_settings() -> Settings:
    load_dotenv(PROJECT_ROOT / ".env")
    coords = os.environ.get("MUNICIPALITY_COORDS_CSV", "").strip()
    return Settings(
        db_path=Path(os.environ.get("FOODBI_DB_PATH", str(PROJECT_ROOT / "data" / "foodbi.db"))),
        receita_base_url=os.environ.get(
            "RECEITA_BASE_URL",
            "https://arquivos.receitafederal.gov.br/dados/cnpj/dados_abertos_cnpj/",
        ),
        # Compartilhamento publico usado como alternativa quando o indice direto
        # retorna 404 (mesmo mecanismo do foodbi-etl original).
        receita_share_url=os.environ.get(
            "RECEITA_SHARE_URL",
            "https://arquivos.receitafederal.gov.br/index.php/s/gn672Ad4CF8N6TK?dir=/Dados/Cadastros/CNPJ",
        ),
        temp_dir=Path(os.environ.get("FOODBI_TEMP_DIR", "/tmp/foodbi-streamlit")),
        import_only_active=env_bool("IMPORT_ONLY_ACTIVE", True),
        municipality_coords_csv=Path(coords) if coords else None,
    )
