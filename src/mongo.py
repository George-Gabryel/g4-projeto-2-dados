"""Conexão com o MongoDB Atlas, usado para guardar dados extraídos de APIs
externas (não os dados das planilhas, que vão direto para o Neon).

Lê do ambiente:
    MONGODB_URI  string de conexão do Atlas (mongodb+srv://...)
    MONGODB_DB   nome do banco (padrão: "projeto")

As variáveis vêm do .env; se não estiverem lá, cai no atlas-credentials.env
gerado pelo onboarding do Atlas. Nenhum dos dois arquivos vai para o git.
"""
import os
from functools import cache
from pathlib import Path

from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.collection import Collection
from pymongo.database import Database

RAIZ = Path(__file__).resolve().parent.parent
load_dotenv(RAIZ / ".env")
# O atlas-credentials.env completa o que faltar no .env. Se o .env ainda tiver
# o valor de exemplo do .env.example (mongodb+srv://<usuario>:<senha>@...),
# ele é tratado como não definido.
_uri_exemplo = "<" in os.getenv("MONGODB_URI", "")
load_dotenv(RAIZ / "atlas-credentials.env", override=_uri_exemplo)

BANCO_PADRAO = "projeto"


@cache
def cliente() -> MongoClient:
    """Cliente do Atlas criado uma única vez, só quando precisar."""
    uri = os.getenv("MONGODB_URI")
    if not uri:
        raise RuntimeError("MONGODB_URI não definido no .env (veja o .env.example)")
    return MongoClient(uri, appname="g4-projeto-2-dados", serverSelectionTimeoutMS=10_000, tz_aware=True)


def banco(nome: str | None = None) -> Database:
    return cliente()[nome or os.getenv("MONGODB_DB") or BANCO_PADRAO]


def colecao(nome: str, nome_banco: str | None = None) -> Collection:
    return banco(nome_banco)[nome]


def testar_conexao() -> bool:
    """Faz um ping no cluster; lança exceção se não conseguir conectar."""
    cliente().admin.command("ping")
    return True


if __name__ == "__main__":
    testar_conexao()
    print(f"Conectado ao Atlas. Banco '{banco().name}', coleções: {banco().list_collection_names()}")
