#!/usr/bin/env python3
"""invidious-postgres stays on CORE, off the GPU node (homelab D-047).

invidious, the only pod that queries this DB, runs on a CORE worker. The
primary was on k8s-node-hpm-01, which is alone on the MAIN side of the Deco
Wi-Fi backhaul (homelab architecture/network-topology.md), so every query
crossed it (homelab#2075).

So the Cluster carries a REQUIRED node affinity, in one term (D-047 as
amended 2026-12-03):
  * homelab/segment In [core]            -- the backhaul side (audited label)
  * homelab/role NotIn [small-model-gpu] -- not node-01, the GPU node
and NO control-plane term. The 11-13 rule's `control-plane DoesNotExist`
kept the DB off hpm-02 (an agnostic node) and on node-01; the owner dropped
it: "node-01 and max-01 are special because of their hardware, the rest
should be agnostic". max-01 and controller-01 stay out by their taints, so
this leaves node-02 and hpm-02 (Postgres beside hpm-02's etcd is an accepted
cost). longhorn-cnpg is dataLocality: disabled, so the volume follows the pod.

Renders overlays/: the cluster gets the rendered output, not the raw file.

Run:  python3 -m unittest tests.test_postgres_placement -v
"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def rendered():
    out = subprocess.run(["kubectl", "kustomize", str(ROOT / "overlays")],
                         check=True, capture_output=True, text=True).stdout
    return [d for d in yaml.safe_load_all(out) if d]


def one(docs, kind, name):
    hits = [d for d in docs if d["kind"] == kind and d["metadata"]["name"] == name]
    if len(hits) != 1:
        raise AssertionError(f"expected exactly one {kind}/{name}, got {len(hits)}")
    return hits[0]


SEGMENT = "homelab/segment"
ROLE = "homelab/role"
CONTROL_PLANE = "node-role.kubernetes.io/control-plane"
CORE = {"key": SEGMENT, "operator": "In", "values": ["core"]}
NOT_GPU = {"key": ROLE, "operator": "NotIn", "values": ["small-model-gpu"]}
# The 11-13 term, dropped 2026-12-03: it kept the DB off hpm-02 (agnostic)
# and on node-01 (the GPU node).
NO_CP = {"key": CONTROL_PLANE, "operator": "DoesNotExist"}


def placed_per_d047(node_affinity):
    """True iff EVERY required term is CORE + not the GPU node, with no control-plane term.

    Required terms are ORed, so one term without both expressions lets the
    pod onto MAIN or onto node-01. A control-plane term (either operator)
    is the rule D-047 dropped on 2026-12-03.
    """
    req = (node_affinity or {}).get("requiredDuringSchedulingIgnoredDuringExecution") or {}
    terms = req.get("nodeSelectorTerms") or []
    if not terms:
        return False

    def ok(term):
        exprs = term.get("matchExpressions") or []
        return (CORE in exprs and NOT_GPU in exprs
                and not any(e.get("key") == CONTROL_PLANE for e in exprs))

    return all(ok(t) for t in terms)


def _req(*terms):
    return {"requiredDuringSchedulingIgnoredDuringExecution": {"nodeSelectorTerms": list(terms)}}


class Checker(unittest.TestCase):
    """The checker itself, so a green result is not a vacuous one."""

    def test_rejects_missing_and_preferred_only(self):
        self.assertFalse(placed_per_d047(None))
        self.assertFalse(placed_per_d047({"preferredDuringSchedulingIgnoredDuringExecution": [
            {"weight": 100, "preference": {"matchExpressions": [CORE, NOT_GPU]}}]}))

    def test_rejects_the_old_control_plane_term(self):
        self.assertFalse(placed_per_d047(_req({"matchExpressions": [CORE, NO_CP]})))
        # Even beside the new expressions: it would still exclude hpm-02.
        self.assertFalse(placed_per_d047(_req({"matchExpressions": [CORE, NOT_GPU, NO_CP]})))

    def test_rejects_a_missing_gpu_exclusion(self):
        self.assertFalse(placed_per_d047(_req({"matchExpressions": [CORE]})))

    def test_rejects_a_missing_core_pin(self):
        self.assertFalse(placed_per_d047(_req({"matchExpressions": [NOT_GPU]})))

    def test_rejects_main_or_both_segments(self):
        self.assertFalse(placed_per_d047(_req({"matchExpressions": [
            {"key": SEGMENT, "operator": "In", "values": ["main"]}, NOT_GPU]})))
        self.assertFalse(placed_per_d047(_req({"matchExpressions": [
            {"key": SEGMENT, "operator": "In", "values": ["core", "main"]}, NOT_GPU]})))

    def test_rejects_an_ored_escape_term(self):
        self.assertFalse(placed_per_d047(_req({"matchExpressions": [CORE, NOT_GPU]},
                                              {"matchExpressions": [CORE]})))

    def test_accepts_both_in_one_term(self):
        self.assertTrue(placed_per_d047(_req({"matchExpressions": [CORE, NOT_GPU]})))


class Placement(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cluster = one(rendered(), "Cluster", "invidious-postgres")

    def test_cluster_is_placed_per_d047(self):
        aff = self.cluster["spec"].get("affinity") or {}
        self.assertTrue(placed_per_d047(aff.get("nodeAffinity")), aff)

    def test_cluster_is_single_instance(self):
        # A second instance would need its own anti-affinity answer: with
        # only node-02/hpm-02 eligible, both could land on one node (n8n today).
        self.assertEqual(self.cluster["spec"]["instances"], 1)


if __name__ == "__main__":
    unittest.main()
