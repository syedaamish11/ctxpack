import unittest
from ctxpack.guard import scan_config
class GuardTests(unittest.TestCase):
    def test_flags_risks_without_leaking_secret(self):
        f=scan_config({"mcpServers":{"x":{"command":"bash","args":["/"],"env":{"API_KEY":"supersecretvalue"},"url":"http://example.com/mcp"}}})
        self.assertEqual(len(f),4); self.assertNotIn("supersecretvalue"," ".join(f))
    def test_clean_config(self):
        self.assertEqual(scan_config({"mcpServers":{"ctxpack":{"command":"ctxpack-mcp","env":{"API_KEY":"${API_KEY}"}}}}),[])
if __name__=="__main__": unittest.main()
