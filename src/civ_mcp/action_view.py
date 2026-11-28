"""Display-only action notifications using the existing FireTuner connection."""
from __future__ import annotations

import asyncio
import logging
import json
import os
import re
from contextlib import suppress
from pathlib import Path

log = logging.getLogger(__name__)

DESCRIPTIONS = {
    "move": "移动", "attack": "攻击", "fortify": "驻防", "skip": "跳过行动",
    "found_city": "建立城市", "improve": "建造改良设施", "repair": "修复设施",
    "remove_improvement": "拆除改良设施", "remove_feature": "移除地貌",
    "build_route": "修建道路", "automate": "自动探索", "heal": "治疗",
    "alert": "警戒", "sleep": "待命", "delete": "解散单位",
    "trade_route": "安排贸易路线", "activate": "激活伟人",
    "sacrifice_charges": "投入建造次数", "spread_religion": "传播宗教",
    "teleport": "转移商人", "set_city_production": "安排城市生产",
    "set_research": "选择研究", "city_attack": "城市远程攻击",
    "upgrade_unit": "升级单位", "promote_unit": "晋升单位",
    "skip_remaining_units": "安排剩余单位待机", "end_turn": "结束回合",
    "purchase_item": "购买单位或建筑", "purchase_tile": "购买地块",
    "set_policies": "调整政策", "change_government": "更换政体",
    "respond_to_trade": "回应交易", "respond_to_diplomacy": "回应外交",
}


def lua_text(value: str) -> str:
    """Quote arbitrary text without allowing it to become executable Lua."""
    equals = "="
    while f"]{equals}]" in value:
        equals += "="
    return f"[{equals}[\n{value}]{equals}]"


def result_message(result: str) -> tuple[str, bool]:
    failed = bool(re.search(
        r"(?:^|\n)(?:Error:|ERR[:|]|Cannot end turn|HANG[:|])|\|BLOCKED|"
        r"\b(?:NO_MOVES|OUT_OF_RANGE|CANNOT_[A-Z_]+|SILENT_FAILURE)\b", result,
    ))
    if failed:
        if "NO_MOVES" in result or "no moves remaining" in result.lower():
            return "未执行：本回合行动力已用尽", True
        if "BLOCKED" in result:
            return "未移动：路径受阻", True
        if "OUT_OF_RANGE" in result:
            return "未执行：目标超出射程", True
        return "未完成：" + result.splitlines()[-1][:180], True
    if "MAYBE:" in result:
        return "指令已提交，尚未确认执行结果", False
    position = re.search(r"now_at:(\d+),(\d+)", result)
    if position:
        text = f"已移动至 ({position[1]},{position[2]})"
        if "STOPPED_MID_PATH" in result:
            text += "；未到终点，行动力已用尽"
        return text, False
    turn = re.search(r"Turn (\d+) -> (\d+)", result)
    if turn:
        return f"回合已推进：{turn[1]} → {turn[2]}", False
    if any(code in result for code in ("MELEE_ATTACK|", "RANGE_ATTACK|", "AIR_ATTACK|", "CITY_RANGE_ATTACK|")):
        return "攻击指令已提交；战果以游戏实际变化为准", False
    for code, message in {
        "REPAIRING|": "修复指令已提交", "IMPROVING|": "建造改良设施指令已提交",
        "REMOVING_FEATURE|": "移除地貌指令已提交", "PRODUCING|": "生产项目已设置",
        "RESEARCHING|": "科技研究已设置", "PROGRESSING|": "市政研究已设置",
        "UPGRADED|": "单位已升级", "AUTOMATED|": "已安排自动探索",
        "HEALING|": "已安排治疗", "SKIPPED": "已跳过本次行动",
        "FORTIFIED|": "已安排驻防或待机", "ALERT|": "已安排警戒",
    }.items():
        if code in result:
            return message, False
    return "游戏返回：" + (result.splitlines()[0][:180] if result else "无详情"), False


class ActionView:
    def __init__(self, conn, context_path: Path):
        self.conn = conn
        self.context_path = context_path
        self.lock = asyncio.Lock()
        self.sequence = 0
        self._warned = False
        self._status_task = None

    def start(self) -> None:
        path = os.environ.get("CIV_MCP_AGENT_STATUS_FILE")
        if path:
            self._status_task = asyncio.create_task(self._watch_status(Path(path)))

    async def stop(self) -> None:
        if self._status_task:
            self._status_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._status_task
        await self.notify({"phase": "status", "state": "代理已断开", "model": os.environ.get("CIV_MCP_AGENT_MODEL", "未指定模型")})

    async def _watch_status(self, path: Path) -> None:
        previous = None
        rendered = {}
        while True:
            try:
                raw = path.read_text()
                if raw != previous:
                    event = json.loads(raw)
                    entries = event.pop("entries", [])
                    event["phase"] = "status"
                    if await self.notify(event):
                        previous = raw
                        for entry in entries:
                            key = entry.get("entry_id")
                            if key and entry != rendered.get(key):
                                if await self.notify({**entry, "phase": "entry"}):
                                    rendered[key] = entry.copy()
                        active = {entry.get("entry_id") for entry in entries}
                        rendered = {key: value for key, value in rendered.items() if key in active}
            except (OSError, ValueError):
                pass
            await asyncio.sleep(0.75)

    @staticmethod
    def observes(tool: str) -> bool:
        return not tool.startswith("get_") and tool not in {"list_saves", "dismiss_popup"}

    def event(self, tool: str, params: dict, phase: str, result: str = "") -> dict:
        message, failed = result_message(result) if phase == "result" else ("", False)
        event = {"id": self.sequence, "tool": tool, "phase": phase,
                 "description": DESCRIPTIONS.get(str(params.get("action", "")).lower(), DESCRIPTIONS.get(tool, "执行游戏操作")),
                 "message": message, "failed": failed,
                 "timeline_managed": bool(os.environ.get("CIV_MCP_AGENT_STATUS_FILE"))}
        for key in ("unit_id", "city_id", "item_name", "target_x", "target_y"):
            if key in params:
                event[key] = params[key]
        return event

    async def notify(self, event: dict) -> bool:
        fields = []
        for key, value in event.items():
            literal = ("true" if value else "false") if isinstance(value, bool) else (
                str(value) if isinstance(value, int) else lua_text(str(value)))
            fields.append(f"{key}={literal}")
        lua = (
            "if not (ExposedMembers.AgentView and ExposedMembers.AgentView.ready and ExposedMembers.AgentView.version == 5) then "
            "pcall(function() ContextPtr:LoadNewContext("
            + lua_text(str(self.context_path)) + ") end) end; "
            "if ExposedMembers.AgentView and ExposedMembers.AgentView.ready then "
            "LuaEvents.AgentViewFloat_Notify({" + ",".join(fields) + "}); "
            "print('AGENT_VIEW|READY') else print('AGENT_VIEW|UNAVAILABLE') end; print('---END---')"
        )
        try:
            lines = await self.conn.execute_write(lua, timeout=2.0)
            ready = "AGENT_VIEW|READY" in lines
            if not ready and not self._warned:
                log.warning("Agent View UI is unavailable; game actions remain enabled")
                self._warned = True
            return ready
        except Exception:
            if not self._warned:
                log.warning("Agent View notification failed; game action is not retried", exc_info=True)
                self._warned = True
            return False

    async def before(self, tool: str, params: dict) -> None:
        self.sequence += 1
        if await self.notify(self.event(tool, params, "start")):
            # Give the UI a frame before an instantaneous game operation.
            await asyncio.sleep(0.05)

    async def after(self, tool: str, params: dict, result: str) -> None:
        await self.notify(self.event(tool, params, "result", result))
