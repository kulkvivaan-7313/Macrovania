import unittest
import xml.etree.ElementTree as ET

import app as flask_app


class SitemapTests(unittest.TestCase):
    def test_sitemap_contains_only_the_public_production_homepage(self):
        response = flask_app.app.test_client().get("/sitemap.xml")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/xml")

        sitemap = ET.fromstring(response.get_data())
        namespace = "http://www.sitemaps.org/schemas/sitemap/0.9"
        self.assertEqual(sitemap.tag, f"{{{namespace}}}urlset")
        urls = [
            element.text
            for element in sitemap.findall(f"{{{namespace}}}url/{{{namespace}}}loc")
        ]
        self.assertEqual(urls, ["https://macrovania.onrender.com/"])
        response.close()
