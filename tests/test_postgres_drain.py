#!/usr/bin/env python3
"""A node drain can evict invidious-postgres (homelab#3126, homelab#2450).

CNPG gives every primary a PodDisruptionBudget. With one instance that budget
allows 0 evictions, so `kubectl drain` never finishes and the unattended node
reboot refuses the node. The owner chose one instance without the budget: a
short outage per reboot, instead of a standby.

The two settings belong together. With a second instance the budget is what
keeps the primary up until the standby has taken over, so it must come back.

Run:  python3 -m unittest tests.test_postgres_drain -v
"""
from __future__ import annotations

import unittest

from tests.test_postgres_placement import one, rendered


def pdb_matches_instances(spec):
    """One instance: enablePDB is false. More: it is not (CNPG's default is true)."""
    disabled = spec.get("enablePDB") is False
    return disabled if spec.get("instances") == 1 else not disabled


class Checker(unittest.TestCase):
    """The checker itself, so a green result is not a vacuous one."""

    def test_one_instance_needs_the_budget_off(self):
        self.assertTrue(pdb_matches_instances({"instances": 1, "enablePDB": False}))
        self.assertFalse(pdb_matches_instances({"instances": 1, "enablePDB": True}))
        self.assertFalse(pdb_matches_instances({"instances": 1}))

    def test_two_instances_need_the_budget_back(self):
        self.assertTrue(pdb_matches_instances({"instances": 2}))
        self.assertFalse(pdb_matches_instances({"instances": 2, "enablePDB": False}))


class Drain(unittest.TestCase):
    def test_a_drain_can_evict_the_database(self):
        spec = one(rendered(), "Cluster", "invidious-postgres")["spec"]
        self.assertTrue(pdb_matches_instances(spec),
                        {k: spec.get(k) for k in ("instances", "enablePDB")})


if __name__ == "__main__":
    unittest.main()
