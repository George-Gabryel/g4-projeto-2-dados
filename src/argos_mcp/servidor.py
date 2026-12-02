"""Registra as consultas do ARGOS como ferramentas do servidor FastMCP."""

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from .consultas import indicadores_ovt, notificacoes_sinan, resumo_edl

mcp = FastMCP("ARGOS GeoVigilância")
LEITURA = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)

mcp.add_tool(indicadores_ovt, annotations=LEITURA)
mcp.add_tool(resumo_edl, annotations=LEITURA)
mcp.add_tool(notificacoes_sinan, annotations=LEITURA)
