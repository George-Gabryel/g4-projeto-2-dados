"""Conexões de leitura para as fontes de dados do ARGOS."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[2]
HISTORICO = ROOT / "argos-analise" / "dados" / "argos.db"
SINAN = ROOT / "saida" / "arboviroses.db"
SNAPSHOT = ROOT / "frontend" / "data" / "sinan-recife-2026.json"


def sqlite_leitura(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


@contextmanager
def neon_leitura(url: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(url, connect_timeout=4, row_factory=dict_row) as db:
        db.read_only = True
        db.execute("SET LOCAL statement_timeout = '4s'")
        yield db
