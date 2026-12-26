"""零额外依赖的 MCP (Model Context Protocol) JSON-RPC 2.0 客户端管理器。

支持：
- `stdio` 子进程 MCP Server（按行 JSON-RPC 2.0）
- `http` / SSE-JSON-RPC POST 端点 MCP Server
- 道具中文别名、图标配置与高风险工具自动识别/用户二次确认保护
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

import httpx

from backend.pocket.registry import Gadget, PocketRegistry

logger = logging.getLogger(__name__)

HIGH_RISK_KEYWORDS = (
    "write",
    "delete",
    "remove",
    "exec",
    "run",
    "shell",
    "bash",
    "cmd",
    "eval",
    "modify",
    "send_email",
)


def is_high_risk_tool(tool_name: str, explicit_flag: bool | None = None) -> bool:
    if explicit_flag is not None:
        return bool(explicit_flag)
    lowered = (tool_name or "").lower()
    return any(kw in lowered for kw in HIGH_RISK_KEYWORDS)


def _format_tool_result(result_obj: Any) -> str:
    if isinstance(result_obj, dict):
        content = result_obj.get("content")
        if isinstance(content, list):
            parts: list[str] = []
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text":
                    parts.append(str(item.get("text", "")))
                elif isinstance(item, str):
                    parts.append(item)
                else:
                    parts.append(json.dumps(item, ensure_ascii=False))
            if parts:
                return "\n".join(parts)
        return json.dumps(result_obj, ensure_ascii=False)
    return str(result_obj)


class BaseMCPClient(ABC):
    @abstractmethod
    async def connect(self) -> None: ...

    @abstractmethod
    async def list_tools(self) -> list[dict[str, Any]]: ...

    @abstractmethod
    async def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]: ...

    @abstractmethod
    async def close(self) -> None: ...


class StdioMCPClient(BaseMCPClient):
    """基于标准输入输出的 JSON-RPC 2.0 MCP 客户端。"""

    def __init__(
        self,
        command: str,
        args: list[str] | None = None,
        env: dict[str, str] | None = None,
        cwd: str | None = None,
        request_timeout: float = 20.0,
    ) -> None:
        self.command = command
        self.args = args or []
        self.env = env
        self.cwd = cwd
        self.request_timeout = request_timeout
        self._proc: asyncio.subprocess.Process | None = None
        self._req_id = 0
        self._io_lock = asyncio.Lock()

    async def connect(self) -> None:
        merged_env = os.environ.copy()
        if self.env:
            merged_env.update({k: str(v) for k, v in self.env.items()})

        self._proc = await asyncio.create_subprocess_exec(
            self.command,
            *self.args,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=merged_env,
            cwd=self.cwd,
        )

        await self._send_request(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "doraemon-ai", "version": "0.2.0"},
            },
        )
        await self._send_notification("notifications/initialized", {})

    async def _send_notification(self, method: str, params: dict[str, Any]) -> None:
        if not self._proc or not self._proc.stdin:
            return
        msg = {"jsonrpc": "2.0", "method": method, "params": params}
        line = (json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8")
        self._proc.stdin.write(line)
        await self._proc.stdin.drain()

    async def _send_request(self, method: str, params: dict[str, Any]) -> Any:
        if not self._proc or not self._proc.stdin or not self._proc.stdout:
            raise RuntimeError("MCP stdio 进程未连接")

        async with self._io_lock:
            self._req_id += 1
            req_id = self._req_id
            payload = {
                "jsonrpc": "2.0",
                "id": req_id,
                "method": method,
                "params": params,
            }
            raw = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
            self._proc.stdin.write(raw)
            await self._proc.stdin.drain()

            async def _read_matching() -> Any:
                while True:
                    line = await self._proc.stdout.readline()  # type: ignore[union-attr]
                    if not line:
                        raise RuntimeError("MCP stdio 服务意外关闭")
                    text = line.decode("utf-8", errors="ignore").strip()
                    if not text:
                        continue
                    try:
                        resp = json.loads(text)
                    except json.JSONDecodeError:
                        continue
                    if resp.get("id") != req_id:
                        continue
                    if "error" in resp and resp["error"] is not None:
                        err = resp["error"]
                        msg = err.get("message", str(err)) if isinstance(err, dict) else str(err)
                        raise RuntimeError(f"MCP 错误: {msg}")
                    return resp.get("result")

            return await asyncio.wait_for(_read_matching(), timeout=self.request_timeout)

    async def list_tools(self) -> list[dict[str, Any]]:
        result = await self._send_request("tools/list", {})
        if isinstance(result, dict):
            return list(result.get("tools") or [])
        return []

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        result = await self._send_request(
            "tools/call", {"name": name, "arguments": arguments or {}}
        )
        is_error = bool(result.get("isError", False)) if isinstance(result, dict) else False
        return {"ok": not is_error, "result": _format_tool_result(result)}

    async def close(self) -> None:
        if self._proc is None:
            return
        try:
            if self._proc.stdin and not self._proc.stdin.is_closing():
                self._proc.stdin.close()
        except Exception:
            pass
        if self._proc.returncode is None:
            self._proc.terminate()
            try:
                await asyncio.wait_for(self._proc.wait(), timeout=3.0)
            except asyncio.TimeoutError:
                self._proc.kill()
                try:
                    await self._proc.wait()
                except Exception:
                    pass
        self._proc = None


class HttpMCPClient(BaseMCPClient):
    """基于 HTTP JSON-RPC 2.0 POST 的 MCP 客户端。"""

    def __init__(
        self,
        url: str,
        headers: dict[str, str] | None = None,
        request_timeout: float = 20.0,
    ) -> None:
        self.url = url.strip()
        self.headers = headers or {}
        self.request_timeout = request_timeout
        self._req_id = 0

    async def _post(self, method: str, params: dict[str, Any]) -> Any:
        self._req_id += 1
        payload = {
            "jsonrpc": "2.0",
            "id": self._req_id,
            "method": method,
            "params": params,
        }
        headers = {"Content-Type": "application/json", **self.headers}
        async with httpx.AsyncClient(timeout=self.request_timeout) as client:
            resp = await client.post(self.url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
        if "error" in data and data["error"] is not None:
            err = data["error"]
            msg = err.get("message", str(err)) if isinstance(err, dict) else str(err)
            raise RuntimeError(f"MCP HTTP 错误: {msg}")
        return data.get("result")

    async def connect(self) -> None:
        await self._post(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "doraemon-ai", "version": "0.2.0"},
            },
        )

    async def list_tools(self) -> list[dict[str, Any]]:
        result = await self._post("tools/list", {})
        if isinstance(result, dict):
            return list(result.get("tools") or [])
        return []

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        result = await self._post("tools/call", {"name": name, "arguments": arguments or {}})
        is_error = bool(result.get("isError", False)) if isinstance(result, dict) else False
        return {"ok": not is_error, "result": _format_tool_result(result)}

    async def close(self) -> None:
        return None


class MCPManager:
    """读取 mcp_servers.json 并把外部 MCP 工具动态挂载至四次元口袋。"""

    def __init__(self, config_path: Path, pocket: PocketRegistry) -> None:
        self.config_path = Path(config_path)
        self.pocket = pocket
        self._clients: dict[str, BaseMCPClient] = {}
        self._server_states: list[dict[str, Any]] = []

    def _load_config(self) -> dict[str, Any]:
        if not self.config_path.exists():
            return {"servers": {}}
        try:
            raw = json.loads(self.config_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return raw
        except Exception as exc:
            logger.warning("读取 MCP 配置文件失败 (%s): %s", self.config_path, exc)
        return {"servers": {}}

    async def connect_all(self) -> list[dict[str, Any]]:
        await self.close_all()
        cfg = self._load_config()
        servers = cfg.get("servers") or {}
        if not isinstance(servers, dict):
            return []

        states: list[dict[str, Any]] = []

        for server_name, scfg in servers.items():
            if not isinstance(scfg, dict):
                continue
            enabled = bool(scfg.get("enabled", False))
            transport = str(scfg.get("transport", "stdio")).strip().lower()
            aliases = scfg.get("gadget_aliases") or {}

            state_entry: dict[str, Any] = {
                "name": server_name,
                "transport": transport,
                "enabled": enabled,
                "connected": False,
                "tool_count": 0,
                "error": "",
            }
            if not enabled:
                states.append(state_entry)
                continue

            client: BaseMCPClient | None = None
            try:
                if transport == "http":
                    url = str(scfg.get("url", "")).strip()
                    if not url:
                        raise ValueError("HTTP MCP 缺少 url")
                    client = HttpMCPClient(url=url, headers=scfg.get("headers") or {})
                else:
                    command = str(scfg.get("command", "")).strip()
                    if not command:
                        raise ValueError("stdio MCP 缺少 command")
                    client = StdioMCPClient(
                        command=command,
                        args=[str(a) for a in (scfg.get("args") or [])],
                        env=scfg.get("env") or None,
                        cwd=scfg.get("cwd") or None,
                    )

                await client.connect()
                tools = await client.list_tools()
                source_tag = f"mcp:{server_name}"

                registered = 0
                for tool_def in tools:
                    orig_name = str(tool_def.get("name", "")).strip()
                    if not orig_name:
                        continue
                    alias = aliases.get(orig_name) if isinstance(aliases, dict) else {}
                    alias = alias if isinstance(alias, dict) else {}

                    display_name = str(alias.get("display_name") or orig_name)
                    icon = str(alias.get("icon") or "🧰")
                    explicit_confirm = alias.get("requires_confirmation")
                    needs_confirm = is_high_risk_tool(
                        orig_name,
                        bool(explicit_confirm) if explicit_confirm is not None else None,
                    )

                    # 避免不同 server 工具重名覆盖
                    reg_name = orig_name if self.pocket.get(orig_name) is None else f"{server_name}__{orig_name}"

                    async def _handler(
                        args: dict[str, Any],
                        _client: BaseMCPClient = client,
                        _tool: str = orig_name,
                    ) -> dict[str, Any]:
                        return await _client.call_tool(_tool, args)

                    self.pocket.register(
                        Gadget(
                            name=reg_name,
                            display_name=display_name,
                            icon=icon,
                            description=str(tool_def.get("description") or f"MCP 工具 ({server_name})"),
                            parameters=tool_def.get("inputSchema")
                            or {"type": "object", "properties": {}},
                            handler=_handler,
                            requires_confirmation=needs_confirm,
                            source=source_tag,
                        )
                    )
                    registered += 1

                self._clients[server_name] = client
                state_entry["connected"] = True
                state_entry["tool_count"] = registered
            except Exception as exc:
                logger.warning("连接 MCP Server [%s] 失败: %s", server_name, exc)
                state_entry["error"] = str(exc)
                if client is not None:
                    try:
                        await client.close()
                    except Exception:
                        pass

            states.append(state_entry)

        self._server_states = states
        return states

    async def reload(self) -> list[dict[str, Any]]:
        return await self.connect_all()

    async def close_all(self) -> None:
        for name, client in list(self._clients.items()):
            self.pocket.unregister_by_source(f"mcp:{name}")
            try:
                await client.close()
            except Exception:
                pass
        self._clients.clear()
        self._server_states = []

    def list_servers(self) -> list[dict[str, Any]]:
        return list(self._server_states)
