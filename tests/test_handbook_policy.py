from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from docs.handbook_policy import Page, protect, RELEASE


class HandbookPolicy(TestCase):
    def test_forbidden_markup(self):
        for fragment in (
            '<script src="https://example.org/lib.js"></script>', '<script>alert(1)</script>',
            '<iframe src="//example.org"></iframe>', '<form action="//example.org" method="get">',
            '<meta http-equiv="Refresh" content="0">', '<img src="x" onerror="alert(1)">',
            '<input type="password">', '<a href="javascript:alert(1)">',
            '<a href="/a%2EEXE?x=1">', '<a href="/releases/download/v1/file">',
            '<a href="' + RELEASE + 'v1">', '<a href="a" download="setup.msi">',
        ):
            with self.subTest(fragment=fragment), self.assertRaises(ValueError):
                Page("index.html").feed(fragment)

    def test_scoped_release_and_csp(self):
        with TemporaryDirectory() as folder:
            p = Path(folder) / "start.html"
            p.write_text('<head></head>')
            with self.assertRaises(ValueError):
                protect(p)
            p.write_text('<head><script>DOCUMENTATION_OPTIONS.pagename = \'start\';</script></head>'
                         '<form method="get" action="search.html"><input type="search"></form>'
                         f'<a href="{RELEASE}v0.1.0-alpha.3">Release</a>')
            protect(p)
            protect(p)
            self.assertEqual(p.read_text().count("Content-Security-Policy"), 1)
            self.assertIn("script-src 'self' 'sha256-", p.read_text())
            self.assertNotIn("unsafe-eval", p.read_text())
