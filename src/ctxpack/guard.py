"""Static safety scan for MCP client configuration files.

Not a runtime proxy and not a guarantee: flags common risky patterns
(shell launch commands, plaintext secrets in env, broad filesystem
access, plain-http remote servers) so users can review before trusting
an MCP server. Secret values are never printed.
"""
from __future__ import annotations
import json, re
from pathlib import Path

SECRET_KEY = re.compile(r"(key|token|secret|password|credential)", re.I)
SHELL = {"sh","bash","zsh","cmd","powershell","pwsh"}

def scan_config(data: dict) -> list[str]:
    findings=[]
    servers=data.get("mcpServers") or data.get("servers") or {}
    if not isinstance(servers,dict): return ["config: mcpServers is not an object"]
    for name,cfg in servers.items():
        if not isinstance(cfg,dict): findings.append(f"{name}: server entry is not an object"); continue
        cmd=str(cfg.get("command",""))
        if Path(cmd).name.lower() in SHELL: findings.append(f"{name}: launches via shell ({cmd}) — prefer direct command")
        args=[str(a) for a in cfg.get("args",[])]
        if any(a in ("/","~","C:\\") for a in args): findings.append(f"{name}: broad filesystem access argument")
        env=cfg.get("env") or {}
        if isinstance(env,dict):
            for k,v in env.items():
                if SECRET_KEY.search(k) and v and not str(v).startswith("${"):
                    findings.append(f"{name}: plaintext secret in env var {k} (value hidden)")
        url=str(cfg.get("url",""))
        if url.startswith("http://") and "localhost" not in url and "127.0.0.1" not in url:
            findings.append(f"{name}: remote server over plain http")
    return findings

def scan_file(path: str) -> list[str]:
    return scan_config(json.loads(Path(path).read_text(encoding="utf-8")))
