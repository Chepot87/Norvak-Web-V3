"""Positive and negative regression tests for the offline QA checker."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from norvak_qa import audit


class Checks(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = {"site_host": "chepot87.github.io", "site_prefix": "/Demo/",
                       "forbidden_links": ["https://chepot87.github.io/Norvak-Links/"]}
        self.write("index.html", "<h1 id='top'>OK</h1>")
        self.write("img/a.png", "fixture")
        self.write("style.css", "body { color: red; }")

    def write(self, name, content):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")

    def result(self, js=False):
        return audit(self.root, self.config, check_js=js)

    def rejects(self, text):
        self.assertTrue(any(text in e for e in self.result()["errors"]), self.result())

    def test_valid(self):
        self.write("index.html", "<h1 id='top'>OK</h1><a href='#top'>Top</a><img src='img/a.png'>")
        self.assertEqual(self.result()["errors"], [])

    def test_query_and_project_absolute(self):
        self.write("index.html", "<a href='/Demo/index.html?x=1#top'>Top</a><h1 id='top'>OK</h1>")
        self.assertEqual(self.result()["errors"], [])

    def test_external_not_fetched(self):
        self.write("index.html", "<a href='https://example.invalid/no'>External</a>")
        r = self.result()
        self.assertEqual(r["errors"], [])
        self.assertEqual(r["external_unchecked"], 1)

    def test_latest_links_allowed(self):
        self.write("index.html", "<a href='https://chepot87.github.io/Norvak-Links-V2/'>Links</a>")
        self.assertEqual(self.result()["errors"], [])

    def test_link_missing(self):
        self.write("index.html", "<a href='missing.html'>Broken</a>")
        self.rejects("missing resource")

    def test_image_missing(self):
        self.write("index.html", "<img src='missing.png'>")
        self.rejects("missing resource")

    def test_anchor_missing(self):
        self.write("index.html", "<a href='#missing'>Broken</a>")
        self.rejects("missing anchor")

    def test_duplicate_id(self):
        self.write("index.html", "<h1 id='x'>A</h1><p id='x'>B</p>")
        self.rejects("duplicate id")

    def test_css_url_missing(self):
        self.write("style.css", "body { background: url('missing.png'); }")
        self.rejects("missing resource")

    def test_css_import_missing(self):
        self.write("style.css", '@import "missing.css";')
        self.rejects("missing resource")

    def test_css_import_valid(self):
        self.write("style.css", '@import "extra.css";')
        self.write("extra.css", "body { color: blue; }")
        self.assertEqual(self.result()["errors"], [])

    def test_metadata_missing(self):
        self.write("index.html", "<meta property='og:image' content='missing.png'>")
        self.rejects("missing resource")

    def test_twitter_image_valid(self):
        self.write("index.html", "<meta name='twitter:image' content='img/a.png'>")
        self.assertEqual(self.result()["errors"], [])

    def test_srcset_missing(self):
        self.write("index.html", "<img srcset='img/a.png 1x, img/missing.png 2x'>")
        self.rejects("missing resource")

    def test_srcset_data_url(self):
        self.write("index.html", "<img srcset='data:image/png;base64,AAAA 1x, img/a.png 2x'>")
        self.assertEqual(self.result()["errors"], [])

    def test_no_html(self):
        (self.root / "index.html").unlink()
        self.rejects("No HTML pages")

    def test_required_page(self):
        self.config["required_pages"] = ["about.html"]
        self.rejects("Missing required page")

    def test_old_links(self):
        self.write("index.html", "<a href='https://chepot87.github.io/Norvak-Links/index.html'>Old</a>")
        self.rejects("deprecated Norvak link")

    def test_brand_valid(self):
        self.config["branding"] = {"index.html": {"footer": [["Simple.", "Simple."]]}}
        self.write("index.html", "<footer><span data-en='Simple.' data-es='Simple.'>Simple.</span></footer>")
        self.assertEqual(self.result()["errors"], [])

    def test_brand_with_other_footer_copy(self):
        self.config["branding"] = {"index.html": {"footer": [["Simple.", "Simple."]]}}
        self.write("index.html", "<footer><span data-en='Simple.' data-es='Simple.'>Simple.</span>"
                   "<span data-en='Florida' data-es='Florida'>Florida</span></footer>")
        self.assertEqual(self.result()["errors"], [])

    def test_brand_missing(self):
        self.config["branding"] = {"index.html": {"footer": [["Effective.", "Eficaz."]]}}
        self.write("index.html", "<footer>Other copy</footer>")
        self.rejects("incorrect bilingual slogan")

    def test_brand_wrong_translation(self):
        self.config["branding"] = {"index.html": {"footer": [["Effective.", "Eficaz."]]}}
        self.write("index.html", "<footer><span data-en='Effective.' data-es='Wrong.'>Effective.</span></footer>")
        self.rejects("incorrect bilingual slogan")

    def test_brand_wrong_fallback(self):
        self.config["branding"] = {"index.html": {"footer": [["Effective.", "Eficaz."]]}}
        self.write("index.html", "<footer><span data-en='Effective.' data-es='Eficaz.'>Wrong.</span></footer>")
        self.rejects("incorrect bilingual slogan")

    def test_inline_css(self):
        self.write("index.html", "<div style='background:url(missing.png)'></div>")
        self.rejects("missing resource")

    def test_wrong_project_root(self):
        self.write("index.html", "<img src='/missing.png'>")
        self.rejects("root-relative URL outside project")

    def test_js_multiple_files(self):
        self.write("app.js", "const n = 1;")
        self.write("nested/app.mjs", "export const n = 1;")
        self.write("nested/app.cjs", "const = ;")
        r = self.result(js=True)
        self.assertEqual(r["javascript_files"], 3)
        self.assertTrue(any("nested/app.cjs: JavaScript syntax error" in e for e in r["errors"]))

    def test_template_root(self):
        self.config["template_roots"] = {"templates/header.html": "."}
        self.write("templates/header.html", "<a href='index.html'>Home</a><img src='img/a.png'>")
        self.assertEqual(self.result()["errors"], [])

    def test_template_root_still_detects_missing_resource(self):
        self.config["template_roots"] = {"templates/header.html": "."}
        self.write("templates/header.html", "<img src='img/absent.png'>")
        self.rejects("missing resource")

    def test_unconfigured_template_keeps_normal_resolution(self):
        self.write("templates/header.html", "<img src='img/a.png'>")
        self.rejects("missing resource")

    def test_dynamic_route(self):
        self.config["dynamic_routes"] = {"index.html": ["day", "week"]}
        self.write("index.html", "<a href='#day'>Day</a>")
        self.assertEqual(self.result()["errors"], [])

    def test_dynamic_route_typo(self):
        self.config["dynamic_routes"] = {"index.html": ["day"]}
        self.write("index.html", "<a href='#dya'>Day</a>")
        self.rejects("missing anchor")

    def test_dynamic_route_only_on_declared_page(self):
        self.config["dynamic_routes"] = {"index.html": ["day"]}
        self.write("about.html", "<a href='#day'>Day</a>")
        self.rejects("missing anchor")

    def seo_fixture(self):
        url = "https://chepot87.github.io/Demo/"
        image = url + "img/a.png"
        self.config["seo"] = {"canonical_pages": {"index.html": url},
                              "social_image": image}
        self.write("index.html", f"<link rel='canonical' href='{url}'>"
                   f"<meta property='og:url' content='{url}'>"
                   f"<meta property='og:image' content='{image}'>"
                   f"<meta name='twitter:image' content='{image}'>"
                   "<meta name='twitter:card' content='summary_large_image'>")
        self.write("sitemap.xml", "<urlset xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'>"
                   f"<url><loc>{url}</loc></url></urlset>")
        self.write("robots.txt", f"Sitemap: {url}sitemap.xml")

    def test_seo_valid(self):
        self.seo_fixture()
        self.assertEqual(self.result()["errors"], [])

    def test_seo_wrong_canonical(self):
        self.seo_fixture()
        self.write("index.html", "<link rel='canonical' href='https://example.com/'>")
        self.rejects("incorrect canonical URL")

    def test_seo_wrong_sitemap(self):
        self.seo_fixture()
        self.write("sitemap.xml", "<urlset xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'/>")
        self.rejects("incorrect canonical page URLs")

    def test_seo_wrong_robots(self):
        self.seo_fixture()
        self.write("robots.txt", "Sitemap: https://example.com/sitemap.xml")
        self.rejects("incorrect sitemap URL")

    def test_seo_wrong_social_image(self):
        self.seo_fixture()
        page = self.root / "index.html"
        page.write_text(page.read_text().replace("og:image", "og:image:old"))
        self.rejects("incorrect og:image")

    def test_js_valid(self):
        self.write("app.js", "const n = 1;")
        self.assertEqual(self.result(js=True)["errors"], [])


if __name__ == "__main__":
    unittest.main()
