import unittest
from pathlib import Path

ROOT=Path(__file__).parents[1]

class LabSecurityStatic(unittest.TestCase):
    def test_lab_disables_updates_and_rejects_non_local_hosts(self):
        source=(ROOT/'app'/'v7_lab.py').read_text()
        self.assertIn('os.environ["FLOW_UPDATE_ENABLED"] = "0"',source)
        self.assertIn('Laboratoire local uniquement',source)
        self.assertIn('request.url.path.startswith("/api/update")',source)

    def test_service_worker_never_caches_api(self):
        source=(ROOT/'app'/'static'/'v7-lab-sw.js').read_text()
        self.assertIn('Only the V7 lab shell',source)
        self.assertIn('cache.addAll(SHELL)',source)
        self.assertNotIn('/api/',source)

    def test_lab_database_is_private(self):
        source=(ROOT/'app'/'v7_lab.py').read_text()
        self.assertIn('dest.chmod(0o600)',source)
        self.assertIn('st_nlink != 1',source)

if __name__=='__main__': unittest.main()
