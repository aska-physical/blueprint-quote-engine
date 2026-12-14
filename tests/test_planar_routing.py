"""SYNTHETIC_EXAMPLE_DO_NOT_BID. Replay column paths, switches and cut budgets."""
from fractions import Fraction as Q
from itertools import combinations
from random import Random
from unittest.mock import patch
from dataclasses import replace
import unittest

from blueprint_engine import column_switch, cut_embedding, certify_routing
from blueprint_engine import routing_stock_benchmark as bench
from blueprint_engine.routing_stock_benchmark import _floyd, layout


class PlanarRoutingTests(unittest.TestCase):
    def check_model(self, graph, root, seed):
        points, edges, lengths = graph
        expected = _floyd(len(points), edges, lengths)
        model = column_switch(*graph, root)
        self.assertEqual(model.heights[:len(points)], tuple(expected[root]))
        self.assertEqual(list(model.distances()), list(map(tuple, expected)))
        for i, j, end in model.prefixes:
            self.assertEqual((i+1) % len(model.paths), j)
            k = model.paths[i].index(end)
            self.assertEqual(model.paths[i][:k+1], model.paths[j][:k+1])
        self.assertEqual(len(model.terminals), len(edges)-len(points)+1)
        for a, b, tip in model.terminals:
            self.assertEqual(model.paths[a][-1], tip)
            self.assertEqual(model.paths[b][-1], tip)
            u, v = model.paths[a][-2], model.paths[b][-2]
            length = lengths[edges.index((u, v) if (u, v) in edges else (v, u))]
            self.assertEqual(2*model.heights[tip], length + model.heights[u] + model.heights[v])
        for (a, b, _), (x, y, _) in combinations(model.terminals, 2):
            self.assertEqual(a < x < b, a < y < b)

        embedding = cut_embedding(*graph, seed=seed)
        cuts = list(embedding.cuts())
        for i, j in combinations(range(len(points)), 2):
            d = embedding.distance(i, j)
            self.assertGreater(d, 0)
            self.assertLessEqual(d, expected[i][j])
            self.assertEqual(d, sum(w for mask, w in cuts if ((mask >> i) ^ (mask >> j)) & 1))
        for (i, j), w in zip(edges, lengths):
            self.assertLessEqual(embedding.distance(i, j), w)
        return embedding

    def test_randomized_chases_room_blocks_and_grids(self):
        rng = Random(83)
        pairs = 0
        for seed in range(12):
            kind = ("grid", "rooms", "chase", "corridor")[seed % 4]
            points, edges, lengths = layout(kind, 5, 2 if kind == "chase" else 3, seed)
            pts = tuple((Q(x, 7), Q(y, 13)) for x, y in points)
            embedding = self.check_model((pts, edges, lengths), rng.randrange(len(pts)), seed)
            pairs += sum(len(p) == 2 for p in embedding.portals)
        self.assertGreater(pairs, 0)

    def test_equal_height_tips_trees_and_arbitrary_precision(self):
        square = ((0, 0), (1, 0), (1, 1), (0, 1))
        edges = ((0, 1), (1, 2), (2, 3), (3, 0))
        graph = (square, edges, (1,)*4)
        self.check_model(graph, 0, -1)
        model = column_switch(*graph)
        i, j, tip = model.terminals[0]
        self.assertTrue(any(model.heights[model.paths[k][-2]] == model.heights[tip] for k in (i, j)))
        self.check_model((square, edges[:-1], (1, 2, 3)), 0, 1)
        self.check_model((square[:1], (), ()), 0, 1)
        self.check_model((square, edges, (1, 2, 3, 4 + Q(1, 10**90))), 3, 2)

    def test_component_refinement_on_a_tree(self):
        points = ((0, 0), (1, 1), (-1, 1), (0, -1))
        graph = points, ((0, 1), (0, 2), (0, 3)), (2, 2, 2)
        result = cut_embedding(*graph, roots=1, seed=2)
        self.assertEqual(result.roots, (0,))
        # Equal heights, but the inactive root disconnects each pair of
        # leaves. The refined half alone recovers half the tree distance.
        for i, j in combinations((1, 2, 3), 2):
            self.assertGreaterEqual(result.distance(i, j), 2)
        self.assertEqual(list(result.cuts()), list(cut_embedding(*graph, roots=1, seed=2).cuts()))

    def test_benchmark_rejects_injected_false_release(self):
        sheet, probes = next(bench._sheets())
        real = certify_routing(sheet)
        wrong = replace(real, verdict="RELEASE", order=real.witness[0], witness=None)
        with patch.object(bench, "_sheets", return_value=[(sheet, probes)]), \
                patch.object(bench, "certify_routing", return_value=wrong):
            report = bench._routing()
        self.assertEqual(report["false_releases"], 1)
        self.assertEqual(report["failures"], [0])

    def test_baseline_and_edge_scaling(self):
        graph = bench._metric(*layout("grid", 8, 4, 32))
        matrix = bench._embed(graph, 32, 4)._matrix
        reference = bench._bourgain(graph.adj, 32)
        x, y = bench._distortion(graph, matrix, reference)
        self.assertGreaterEqual(x, 1)
        self.assertGreaterEqual(y, 1)

    def test_unsplit_crossing_and_invalid_metrics_fail_closed(self):
        square = ((0, 0), (1, 0), (1, 1), (0, 1))
        for graph in [
            (square, ((0, 2), (1, 3), (0, 1)), (1, 1, 1)),
            (square, ((0, 1), (2, 3)), (1, 1)),
            (square[:2], ((0, 1),), (0,)), (square[:2], ((0, 1),), (1.0,)),
            (square[:2], ((0, 1), (1, 0)), (1, 1)),
            (((0, 0), (1, 0), (2, 0)), ((0, 1), (0, 2)), (1, 2)),
        ]:
            for method in column_switch, cut_embedding:
                with self.assertRaises(ValueError):
                    method(*graph)
