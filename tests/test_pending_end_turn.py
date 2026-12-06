"""A submitted turn can advance during diplomacy while new-turn blockers appear."""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from civ_mcp import end_turn
from civ_mcp.game_state import GameState


class PendingEndTurnTest(unittest.IsolatedAsyncioTestCase):
    async def test_poll_original_submission_before_handling_new_turn_blockers(self):
        conn = SimpleNamespace(execute_read=AsyncMock(return_value=[]), execute_write=AsyncMock())
        game = GameState(conn)
        game._pending_end_turn = True
        game._pending_end_turn_from = 28
        game._last_snapshot = SimpleNamespace(turn=28)
        game.get_diplomacy_sessions = AsyncMock(return_value=[])
        game.get_pending_deals = AsyncMock(return_value=[])
        game.check_game_over = AsyncMock(side_effect=[None, SimpleNamespace(
            victory_type="VICTORY_SCIENCE", is_defeat=False)])
        with patch.object(end_turn, "_get_turn_number", AsyncMock(return_value=29)), \
             patch.object(end_turn.asyncio, "sleep", AsyncMock()):
            result = await end_turn.execute_end_turn(game)
        self.assertTrue(result.startswith("Turn 28 -> 29"))
        self.assertFalse(game._pending_end_turn)
        conn.execute_write.assert_not_awaited()

    async def test_failed_snapshot_uses_a_fresh_turn_before_submitting(self):
        conn = SimpleNamespace(execute_read=AsyncMock(return_value=[]), execute_write=AsyncMock())
        game = GameState(conn)
        game._last_snapshot = SimpleNamespace(turn=13)
        game._take_snapshot = AsyncMock(side_effect=ValueError("could not read units"))
        game.check_game_over = AsyncMock(return_value=SimpleNamespace(
            victory_type="VICTORY_SCIENCE", is_defeat=False))
        with patch.object(end_turn, "_get_turn_number", AsyncMock(side_effect=[14, 14, 15])), \
             patch.object(end_turn.asyncio, "sleep", AsyncMock()):
            result = await end_turn._advance_or_finish_turn(game)
        self.assertTrue(result.startswith("Turn 14 -> 15"))
        conn.execute_write.assert_awaited_once()

    async def test_missing_turn_number_blocks_a_new_submission(self):
        conn = SimpleNamespace(execute_read=AsyncMock(return_value=[]), execute_write=AsyncMock())
        game = GameState(conn)
        game._last_snapshot = SimpleNamespace(turn=13)
        game._take_snapshot = AsyncMock(side_effect=ValueError("could not read units"))
        with patch.object(end_turn, "_get_turn_number", AsyncMock(return_value=None)):
            result = await end_turn._advance_or_finish_turn(game)
        self.assertTrue(result.startswith("ERR:TURN_UNKNOWN|"))
        conn.execute_write.assert_not_awaited()

    async def test_units_blocker_is_not_bypassed_when_can_end_turn_misreports_true(self):
        async def fake_read(lua):
            if "UNITS_NEED_ORDERS" in lua:
                return ["UNITS_NEED_ORDERS"]
            return []

        async def fake_write(lua):
            if "BLOCKING|" in lua:
                return ["BLOCKING|ENDTURN_BLOCKING_UNITS|指挥单位"]
            if "UI.CanEndTurn()" in lua:
                return ["CAN_END"]
            if "ACTION_ENDTURN" in lua:
                raise AssertionError("ACTION_ENDTURN must not be submitted when ENDTURN_BLOCKING_UNITS is active")
            return []

        conn = SimpleNamespace(execute_read=AsyncMock(side_effect=fake_read), execute_write=AsyncMock(side_effect=fake_write))
        game = GameState(conn)
        game.get_diplomacy_sessions = AsyncMock(return_value=[])
        game.get_pending_deals = AsyncMock(return_value=[])
        game.dismiss_popup = AsyncMock(return_value="none")
        game.get_world_congress = AsyncMock(return_value=SimpleNamespace(turns_until_next=10, is_in_session=False, resolutions=[]))
        game.check_game_over = AsyncMock(return_value=None)
        with patch.object(end_turn, "_get_turn_number", AsyncMock(return_value=12)):
            result = await end_turn.execute_end_turn(game)
        self.assertIn("Cannot end turn", result)
        self.assertIn("Move or skip remaining units", result)
