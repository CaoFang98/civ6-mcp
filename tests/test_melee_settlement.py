import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from civ_mcp.game_state import GameState
from civ_mcp import lua as lq


class MeleeSettlementTest(unittest.IsolatedAsyncioTestCase):
    async def attack(self, observations):
        self.writes = []
        async def execute(code):
            self.writes.append(code)
            if code == lq.build_attack_unit(1, 2, 3):
                return ["MELEE_DEFENDER|63|11|6", "OK:MELEE_ATTACK|enemy HP:6 -> 6/100"]
            if code == lq.build_melee_settlement_query(1, 2, 3, 63, 11, 6):
                return [next(observations)]
            return []
        game = GameState(SimpleNamespace(execute_write=execute))
        game.dismiss_popup = AsyncMock()
        with patch("civ_mcp.game_state.asyncio.sleep", AsyncMock()):
            return await game.attack_unit(1, 2, 3)

    async def test_delayed_capture_waits_without_resubmitting(self):
        await self.attack(iter(["MELEE_PENDING", "MELEE_PENDING", "MELEE_SETTLED"]))
        self.assertEqual(self.writes.count(lq.build_attack_unit(1, 2, 3)), 1)
        self.assertEqual(self.writes.count(lq.build_melee_settlement_query(1, 2, 3, 63, 11, 6)), 3)

    async def test_unconfirmed_combat_stops_before_returning_success(self):
        with self.assertRaisesRegex(RuntimeError, "no confirmed outcome"):
            await self.attack(iter(["MELEE_PENDING"] * 20))
        self.assertEqual(self.writes.count(lq.build_attack_unit(1, 2, 3)), 1)
