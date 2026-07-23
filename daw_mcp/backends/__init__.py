"""DAW backends implementing the unified, DAW-agnostic command model defined
in daw_mcp.commands. Two backends are planned: reaper/ (full control via
reapy + a forked Lua bridge) and flstudio/ (offline .flp generation via PyFLP,
plus live transport/mixer control via a vendored Flapi).
"""
