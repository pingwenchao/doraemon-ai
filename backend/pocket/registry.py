"""四次元口袋注册表：将秘密道具暴露为标准 OpenAI Function Calling 工具。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

GadgetHandler = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


@dataclass
class Gadget:
    name: str
    display_name: str
    description: str
    parameters: dict[str, Any]
    handler: GadgetHandler
    icon: str = "🔔"
    sample_prompt: str = ""
    requires_confirmation: bool = False
    source: str = "builtin"
    ui_meta: dict[str, Any] = field(default_factory=dict)

    def to_openai_tool(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": f"【秘密道具：{self.display_name}】{self.description}",
                "parameters": self.parameters,
            },
        }

    def to_public_info(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "display_name": self.display_name,
            "description": self.description,
            "icon": self.icon,
            "sample_prompt": self.sample_prompt,
            "requires_confirmation": bool(self.requires_confirmation),
            "source": self.source,
        }


class PocketRegistry:
    def __init__(self) -> None:
        self._gadgets: dict[str, Gadget] = {}

    def register(self, gadget: Gadget) -> None:
        self._gadgets[gadget.name] = gadget

    def unregister_by_source(self, source: str) -> int:
        to_remove = [name for name, g in self._gadgets.items() if g.source == source]
        for name in to_remove:
            self._gadgets.pop(name, None)
        return len(to_remove)

    def get(self, name: str) -> Gadget | None:
        return self._gadgets.get(name)

    def list_gadgets(self) -> list[dict[str, Any]]:
        return [g.to_public_info() for g in self._gadgets.values()]

    def to_openai_tools(self) -> list[dict[str, Any]]:
        return [g.to_openai_tool() for g in self._gadgets.values()]

    async def execute(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        gadget = self._gadgets.get(name)
        if gadget is None:
            return {
                "gadget_name": "未知道具",
                "tool": name,
                "ok": False,
                "result": f"四次元口袋里暂时找不到名为 {name} 的道具。",
            }

        try:
            payload = await gadget.handler(arguments or {})
            response: dict[str, Any] = {
                "gadget_name": gadget.display_name,
                "icon": gadget.icon,
                "tool": gadget.name,
                "source": gadget.source,
                "ok": bool(payload.get("ok", True)),
                "result": str(payload.get("result", "")),
            }
            if payload.get("ui_card") is not None:
                response["ui_card"] = payload["ui_card"]
            return response
        except Exception as exc:
            return {
                "gadget_name": gadget.display_name,
                "icon": gadget.icon,
                "tool": gadget.name,
                "source": gadget.source,
                "ok": False,
                "result": f"使用「{gadget.display_name}」时出错了：{exc}",
            }
