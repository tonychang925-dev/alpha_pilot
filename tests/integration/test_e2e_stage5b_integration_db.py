import os
import unittest


@unittest.skipUnless(os.environ.get("ALPHAPILOT_STAGE5B_PROBE") == "1",
                     "ALPHAPILOT_STAGE5B_PROBE=1 required")
class Stage5bIntegrationDbTest(unittest.TestCase):
    def test_real_temporary_probe(self):
        from runtime.e2e_stage5b_probe import run_probe
        self.assertTrue(run_probe()["ok"])


if __name__ == "__main__":
    unittest.main()
