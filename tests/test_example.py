"""Exercise the documented CLI using only the synthetic public example."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills/multi-agent-router/scripts/audit_trace.py"
EXAMPLE = ROOT / "examples/handoff.json"


class ExampleTests(unittest.TestCase):
    def run_audit(self, *options):
        result = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--format", "json", "--strict",
             *options, str(EXAMPLE)],
            capture_output=True, text=True,
        )
        self.assertIn(result.returncode, (0, 1), result.stderr)
        return result.returncode, json.loads(result.stdout)

    def test_completion_without_a_close_tool(self):
        code, report = self.run_audit("--no-close-tool")
        self.assertEqual(code, 0)
        self.assertEqual(report["total_spawns"], 1)
        self.assertEqual(report["verified_slot_releases"], 0)
        self.assertEqual(report["active_at_exit"], [])
        self.assertEqual(report["unclosed_at_exit"], ["/root/parser"])

    def test_completion_when_close_is_required(self):
        code, report = self.run_audit("--require-close")
        self.assertEqual(code, 1)
        self.assertIn("UNCLOSED_CHILDREN_AT_EXIT",
                      [item["code"] for item in report["violations"]])
