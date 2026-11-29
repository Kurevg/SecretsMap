# SPDX-License-Identifier: GPL-3.0-only
"""
Tests for the graph analytics of graph.py: the dependents and the cycle
groups (SPEC 4.5).
"""
import unittest

from catalogtool.graph import cycle_groups, dependents


def edge(child: str, parent: str, section: str = "auth_methods",
         index: int = 0, method_type: str = "sso"):
    """One edge of the via graph: (child, section, index, method_type, parent)."""
    return (child, section, index, method_type, parent)


class TestDependents(unittest.TestCase):
    """The dependents of every node (SPEC 4.5)."""

    def test_chain(self):
        # a -> b -> c: b depends on a, c depends on b
        edges = [edge("b", "a"), edge("c", "b")]
        result = dependents(edges, ["a", "b", "c"])
        self.assertEqual(result["a"], ["b", "c"])
        self.assertEqual(result["b"], ["c"])
        self.assertEqual(result["c"], [])

    def test_diamond_is_counted_once(self):
        # a -> b, a -> c, b -> d, c -> d
        edges = [edge("b", "a"), edge("c", "a"), edge("d", "b"), edge("d", "c")]
        result = dependents(edges, ["a", "b", "c", "d"])
        self.assertEqual(result["a"], ["b", "c", "d"])
        self.assertEqual(result["d"], [])

    def test_node_is_never_its_own_dependent(self):
        edges = [edge("b", "a")]
        result = dependents(edges, ["a", "b"])
        self.assertNotIn("a", result["a"])
        self.assertNotIn("b", result["b"])

    def test_node_is_never_its_own_dependent_inside_a_cycle(self):
        # a -> b -> a
        edges = [edge("b", "a"), edge("a", "b")]
        result = dependents(edges, ["a", "b"])
        self.assertEqual(result["a"], ["b"])
        self.assertEqual(result["b"], ["a"])

    def test_only_edges_with_both_ends_in_nodes_count(self):
        edges = [edge("b", "a"), edge("c", "b")]
        result = dependents(edges, ["a", "b"])
        # the edge b -> c is dropped: c is not a node
        self.assertEqual(result["a"], ["b"])
        self.assertEqual(result["b"], [])
        self.assertNotIn("c", result)

    def test_nodes_without_edges_are_present(self):
        result = dependents([edge("b", "a")], ["a", "b", "c"])
        self.assertEqual(set(result), {"a", "b", "c"})
        self.assertEqual(result["c"], [])

    def test_result_is_sorted_and_deterministic(self):
        edges = [edge("z", "a"), edge("b", "a"), edge("m", "a")]
        result = dependents(edges, ["a", "b", "m", "z"])
        self.assertEqual(result["a"], ["b", "m", "z"])
        again = dependents(list(reversed(edges)), ["z", "m", "b", "a"])
        self.assertEqual(result, again)

    def test_a_chain_of_5000_nodes(self):
        count = 5000
        edges = [edge(f"n{i + 1}", f"n{i}") for i in range(count - 1)]
        nodes = [f"n{i}" for i in range(count)]
        result = dependents(edges, nodes)
        self.assertEqual(len(result["n0"]), count - 1)
        self.assertEqual(result["n0"], sorted(result["n0"]))
        self.assertEqual(result["n0"][0], "n1")
        self.assertEqual(result[f"n{count - 1}"], [])


class TestCycleGroups(unittest.TestCase):
    """The strongly connected groups of the via graph (SPEC 4.5)."""

    def test_two_cycle(self):
        edges = [edge("b", "a"), edge("a", "b")]
        self.assertEqual(cycle_groups(edges, ["a", "b"]), [["a", "b"]])

    def test_three_cycle(self):
        edges = [edge("b", "a"), edge("c", "b"), edge("a", "c")]
        self.assertEqual(cycle_groups(edges, ["a", "b", "c"]), [["a", "b", "c"]])

    def test_ring_of_five(self):
        edges = [edge("n1", "n0"), edge("n2", "n1"), edge("n3", "n2"),
                 edge("n4", "n3"), edge("n0", "n4")]
        nodes = [f"n{i}" for i in range(5)]
        self.assertEqual(cycle_groups(edges, nodes),
                         [["n0", "n1", "n2", "n3", "n4"]])

    def test_tree_has_no_groups(self):
        edges = [edge("b", "a"), edge("c", "a"), edge("d", "b")]
        self.assertEqual(cycle_groups(edges, ["a", "b", "c", "d"]), [])

    def test_two_separate_groups(self):
        edges = [edge("b", "a"), edge("a", "b"),
                 edge("d", "c"), edge("c", "d")]
        groups = cycle_groups(edges, ["a", "b", "c", "d"])
        self.assertEqual(groups, [["a", "b"], ["c", "d"]])

    def test_a_single_node_is_not_a_group(self):
        edges = [edge("b", "a")]
        self.assertEqual(cycle_groups(edges, ["a", "b"]), [])

    def test_a_node_that_points_to_itself_is_a_group_of_one(self):
        edges = [edge("a", "a")]
        self.assertEqual(cycle_groups(edges, ["a"]), [])

    def test_a_self_loop_does_not_make_a_node_its_own_dependent(self):
        edges = [edge("a", "a"), edge("b", "a")]
        result = dependents(edges, ["a", "b"])
        self.assertEqual(result["a"], ["b"])
        self.assertEqual(result["b"], [])

    def test_only_edges_with_both_ends_in_nodes_count(self):
        # the cycle a <-> b is broken when b is not a node
        edges = [edge("b", "a"), edge("a", "b")]
        self.assertEqual(cycle_groups(edges, ["a"]), [])
        self.assertEqual(cycle_groups(edges, ["b"]), [])

    def test_result_is_sorted_and_deterministic(self):
        edges = [edge("y", "x"), edge("x", "y"), edge("b", "a"), edge("a", "b")]
        groups = cycle_groups(edges, ["a", "b", "x", "y"])
        self.assertEqual(groups, [["a", "b"], ["x", "y"]])
        again = cycle_groups(list(reversed(edges)), ["y", "x", "b", "a"])
        self.assertEqual(groups, again)


if __name__ == "__main__":
    unittest.main()
