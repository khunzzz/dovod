"""Check the ground truth of the generated examples independently of DOVOD."""
import ast
import operator
import unittest

from joint import CASES


def polynomial(node):
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return 0, lambda x, t: node.value
    if isinstance(node, ast.Name) and node.id in ("x", "t"):
        return 1, lambda x, t: x if node.id == "x" else t
    if not isinstance(node, ast.BinOp):
        raise ValueError(f"unsupported expression: {node}")
    op = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul}[type(node.op)]
    a, left = polynomial(node.left)
    b, right = polynomial(node.right)
    degree = a + b if op is operator.mul else max(a, b)
    return degree, lambda x, t: op(left(x, t), right(x, t))


class JointCases(unittest.TestCase):
    def test_identities_and_controls(self):
        for group, examples in CASES.items():
            for expr in examples:
                with self.subTest(group=group, expr=expr):
                    formulas = expr if isinstance(expr, tuple) else (expr, expr)
                    (a, inner), (b, outer) = [
                        polynomial(ast.parse(f, mode="eval").body) for f in formulas
                    ]
                    # Integer interpolation in each variable proves a formal
                    # identity, which stays valid after reduction to the field.
                    points = range(max(a, b) + 1)
                    for x in points:
                        for t in points:
                            self.assertEqual(inner(x, t), outer(x, t))
                    # At x=0 both t=0 and t=1 satisfy the constraint. The
                    # two '+' outputs differ by a nonzero, small integer.
                    delta = 2 * abs(inner(0, 0) - inner(0, 1))
                    self.assertGreater(delta, 0)
                    self.assertLess(delta, 2**32)
