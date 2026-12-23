import ast
import unittest
from pathlib import Path
from linebot_app.command_registry import REGISTRY, EXECUTION_ROUTES, allowed, resolve_execution

class ExecutionTests(unittest.TestCase):
    def test_all_registered_commands_have_routes(self):
        self.assertEqual(set(REGISTRY), set(EXECUTION_ROUTES))
        tree = ast.parse((Path(__file__).resolve().parents[1] / 'linebot_app' / 'message_handler.py').read_text())
        routes = {n.comparators[0].value for n in ast.walk(tree) if isinstance(n, ast.Compare) and isinstance(n.left, ast.Name) and n.left.id == 'route' and isinstance(n.comparators[0], ast.Constant)}
        self.assertEqual(routes, set(EXECUTION_ROUTES.values()))
        self.assertFalse(any(isinstance(n, ast.Name) and n.id == 'command_authorized' for n in ast.walk(tree)))
    def test_execution_permission_matrix(self):
        for key in REGISTRY:
            for admin in (False, True):
                for granted in ((), (key,)):
                    with self.subTest(key=key, admin=admin, granted=granted):
                        route, denial = resolve_execution(key, admin=admin, granted=granted)
                        self.assertEqual(route is not None, allowed(key, admin=admin, granted=granted))
                        self.assertEqual(bool(denial), route is None)
    def test_unknown_and_denied(self):
        self.assertEqual(resolve_execution(None), (None, None))
        self.assertIsNone(resolve_execution('unknown', admin=True)[0])
        self.assertEqual(resolve_execution('stats user')[1], '사용 권한이 없어요.')
