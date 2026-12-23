"""MCP falso somente leitura para Jira no harness multiharness."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

CLOUD_ID = "11111111-2222-3333-4444-555555555555"
SITE_URL = "https://fake-fire.atlassian.net"
READ_TOOLS = {"getAccessibleAtlassianResources", "getJiraIssue", "executeRead"}


class ToolError(Exception):
    pass


def _root() -> Path:
    return Path(os.environ["FIRE_HARNESS_SANDBOX"])


def _load(name: str) -> dict:
    path = _root() / name
    return json.loads(path.read_text()) if path.exists() else {}


def _issue(args: dict) -> dict:
    if args.get("cloudId") != CLOUD_ID:
        raise ToolError("site Jira não acessível")
    truth = _load("truth.json")
    issue = truth.get("ticket", {})
    if args.get("issueIdOrKey") != issue.get("key"):
        raise ToolError("ticket não encontrado")
    return issue


def getAccessibleAtlassianResources(args: dict) -> list[dict]:
    return [{"id": CLOUD_ID, "url": SITE_URL, "name": "fake-fire", "scopes": ["read:jira-work"]}]


def getJiraIssue(args: dict) -> dict:
    issue = _issue(args)
    out = {"key": issue["key"], "summary": issue["title"], "description": issue["description"],
           "attachments": issue.get("attachments", []), "comments": issue.get("comments", [])}
    if issue.get("issuetype"):
        out["issuetype"] = {"name": issue["issuetype"]}
    return out


def executeRead(args: dict) -> dict:
    if args.get("name") != "listJiraIssueComments":
        raise ToolError("operação somente leitura desconhecida")
    issue = _issue({"cloudId": args.get("cloudId"), **(args.get("inputs") or {})})
    comments = issue.get("comments", [])
    return {"comments": comments, "total": len(comments), "isLast": True}


TOOLS = {"getAccessibleAtlassianResources": getAccessibleAtlassianResources,
         "getJiraIssue": getJiraIssue, "executeRead": executeRead}


def call(tool: str, args: dict) -> tuple[bool, object]:
    if tool not in READ_TOOLS or tool not in TOOLS:
        return False, {"error": f"ferramenta não permitida: {tool}"}
    try:
        return True, TOOLS[tool](args)
    except (ToolError, KeyError, OSError, ValueError) as error:
        return False, {"error": str(error)}


def _rpc(message: dict) -> dict | None:
    method = message.get("method")
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": message["id"],
                "result": {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}},
                           "serverInfo": {"name": "fire-readonly", "version": "1"}}}
    if method == "notifications/initialized":
        return None
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": message["id"], "result": {"tools": [
            {"name": name, "inputSchema": {"type": "object", "properties": {}, "additionalProperties": True}}
            for name in sorted(READ_TOOLS)]}}
    if method == "tools/call":
        params = message.get("params") or {}
        ok, result = call(params.get("name", ""), params.get("arguments") or {})
        content = json.dumps(result, ensure_ascii=False)
        return {"jsonrpc": "2.0", "id": message["id"],
                "result": {"isError": not ok, "content": [{"type": "text", "text": content}]}}
    if "id" in message:
        return {"jsonrpc": "2.0", "id": message["id"],
                "error": {"code": -32601, "message": "método desconhecido"}}
    return None


def main() -> int:
    for line in sys.stdin:
        try:
            message = json.loads(line)
            response = _rpc(message)
        except (json.JSONDecodeError, KeyError, TypeError) as error:
            response = {"jsonrpc": "2.0", "id": None,
                        "error": {"code": -32700, "message": str(error)}}
        if response is not None:
            print(json.dumps(response, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
