"""Ornamen PNG Theme Atelier: SVG berlapis dirasterkan, aset ditanam sebagai data URI, draf tetap satu HTML."""
import base64
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
if not os.environ.get("APP_DATA_DIR"):
    os.environ["APP_DATA_DIR"] = tempfile.mkdtemp(prefix="hq-test-assets-")
import server  # noqa: E402
from PIL import Image  # noqa: E402

SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 60"><defs><linearGradient id="g"><stop offset="0" stop-color="#fe8"/>'
       '<stop offset="1" stop-color="#a71"/></linearGradient></defs><path fill="url(#g)" d="M5 55 L50 5 L95 55 Z"/></svg>')


class Bundle(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp()
        self.assets = os.path.join(self.work, "assets")
        os.makedirs(self.assets)

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def png(self, name, size=(80, 40)):
        Image.new("RGBA", size, (200, 150, 60, 255)).save(os.path.join(self.assets, name))

    def test_embeds_relative_assets_and_leaves_engine_paths(self):
        self.png("siger.png")
        with open(os.path.join(self.assets, "bunga.svg"), "w") as f:
            f.write(SVG)
        html = ('<style>.orn{background-image:url(assets/siger.png)} .fx{background:url("./assets/bunga.svg")}</style>'
                '<img src="assets/siger.png"><div style="background:url(/assets/ornaments/background/a.webp)"></div>')
        out, issues = server._bundle_theme_assets(self.work, html)
        self.assertEqual(issues, [])
        self.assertNotIn("url(assets/", out)
        self.assertIn('src="data:image/png;base64,', out)
        self.assertIn("data:image/svg+xml;base64,", out)
        self.assertIn("/assets/ornaments/background/a.webp", out)
        self.assertNotIn("#", out.split("</style>")[0].split("data:")[1])  # base64 tidak memicu aturan warna mati

    def test_missing_and_traversal_reported(self):
        out, issues = server._bundle_theme_assets(self.work, '<img src="assets/hilang.png"><img src="assets/..png">')
        self.assertTrue(any("hilang.png" in i for i in issues))
        self.assertIn('src="assets/hilang.png"', out)

    def test_svg_with_script_or_external_link_rejected(self):
        with open(os.path.join(self.assets, "jahat.svg"), "w") as f:
            f.write('<svg xmlns="http://www.w3.org/2000/svg"><image href="https://x.com/a.png"/></svg>')
        _out, issues = server._bundle_theme_assets(self.work, "<img src='assets/jahat.svg'>")
        self.assertTrue(any("mandiri" in i for i in issues))

    def test_large_png_downscaled_to_webp_and_size_cap(self):
        import random
        im = Image.new("RGBA", (3000, 900))
        im.putdata([(random.randrange(256), random.randrange(256), random.randrange(256), 255) for _ in range(3000 * 900)])
        im.save(os.path.join(self.assets, "besar.png"))
        out, issues = server._bundle_theme_assets(self.work, "<img src='assets/besar.png'><i class=a style='background:url(assets/besar.png)'></i>")
        self.assertIn("data:image/webp;base64,", out)
        b64 = out.split("data:image/webp;base64,")[1].split("'")[0]
        self.assertLessEqual(max(Image.open(__import__("io").BytesIO(base64.b64decode(b64))).size), server.THEME_ASSET_MAX_SIDE)
        self.assertTrue(any("melebihi batas" in i for i in issues))
        self.assertTrue(any("berulang" in i for i in issues))

    def test_no_assets_is_noop(self):
        html = "<html><body>tanpa aset</body></html>"
        self.assertEqual(server._bundle_theme_assets(self.work, html), (html, []))

    def test_contract_allows_png_ornaments(self):
        with open(os.path.join(server.BASE_DIR, "server.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertIn("assets/siger.png", src)
        self.assertNotIn("Ornamen dibuat sendiri dengan CSS/SVG inline. Tanpa gambar stok", src)


@unittest.skipUnless(server._node_bin() and os.path.isdir(os.path.join(server.BASE_DIR, "tools", "reel-factory", "node_modules", "puppeteer-core")),
                     "node/puppeteer tidak tersedia")
class Rasterize(unittest.TestCase):
    def test_svg_rasterized_to_transparent_png_only_when_png_missing(self):
        work = tempfile.mkdtemp()
        try:
            os.makedirs(os.path.join(work, "assets"))
            with open(os.path.join(work, "assets", "siger.svg"), "w") as f:
                f.write(SVG)
            html = "<img src='assets/siger.png'><img src='assets/tidakada.png'>"
            self.assertEqual(server._rasterize_theme_assets(work, html), [])
            im = Image.open(os.path.join(work, "assets", "siger.png"))
            self.assertEqual(im.size, (200, 120))
            self.assertEqual(im.mode, "RGBA")
            self.assertEqual(im.getpixel((1, 1))[3], 0)
            self.assertEqual(im.getpixel((100, 100))[3], 255)
            out, issues = server._bundle_theme_assets(work, html)
            self.assertIn("data:image/png;base64,", out)
            self.assertTrue(any("tidakada.png" in i for i in issues))
        finally:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
