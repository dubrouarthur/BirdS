"""Bird's engine: the agent of Bird's agentic modes (docs/audit/2026-12-12/engine-everywhere-DESIGN.md).

The engine works in the person's Atelier machine; everything a person sees and every rule stays Bird's. This package
holds the pieces that live on Bird's server: which modes run on the engine (``modes``), the turn's MCP token and
session (``session``), the sealed store of tool calls and their cards (``store``), Bird's tools as the engine sees
them (``catalog``), their execution on Bird's own code path (``execute``) and the MCP protocol (``mcp_server``).
Nothing is imported here: each module is loaded where it is used.
"""
