"""Real notification/pipeline logic with FireTuner I/O stubbed; no game engine."""
import asyncio
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from civ_mcp.action_view import ActionView, lua_text, result_message
from civ_mcp import server


class ResultMessages(unittest.TestCase):
    def test_blocked_move_is_not_reported_as_success(self):
        text, failed = result_message('MOVING_TO|55,19|now_at:50,23|BLOCKED (mountain)')
        self.assertTrue(failed)
        self.assertIn('未移动', text)

    def test_partial_move_reports_actual_position(self):
        text, failed = result_message('MOVING_TO|55,19|now_at:50,23|STOPPED_MID_PATH')
        self.assertFalse(failed)
        self.assertIn('(50,23)', text)
        self.assertNotIn('(55,19)', text)

    def test_attack_estimate_is_not_a_confirmed_kill(self):
        text, failed = result_message('Combat Estimate\nRANGE_ATTACK|pre_hp:18/100\nPost-combat: ~0/18 (estimate)')
        self.assertFalse(failed)
        self.assertIn('以游戏实际变化为准', text)

    def test_no_moves_and_nested_error(self):
        self.assertTrue(result_message('Combat Estimate\nError: NO_MOVES')[1])

    def test_uncertain_production_is_not_reported_as_confirmed(self):
        text, failed = result_message('MAYBE:PRODUCING|UNIT_SCOUT|canStart=false')
        self.assertFalse(failed)
        self.assertIn('尚未确认', text)

    def test_lua_text_cannot_end_literal(self):
        value = '中文 ]=]; error("injection") --\n]==]'
        literal = lua_text(value)
        self.assertTrue(literal.startswith('[===['))
        self.assertTrue(literal.endswith(']===]'))


class ActionPipeline(unittest.IsolatedAsyncioTestCase):
    async def run_action(self, tool='unit_action', ui_fails=False, cancel=False):
        order = []
        class Connection:
            async def execute_write(self, code, timeout=2):
                order.append('start' if 'phase=[=[\nstart' in code else 'result')
                if ui_fails:
                    raise ConnectionError('UI unavailable')
                return ['AGENT_VIEW|READY']
        view = ActionView(Connection(), Path('/test/AgentView'))
        context = types.SimpleNamespace(request_context=types.SimpleNamespace(
            lifespan_context=types.SimpleNamespace(action_view=view)))
        async def game(*args, **kwargs):
            order.append('game')
            if cancel:
                raise asyncio.CancelledError()
            return 'Error: NO_MOVES'
        with patch.object(server, '_logged_impl', game):
            if cancel:
                with self.assertRaises(asyncio.CancelledError):
                    await server._logged(context, tool, {'unit_id':1,'action':'move'}, None)
            else:
                result = await server._logged(context, tool, {'unit_id':1,'action':'move'}, None)
                self.assertEqual(result, 'Error: NO_MOVES')
        return order

    async def test_focus_precedes_operation_and_result_follows(self):
        self.assertEqual(await self.run_action(), ['start','game','result'])

    async def test_ui_failure_never_replays_game_operation(self):
        with self.assertLogs('civ_mcp.action_view', level='WARNING'):
            order = await self.run_action(ui_fails=True)
        self.assertEqual(order.count('game'), 1)
        self.assertEqual(order, ['start','game','result'])

    async def test_queries_do_not_steal_camera_or_clear_result(self):
        self.assertEqual(await self.run_action(tool='get_units'), ['game'])

    async def test_cancellation_preserved_without_replaying_action(self):
        self.assertEqual(await self.run_action(cancel=True), ['start','game','result'])


if __name__ == '__main__':
    unittest.main()
