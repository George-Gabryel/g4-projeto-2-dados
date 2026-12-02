"""Inicia o servidor com python -m src.argos_mcp."""

from .servidor import mcp


if __name__ == "__main__":
    mcp.run(transport="stdio")
