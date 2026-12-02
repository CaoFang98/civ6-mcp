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
