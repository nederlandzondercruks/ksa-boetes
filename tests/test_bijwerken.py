"""Tests voor scripts/bijwerken.py en voor de samenhang van de gegevens in data/. De pagina's hieronder zijn zelf geschreven
voorbeelden met dezelfde opbouw als de KSA-pagina's; er staat geen KSA-tekst in."""
import csv
import importlib.util
import json
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("bijwerken", ROOT / "scripts" / "bijwerken.py")
bw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bw)

RIJEN = json.loads((ROOT / "data" / "sancties.json").read_text(encoding="utf-8"))

LIJST = """<html><body><main><article class="node node--news node--teaser node--news--teaser">
<h3 class="node--teaser__title"><a class="node--teaser__link" href="https://kansspelautoriteit.nl/voorbeeld-bv">Voorbeeld B.V.<svg></svg></a></h3>
<div class="node__publication-date"><time datetime="2026-03-02T12:00:00Z">2 maart 2026</time></div>
<p class="node--teaser__text">korte tekst</p></article></main></body></html>"""

BESLUIT = """<html><body><main><h1>Voorbeeld B.V.</h1><div>2 maart 2026</div>
<p>De toezichthouder legt Voorbeeld B.V. een boete op van &euro;1.250.000 omdat de zorgplicht onvoldoende is nageleefd. Voorbeeld biedt
aan onder merknaam Spelletje. Het gaat om een tweede bedrag van &euro; 5.000,-.</p>
<div>Boetebesluit Voorbeeld (1 maart 2026)</div><a href="/sites/default/files/2026-03/boete.pdf">boete.pdf</a>
<div>Status</div><p>Tegen dit besluit is bezwaar gemaakt.</p>
<div>Beslissing op bezwaar (1 juni 2026)</div><a href="/sites/default/files/2026-06/bob.pdf">bob.pdf</a>
<div>Status</div><p>In deze zaak is beroep ingesteld en de rechtbank heeft uitspraak gedaan op 5 oktober 2026
(<a href="https://uitspraken.rechtspraak.nl/details?id=ECLI:NL:RBDHA:2026:12345">ECLI:NL:RBDHA:2026:12345</a>). Het beroep is ongegrond verklaard.</p>
</main></body></html>"""


class Lezen(unittest.TestCase):
    def test_lijst(self):
        r = bw.lees_lijst(LIJST)
        self.assertEqual(r, [{"url": "https://kansspelautoriteit.nl/voorbeeld-bv", "partij": "Voorbeeld B.V.", "datum": "2026-03-02"}])

    def test_bedragen_gewone_en_rommelige(self):
        self.assertEqual(bw.bedragen("boete van €750.000 en € 25.000,- en €12"), [750000, 25000, 12])
        self.assertEqual(bw.bedragen("boete van € 86.528.45."), [])  # geen bedrag dat we met zekerheid kunnen lezen

    def test_besluit_volledig(self):
        rij = bw.maak_rij(bw.lees_lijst(LIJST)[0], BESLUIT, "2026-12-15")
        self.assertEqual(rij["soort"], "boete")
        self.assertEqual(rij["bedragen_eur"], [1250000, 5000])
        self.assertIsNone(rij["bedrag_eur"])  # twee bedragen: niet ondubbelzinnig
        self.assertEqual(rij["merk_of_site"], "Spelletje")
        self.assertEqual(rij["reden"][0], "zorgplicht")
        self.assertEqual((rij["stand"], rij["uitkomst"]), ("uitspraak_rechtbank", "ongegrond"))
        self.assertEqual(rij["uitspraken"], [{"ecli": "ECLI:NL:RBDHA:2026:12345", "url": bw.UITSPRAAK + "ECLI:NL:RBDHA:2026:12345"}])
        self.assertEqual(rij["uitspraak_datum"], "2026-10-05")
        self.assertEqual([d["soort"] for d in rij["documenten"]], ["boetebesluit", "beslissing op bezwaar"])
        self.assertEqual(rij["documenten"][0]["datum"], "2026-03-01")
        self.assertEqual(bw.valideer([rij]), [])

    def test_een_bedrag_telt_alleen_bij_een_boete(self):
        tekst = BESLUIT.replace("een tweede bedrag van &euro; 5.000,-", "geen ander bedrag")
        rij = bw.maak_rij(bw.lees_lijst(LIJST)[0], tekst, "2026-12-15")
        self.assertEqual(rij["bedrag_eur"], 1250000)

    def test_zonder_status_blijft_de_stand_leeg(self):
        tekst = "<main><h1>X</h1><p>De toezichthouder geeft een waarschuwing.</p></main>"
        rij = bw.maak_rij({"url": "https://kansspelautoriteit.nl/x", "partij": "X", "datum": "2026-01-01"}, tekst, "2026-12-15")
        self.assertEqual(rij["stand"], "")
        self.assertEqual(rij["soort"], "waarschuwing")
        self.assertEqual(rij["reden"], [])

    def test_script_in_de_pagina_telt_niet(self):
        tekst = "<main><h1>X</h1><script>var s='boete van €999'</script><p>Een tekst zonder bedrag.</p></main>"
        self.assertEqual(bw.lees_besluit(tekst, "https://kansspelautoriteit.nl/x")["bedragen_eur"], [])


class Gegevens(unittest.TestCase):
    def test_opbouw_in_orde(self):
        self.assertEqual(bw.valideer(RIJEN), [])

    def test_csv_hoort_bij_json(self):
        with open(ROOT / "data" / "sancties.csv", encoding="utf-8", newline="") as f:
            rijen = list(csv.DictReader(f))
        self.assertEqual([r["id"] for r in rijen], [r["id"] for r in RIJEN])
        self.assertEqual(list(rijen[0]), bw.VELDEN)

    def test_een_slechte_rij_wordt_geweigerd(self):
        slecht = dict(RIJEN[0], datum="15-12-2026", bron_url="https://example.org/x")
        fouten = bw.valideer([RIJEN[0], dict(RIJEN[0]), slecht])
        self.assertTrue(any("dubbel" in f for f in fouten))
        self.assertTrue(any("datum" in f for f in fouten))
        self.assertTrue(any("bron_url" in f for f in fouten))

    def test_elk_bedrag_is_een_van_de_gelezen_bedragen(self):
        for r in RIJEN:
            if r["bedrag_eur"] is not None:
                self.assertIn(r["bedrag_eur"], r["bedragen_eur"], r["id"])

    def test_nieuwste_eerst(self):
        datums = [r["datum"] for r in RIJEN]
        self.assertEqual(datums, sorted(datums, reverse=True))


class Bouwen(unittest.TestCase):
    def test_bouw_met_opgeslagen_pagina_s(self):
        paginas = {bw.LIJST + "?page=0": (200, LIJST), bw.LIJST + "?page=1": (200, "<main></main>"),
                   "https://kansspelautoriteit.nl/voorbeeld-bv": (200, BESLUIT)}
        rijen, fouten = bw.bouw([], lambda u: paginas.get(u, (404, "")), "2026-12-15")
        self.assertEqual((len(rijen), fouten), (1, []))

    def test_afgesloten_rij_wordt_niet_opnieuw_gelezen(self):
        oud = [dict(RIJEN[0], bron_url="https://kansspelautoriteit.nl/voorbeeld-bv", datum="2026-03-02", stand="onherroepelijk")]
        gelezen = []

        def lees(u):
            gelezen.append(u)
            return (200, LIJST) if u.endswith("page=0") else (200, "<main></main>")

        rijen, _ = bw.bouw(oud, lees, "2026-12-15")
        self.assertEqual(rijen, oud)
        self.assertNotIn("https://kansspelautoriteit.nl/voorbeeld-bv", gelezen)


if __name__ == "__main__":
    unittest.main()
