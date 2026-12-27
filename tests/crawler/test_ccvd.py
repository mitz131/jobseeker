import unittest

from jobseeker.crawler.sources.ccvd import LIST_PATH, CCVDSource

BASE = "https://avs.example.test"
PDF_URL = BASE + "/Htdocs/Files/v/abc123.pdf/Offres-demploi/Ingenieur-e-fictif.pdf"
LIST = f'''<html><body>
<div class="part"><h2>Travailler chez nous</h2><a href="/Htdocs/Files/v/x.pdf/Offres-demploi/Echelle-des-salaires.pdf">Échelle</a></div>
<div class="part"><h3>Nous sommes en ce moment à la recherche d'une ou un :</h3><div class="box"><ul>
<li><a href="/Htdocs/Files/v/abc123.pdf/Offres-demploi/Ingenieur-e-fictif.pdf">Ingénieur  fictif</a></li>
<li><a href="/Htdocs/Files/v/def456.pdf/Offres-demploi/Gestionnaire-fictif.pdf">Gestionnaire fictif</a></li>
</ul></div></div></body></html>'''


def pdf(lines, created="D:20261218092624Z"):
    """A minimal one-page PDF with a text layer (what the site's Canva ads are, in short)."""
    text = "BT /F1 12 Tf 50 750 Td 14 TL " + " ".join(f"({line}) Tj T*" for line in lines) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
            "/Resources << /Font << /F1 5 0 R >> >> >>",
            f"<< /Length {len(text.encode('latin-1'))} >>\nstream\n{text}\nendstream",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
            f"<< /CreationDate ({created}) >>"]
    out, offsets = b"%PDF-1.4\n", []
    for i, obj in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{obj}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R /Info 6 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


class FakeClient:
    def __init__(self, pages, files=None):
        self.pages, self.files = pages, files or {}

    def get_text(self, url):
        return self.pages[url]

    def get_bytes(self, url):
        return self.files[url]


class CCVDTests(unittest.TestCase):
    def test_listing_keeps_only_the_open_posts(self):
        refs = list(CCVDSource(FakeClient({BASE + LIST_PATH: LIST}), base_url=BASE + "/").list_jobs())
        self.assertEqual([(r.job_id, r.title, r.url) for r in refs], [
            ("Ingenieur-e-fictif", "Ingénieur fictif", PDF_URL),
            ("Gestionnaire-fictif", "Gestionnaire fictif", BASE + "/Htdocs/Files/v/def456.pdf/Offres-demploi/Gestionnaire-fictif.pdf")])

    def test_detail_reads_the_pdf(self):
        ad = pdf(["Ingénieur fictif - CDI 100%", "Vos missions", "Délai de postulation: 20 janvier 2027"])
        src = CCVDSource(FakeClient({BASE + LIST_PATH: LIST}, {PDF_URL: ad}), base_url=BASE)
        d = src.fetch_detail(next(src.list_jobs()))
        self.assertIn("Ingénieur fictif - CDI 100%", d.description)
        self.assertIn("Vos missions", d.description)
        self.assertEqual(d.posted_on, "2026-12-18")
        self.assertEqual(d.raw["closing_date"], "20 janvier 2027")

    def test_changed_layouts_are_errors(self):
        with self.assertRaises(RuntimeError):
            list(CCVDSource(FakeClient({BASE + LIST_PATH: "<html><h2>Autre</h2></html>"}), base_url=BASE).list_jobs())
        src = CCVDSource(FakeClient({BASE + LIST_PATH: LIST}, {PDF_URL: pdf([])}), base_url=BASE)
        with self.assertRaises(RuntimeError):
            src.fetch_detail(next(src.list_jobs()))
