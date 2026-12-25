#!/usr/bin/env python3
"""A restart of invidious-postgres must be short (argocd-projects#497).

Postgres first does a "smart" shutdown: it refuses new connections and waits
smartShutdownTimeout seconds for open sessions to end. Invidious keeps its
connection open, so the wait runs to the end. With one instance nothing else
can serve: on kind, a restart refused new connections for 194 s at the old
default of 180, and for 13-16 s at 0. A cluster with a standby is not checked.

Run:  python3 -m unittest tests.test_postgres_shutdown -v
"""
from __future__ import annotations

import unittest

from tests.test_postgres_placement import one, rendered


def skips_smart_shutdown(spec):
    """Unset is not enough: the stored value stays 180 (the old default)."""
    return spec.get("instances") != 1 or spec.get("smartShutdownTimeout") == 0


class Checker(unittest.TestCase):
    """The checker itself, so a green result is not a vacuous one."""

    def test_one_instance_needs_an_explicit_zero(self):
        self.assertTrue(skips_smart_shutdown({"instances": 1, "smartShutdownTimeout": 0}))
        self.assertFalse(skips_smart_shutdown({"instances": 1, "smartShutdownTimeout": 180}))
        self.assertFalse(skips_smart_shutdown({"instances": 1}))


class Shutdown(unittest.TestCase):
    def test_a_restart_does_not_wait_for_open_sessions(self):
        spec = one(rendered(), "Cluster", "invidious-postgres")["spec"]
        self.assertTrue(skips_smart_shutdown(spec), spec.get("smartShutdownTimeout"))


if __name__ == "__main__":
    unittest.main()
