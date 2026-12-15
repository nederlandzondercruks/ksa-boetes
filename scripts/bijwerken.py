"""Houdt een overzicht bij van de sanctiebesluiten die de Kansspelautoriteit (KSA) op haar eigen pagina publiceert.

Per besluit leest het programma de lijstpagina en de pagina van het besluit, en schrijft daar een eigen rij van: datum, partij,
soort sanctie, bedrag (alleen als het ondubbelzinnig in de tekst staat), de reden in onze eigen bewoordingen, de gepubliceerde
documenten, en de stand van bezwaar en beroep. Tekst van de KSA wordt niet bewaard: de uitleg komt uit vaste labels in dit
bestand, en elke rij verwijst naar de bronpagina.

Gebruik:
  python -I scripts/bijwerken.py --dry-run          toon wat er verandert, schrijf niets
  python -I scripts/bijwerken.py --schrijf          lees nieuwe en nog niet afgesloten besluiten, schrijf de bestanden
  python -I scripts/bijwerken.py --schrijf --alles  lees alle besluiten opnieuw
  python -I scripts/bijwerken.py --map <map>        lees opgeslagen pagina's (map met _log.tsv) in plaats van het web
  python -I scripts/bijwerken.py --csv              maak de CSV opnieuw uit de JSON
  python -I scripts/bijwerken.py --valideer         controleer de opbouw van data/sancties.json, zonder netwerk

Alleen de standaardbibliotheek. Hoogstens 1 verzoek per seconde, een User-Agent die dit project noemt, robots.txt gevolgd.
Noemt de robots.txt van een site een AI-agent bij naam met een Disallow, dan lezen we die site niet.
"""
import argparse
import csv
import datetime as dt
import html
import json
import pathlib
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
HOST = "https://kansspelautoriteit.nl"
LIJST = HOST + "/sanctiebesluiten"
USER_AGENT = "ocz-ksa-boetes/1.0 (open data on published KSA sanction decisions; https://onlinecasinozondercruks.io/boetes-kansspelautoriteit/)"
MIN_INTERVAL = 1.05
MAX_PAGINAS = 40
AI_AGENTEN = re.compile(r"claude|anthropic|gpt|ccbot|perplexity|google-extended|bytespider|amazonbot|cohere|meta-external|ai2bot|omgili|diffbot", re.I)
UITSPRAAK = "https://uitspraken.rechtspraak.nl/details?id="

VELDEN = ["id", "datum", "partij", "soort", "soorten", "bedrag_eur", "bedragen_eur", "verlaagd", "merk_of_site", "reden", "reden_nl",
          "stand", "stand_nl", "uitkomst", "uitkomst_nl", "uitspraken", "documenten", "bron_url", "gelezen_op"]

# soort -> (patroon, label). De volgorde is de voorkeursvolgorde voor de hoofdsoort.
SOORTEN = [
    ("boete", r"\bboete", "boete"),
    ("bindende_aanwijzing", r"bindende aanwijzing|bindende aanwijziging", "bindende aanwijzing"),
    ("aanwijzing", r"\baanwijzing", "aanwijzing"),
    ("invordering", r"invordering|invorderingsbesluit|dwangsommen? (?:zijn )?verbeurd|verbeurde dwangsom", "invordering van verbeurde dwangsommen"),
    ("last_onder_dwangsom", r"last onder dwangsom|lastgeving|\blod\b", "last onder dwangsom"),
    ("bestuursdwang", r"bestuursdwang", "last onder bestuursdwang"),
    ("waarschuwing", r"waarschuwing|waarschuwt", "waarschuwing"),
]

# reden -> (patroon, korte zin van ons). De eerste treffer is de hoofdreden; alle treffers komen in `reden`.
REDENEN = [
    ("cruks", r"cruks", "speler toegelaten zonder Cruks-controle, of Cruks niet goed gebruikt"),
    ("zorgplicht", r"zorgplicht|probleemspel|onmatig|financi\w+ gevolgen|speelgedrag", "te weinig bescherming van spelers (zorgplicht)"),
    ("wwft", r"wwft|witwassen", "overtreding van de regels tegen witwassen (Wwft)"),
    ("reclame_jongvolwassenen", r"jongvolwassen|18 tot 24|18-24", "reclame of werving gericht op jongvolwassenen"),
    ("reclame", r"reclame|werving|influencer|rolmodel", "overtreding van de regels voor reclame en werving"),
    ("bevorderen_illegaal_aanbod", r"bevorder|voorkomen dat", "aanbod zonder vergunning in de hand gewerkt"),
    ("speelautomaten", r"speelautomat|behendigheidsautomat|gokzuil|speelhal|merktekens", "automaten of weddenschapsapparatuur zonder geldige vergunning of toelating"),
    ("aanbod_zonder_vergunning", r"zonder (?:de )?(?:daarvoor )?(?:benodigde |geldige )?vergunning|geen (?:geldige )?vergunning|onvergund|illegal|niet beschikt over een vergunning", "kansspelen aangeboden zonder vergunning"),
    ("buiten_vergunning", r"loterijvergunning niet|niet (?:is )?toegestaan|niet in overeenstemming met het toegelaten", "aanbod buiten wat de vergunning of toelating toestaat"),
    ("controledatabank", r"controledatabank|\bcdb\b", "controledatabank voldeed niet aan de eisen"),
    ("uitbetaling", r"uitbetal", "problemen met uitbetaling aan spelers"),
    ("dwangsom_verbeurd", r"dwangsommen? (?:is |zijn )?verbeurd|niet is betaald|verzuimd de opgelegde dwangsom", "opgelegde last niet nageleefd, dwangsommen verbeurd"),
]

# Stand van bezwaar en beroep: (sleutel, patroon, korte zin van ons). Er wordt gekeken naar de Status-zinnen van de
# besluiten zelf (niet van de openbaarmaking); de eerste treffer is de verst gevorderde stand.
STANDEN = [
    ("onherroepelijk", r"onherroepelijk|definitief", "onherroepelijk"),
    ("ingetrokken", r"(?:last|besluit|aanwijzing)[^.]*ingetrokken", "sanctie ingetrokken"),
    ("uitspraak_hoger_beroep", r"raad van state heeft (?:in hoger beroep )?uitspraak|afdeling bestuursrechtspraak[^.]*uitspraak|college van beroep[^.]*uitspraak", "uitspraak in hoger beroep"),
    ("hoger_beroep_lopend", r"hoger beroep (?:is |heeft |werd )?[^.]*ingesteld", "hoger beroep loopt"),
    ("uitspraak_rechtbank", r"rechtbank (?:heeft )?[^.]*(?:uitspraak|afgewezen|ongegrond|niet-ontvankelijk)|uitspraak van de rechtbank", "uitspraak van de rechtbank"),
    ("beroep_lopend", r"beroep (?:is )?(?:inmiddels |rechtstreeks |\(rechtstreeks\) )?ingesteld|rechtstreeks beroep", "beroep bij de rechtbank loopt"),
    ("beroep_open", r"beroep kan worden ingesteld|kan beroep worden ingesteld", "beroep nog mogelijk"),
    ("bezwaar_lopend", r"bezwaar (?:is )?(?:gemaakt|ingediend)", "bezwaar loopt"),
    ("bezwaar_open", r"kan bezwaar worden|bezwaar kan", "bezwaar nog mogelijk"),
]
AFGESLOTEN = {"onherroepelijk", "ingetrokken", "uitspraak_hoger_beroep"}

# Wat de rechter (volgens de Status-zin) oordeelde: (sleutel, patroon, korte zin van ons). De eerste treffer wint.
UITKOMSTEN = [
    ("niet_ontvankelijk", r"niet-ontvankelijk", "beroep niet ontvankelijk"),
    ("gegrond_boete_blijft", r"gegrond verklaard[^.]*(?:blijft|in stand)|gegrond is[^.]*blijft", "beroep gegrond, boete blijft in stand"),
    ("gegrond_deels", r"gegrond verklaard (?:vanwege|voor wat)", "beroep deels gegrond"),
    ("ongegrond", r"ongegrond verklaard|afgewezen|ongegrond", "beroep ongegrond"),
    ("gegrond", r"gegrond verklaard", "beroep gegrond"),
]

DOCSOORTEN = [
    (r"openbaarmaking", "openbaarmakingsbesluit"),
    (r"beslissing op bezwaar|\bbob\b", "beslissing op bezwaar"),
    (r"bac", "advies bezwaarschriftencommissie"),
    (r"invordering", "invorderingsbesluit"),
    (r"boete", "boetebesluit"),
    (r"bindende aanwijzing|bindende aanwijziging", "bindende aanwijzing"),
    (r"aanwijzing", "aanwijzing"),
    (r"last onder dwangsom|lastgeving|\blod\b|sanctiebesluit", "besluit tot sanctie"),
    (r"wijziging", "wijzigingsbesluit"),
]


# ---------- lezen van pagina's (zonder netwerk, getest) ----------

def schoon(raw):
    raw = re.sub(r"(?is)<(script|style|svg|noscript)\b.*?</\1>", " ", raw)
    return raw


def tekstregels(raw):
    """Zichtbare tekst van <main> als regels; een link wordt [[url]] vooraan de regel."""
    m = re.search(r"(?is)<main\b.*?</main>", raw)
    s = schoon(m.group(0) if m else raw)
    s = re.sub(r"(?i)</(p|li|h\d|div|tr|section|a|dd|dt)>", "\n", s)
    s = re.sub(r'(?is)<a\b[^>]*href="([^"]+)"[^>]*>', lambda x: "[[" + html.unescape(x.group(1)) + "]] ", s)
    s = re.sub(r"(?s)<[^>]+>", "", s)
    return [" ".join(l.split()) for l in html.unescape(s).splitlines() if l.strip()]


def lees_lijst(raw):
    """Geeft per besluit op de lijstpagina: url, partij (titel) en datum."""
    uit = []
    for a in re.findall(r'(?s)<article class="node node--news node--teaser.*?</article>', raw):
        link = re.search(r'href="([^"]+)"', a)
        titel = re.search(r'node--teaser__link"[^>]*>(.*?)</a>', a, re.S)
        dag = re.search(r'datetime="(\d{4}-\d\d-\d\d)', a)
        if not (link and titel and dag):
            continue
        uit.append({"url": html.unescape(link.group(1)), "partij": " ".join(html.unescape(re.sub(r"<[^>]+>", "", titel.group(1))).split()),
                    "datum": dag.group(1)})
    return uit


def bedragen(tekst):
    """Alle eurobedragen in de tekst als hele euro's, in volgorde, zonder dubbelen."""
    uit = []
    for m in re.finditer(r"€\s?([\d.]*\d)(?:,(\d{2}|-))?", tekst):
        if not re.fullmatch(r"\d{1,3}(?:\.\d{3})+|\d+", m.group(1)):
            continue  # een rommelig bedrag zoals 86.528.45 lezen we niet
        n = int(m.group(1).replace(".", ""))
        if n not in uit:
            uit.append(n)
    return uit


def hoofdsoort(intro):
    """Hoofdsoort uit de inleiding; alleen wat daar staat telt."""
    for sleutel, patroon, _ in SOORTEN:
        if re.search(patroon, intro, re.I):
            return sleutel
    return ""


def alle_soorten(tekst):
    return [s for s, p, _ in SOORTEN if re.search(p, tekst, re.I)]


def redenen(intro):
    return [s for s, p, _ in REDENEN if re.search(p, intro, re.I)]


def merk_of_site(intro):
    """Merknaam of website zoals de inleiding die noemt; leeg als er niets staat."""
    m = re.search(r"merknaa?m(?:en)?\s+(.{2,40}?)(?=[.,;]\s|\.$|\s+(?:kansspel|aan|in Nederland|en\s)|$)", intro)
    if m:
        return m.group(1).strip(" .,")
    m = re.search(r"onder de naam\s+([A-Z0-9][\w.\-]*)", intro)
    if m:
        return m.group(1).strip(" .,")
    m = re.search(r"website[s]?\s+(?:“|\"|‘)?([a-z0-9][a-z0-9\-]*\.[a-z]{2,}(?:\.[a-z]{2,})?)", intro)
    if m:
        return m.group(1)
    return ""


def doc_soort(titel):
    for p, s in DOCSOORTEN:
        if re.search(p, titel, re.I):
            return s
    return "ander document"


MAANDEN = {"januari": 1, "februari": 2, "maart": 3, "april": 4, "mei": 5, "juni": 6, "juli": 7, "augustus": 8, "september": 9,
           "oktober": 10, "november": 11, "december": 12}


def nl_datum(tekst):
    """Eerste datum als '4 augustus 2026' in de tekst, als jjjj-mm-dd; leeg als er geen is."""
    m = re.search(r"\b(\d{1,2})\s+(" + "|".join(MAANDEN) + r")\s+(\d{4})\b", tekst, re.I)
    return "%s-%02d-%02d" % (m.group(3), MAANDEN[m.group(2).lower()], int(m.group(1))) if m else ""


def lees_besluit(raw, url):
    """Leest een besluitpagina. Geeft de velden die uit de pagina komen (zonder id, datum en partij)."""
    regels = tekstregels(raw)
    # regels: titel, datum, inleiding, dan per document: titel, [[link]], bestandsnaam, (PDF, -, grootte), eventueel Status + zin
    eind = next((i for i, l in enumerate(regels) if l.startswith("[[#start]]")), len(regels))
    regels = regels[:eind]
    links = [i for i, l in enumerate(regels) if l.startswith("[[") and re.match(r"\[\[[^\]]*(?:/sites/default/files/|\.pdf)", l, re.I)]
    begin = 2 if len(regels) > 1 and nl_datum(regels[1]) else 1
    intro = re.sub(r"\[\[[^\]]*\]\]\s*", "", " ".join(regels[begin:(links[0] - 1) if links else len(regels)]))
    docs, stand_regels = [], []
    for k, j in enumerate(links):
        volgende = links[k + 1] - 1 if k + 1 < len(links) else len(regels)
        titel = regels[j - 1]
        doc = {"titel": titel, "soort": doc_soort(titel), "datum": nl_datum(titel), "url": urllib.parse.urljoin(HOST + "/", re.match(r"\[\[([^\]]+)\]\]", regels[j]).group(1))}
        docs.append(doc)
        for m in range(j, volgende):
            if regels[m] == "Status":
                zin = re.sub(r"\[\[[^\]]*\]\]\s*", "", " ".join(regels[m + 1:volgende]))
                stand_regels.append((doc, " ".join(zin.split())))
                break
    eclis = []
    hoofd = re.search(r"(?is)<main\b.*?</main>", raw)
    for m in re.finditer(r"ECLI:NL:[A-Z]+:\d{4}:\d+", hoofd.group(0) if hoofd else raw):
        if m.group(0) not in eclis:
            eclis.append(m.group(0))
    zinnen = " ".join(z for _, z in stand_regels)
    return {
        "intro": intro,
        "intro_soort": hoofdsoort(intro),
        "soorten": alle_soorten(intro + " " + " ".join(d["soort"] for d in docs)),
        "bedragen_eur": bedragen(intro),
        "merk_of_site": merk_of_site(intro),
        "redenen": redenen(intro),
        "stand": stand_van(stand_regels),
        "uitkomst": uitkomst_van(stand_regels),
        "uitspraken": eclis,
        "uitspraak_datum": nl_datum(zinnen) if re.search(r"uitspraak", zinnen, re.I) else "",
        "documenten": [{"soort": d["soort"], "datum": d["datum"], "url": d["url"]} for d in docs],
        "bron_url": url,
    }


def stand_tekst(stand_regels):
    """De Status-zinnen van de besluiten zelf, zonder die van de openbaarmaking; zijn er geen, dan alle zinnen."""
    eigen = [z for d, z in stand_regels if not re.match(r"(?:besluit (?:tot )?)?openbaarmaking|bac[- ]advies|advies bac", d["titel"], re.I)]
    return " ".join(eigen or [z for _, z in stand_regels])


def stand_van(stand_regels, eclis=None):
    """De verst gevorderde stand volgens de Status-zinnen. Geen Status-zin: geen stand (leeg)."""
    t = stand_tekst(stand_regels)
    for sleutel, p, _ in STANDEN:
        if re.search(p, t, re.I):
            return sleutel
    return ""


def uitkomst_van(stand_regels):
    t = stand_tekst(stand_regels)
    for sleutel, p, _ in UITKOMSTEN:
        if re.search(p, t, re.I):
            return sleutel
    return ""


def stand_zin(sleutel):
    return next((z for s, _, z in STANDEN if s == sleutel), "")


def uitkomst_zin(sleutel):
    return next((z for s, _, z in UITKOMSTEN if s == sleutel), "")


def reden_zin(sleutel):
    return next((z for s, _, z in REDENEN if s == sleutel), "")


def soort_label(sleutel):
    return next((z for s, _, z in SOORTEN if s == sleutel), "")


def id_van(url):
    return url.rstrip("/").rsplit("/", 1)[-1]


def maak_rij(lijst_item, pagina, vandaag):
    """Eén rij uit een lijstitem en de gelezen besluitpagina (of None als de pagina niet gelezen kon worden)."""
    if pagina is None:
        return None
    b = lees_besluit(pagina, lijst_item["url"])
    soort = b["intro_soort"] or (b["soorten"][0] if b["soorten"] else "")
    bd = b["bedragen_eur"]
    rij = {
        "id": id_van(lijst_item["url"]),
        "datum": lijst_item["datum"],
        "partij": lijst_item["partij"],
        "soort": soort,
        "soorten": b["soorten"],
        "bedrag_eur": bd[0] if len(bd) == 1 and soort in ("boete", "invordering") else None,
        "bedragen_eur": bd,
        "verlaagd": bool(re.search(r"verlaagd", b["intro"], re.I)),
        "merk_of_site": b["merk_of_site"],
        "reden": b["redenen"],
        "reden_nl": reden_zin(b["redenen"][0]) if b["redenen"] else "",
        "stand": b["stand"],
        "stand_nl": stand_zin(b["stand"]),
        "uitkomst": b["uitkomst"],
        "uitkomst_nl": uitkomst_zin(b["uitkomst"]),
        "uitspraken": [{"ecli": e, "url": UITSPRAAK + e} for e in b["uitspraken"]],
        "documenten": b["documenten"],
        "bron_url": lijst_item["url"],
        "gelezen_op": vandaag,
    }
    if b["uitspraak_datum"]:
        rij["uitspraak_datum"] = b["uitspraak_datum"]
    return rij


# ---------- gegevens ----------

def lees_json(pad, standaard):
    p = pathlib.Path(pad)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else standaard


def schrijf_json(pad, waarde):
    pathlib.Path(pad).write_text(json.dumps(waarde, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def csv_waarde(r, v):
    x = r.get(v, "")
    if v in ("soorten", "reden", "bedragen_eur"):
        return ";".join(str(i) for i in x)
    if v == "uitspraken":
        return ";".join(u["ecli"] for u in x)
    if v == "documenten":
        return ";".join(d["url"] for d in x)
    return "" if x is None else x


def schrijf_csv(rijen, pad):
    with open(pad, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n", quoting=csv.QUOTE_ALL)
        w.writerow(VELDEN)
        for r in rijen:
            w.writerow([csv_waarde(r, v) for v in VELDEN])


def valideer(rijen):
    fouten, gezien = [], set()
    for r in rijen:
        w = r.get("id", "?")
        for v in VELDEN:
            if v not in r:
                fouten.append("%s: veld %s ontbreekt" % (w, v))
        if w in gezien:
            fouten.append("%s: dubbel id" % w)
        gezien.add(w)
        if not re.fullmatch(r"\d{4}-\d\d-\d\d", r.get("datum", "")):
            fouten.append("%s: datum geen jjjj-mm-dd" % w)
        if not str(r.get("bron_url", "")).startswith(HOST + "/"):
            fouten.append("%s: bron_url niet op de KSA-site" % w)
        for d in r.get("documenten", []):
            if not d["url"].startswith(HOST + "/"):
                fouten.append("%s: document niet op de KSA-site" % w)
        if r.get("bedrag_eur") is not None and r["bedrag_eur"] not in r.get("bedragen_eur", []):
            fouten.append("%s: bedrag_eur staat niet in bedragen_eur" % w)
    return fouten


def verschil(oud, nieuw):
    o, n = {r["id"]: r for r in oud}, {r["id"]: r for r in nieuw}
    veranderd = sorted(i for i in n if i in o and (o[i]["stand"], o[i]["bedrag_eur"], len(o[i]["documenten"])) != (n[i]["stand"], n[i]["bedrag_eur"], len(n[i]["documenten"])))
    return {"erbij": sorted(i for i in n if i not in o), "weg": sorted(i for i in o if i not in n), "veranderd": veranderd}


def bouw(oud, lees, vandaag, alles=False, max_paginas=MAX_PAGINAS):
    """oud: de bestaande rijen. lees(url) -> (status, tekst). Geeft (rijen, fouten)."""
    items, fouten = [], []
    for p in range(max_paginas):
        status, tekst = lees("%s?page=%d" % (LIJST, p))
        if status != 200:
            if not (p > 0 and status in (0, 404)):
                fouten.append("lijstpagina %d: %s" % (p, status))
            break
        pagina_items = lees_lijst(tekst)
        if not pagina_items:
            break
        items += [i for i in pagina_items if i["url"] not in {x["url"] for x in items}]
    bekend = {r["bron_url"]: r for r in oud}
    rijen = []
    for it in items:
        oude = bekend.get(it["url"])
        if oude and not alles and oude.get("stand") in AFGESLOTEN and oude.get("datum") == it["datum"]:
            rijen.append(oude)
            continue
        status, tekst = lees(it["url"])
        if status != 200:
            fouten.append("%s: %s" % (it["url"], status))
            if oude:
                rijen.append(oude)
            continue
        rijen.append(maak_rij(it, tekst, vandaag))
    rijen.sort(key=lambda r: (r["datum"], r["id"]), reverse=True)
    return rijen, fouten


# ---------- netwerk ----------

class Lezer:
    """Haalt pagina's op: 1 verzoek per seconde, robots.txt gevolgd, desnoods via curl en een socks-proxy."""

    def __init__(self, map_=None):
        self.laatste = 0.0
        proxy = __import__("os").environ.get("ALL_PROXY", "")
        self.via_curl = proxy.lower().startswith("socks")
        self.robots = {}
        self.map = None
        if map_:
            self.map = {}
            for regel in (pathlib.Path(map_) / "_log.tsv").read_text(encoding="utf-8").splitlines():
                url, status, _g, naam, _dag = regel.split("\t")
                self.map[url] = (int(status), (pathlib.Path(map_) / naam).read_text(encoding="utf-8", errors="replace"))

    def _wacht(self):
        rest = MIN_INTERVAL - (time.monotonic() - self.laatste)
        if rest > 0:
            time.sleep(rest)
        self.laatste = time.monotonic()

    def _ophalen(self, url):
        self._wacht()
        if self.via_curl:
            r = subprocess.run(["curl", "-s", "-L", "--compressed", "-m", "40", "-A", USER_AGENT, "-w", "\n%{http_code}", url], capture_output=True)
            tekst = r.stdout.decode("utf-8", "replace")
            kop, _, status = tekst.rpartition("\n")
            return int(status or 0), kop
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=40) as resp:
                return resp.status, resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, ""
        except OSError as e:
            return 0, str(e)

    def _mag(self, url):
        p = urllib.parse.urlparse(url)
        host = p.scheme + "://" + p.netloc
        if host not in self.robots:
            status, tekst = self._ophalen(host + "/robots.txt")
            rp = urllib.robotparser.RobotFileParser()
            ok, reden = True, ""
            if status >= 500 or status == 0:
                ok, reden = False, "robots.txt geeft een serverfout"
            else:
                rp.parse(tekst.splitlines() if status == 200 else [])
                for blok in re.split(r"\n\s*\n", tekst if status == 200 else ""):
                    agenten = re.findall(r"(?im)^user-agent:\s*(\S+)", blok)
                    if re.search(r"(?im)^disallow:\s*\S", blok) and any(AI_AGENTEN.search(a) for a in agenten if a != "*"):
                        ok, reden = False, "robots.txt noemt een AI-agent bij naam: " + ", ".join(agenten)
            self.robots[host] = (rp, ok, reden)
        rp, ok, reden = self.robots[host]
        return (False, reden) if not ok else (rp.can_fetch(USER_AGENT, url), "robots.txt verbiedt deze pagina")

    def get(self, url):
        if self.map is not None:
            return self.map.get(url, (0, "niet opgeslagen"))
        mag, reden = self._mag(url)
        return (reden, "") if not mag else self._ophalen(url)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--schrijf", action="store_true")
    ap.add_argument("--alles", action="store_true")
    ap.add_argument("--map")
    ap.add_argument("--csv", action="store_true")
    ap.add_argument("--valideer", action="store_true")
    a = ap.parse_args(argv)
    oud = lees_json(DATA / "sancties.json", [])
    if a.csv:
        schrijf_csv(oud, DATA / "sancties.csv")
        return 0
    if a.valideer:
        f = valideer(oud)
        print("\n".join(f) if f else "in orde: %d rijen" % len(oud))
        return 1 if f else 0
    if not (a.dry_run or a.schrijf):
        ap.error("kies --dry-run, --schrijf, --csv of --valideer")
    vandaag = dt.date.today().isoformat()
    rijen, fouten = bouw(oud, Lezer(a.map).get, vandaag, alles=a.alles)
    v = verschil(oud, rijen)
    print("besluiten: %d (was %d); erbij %d, weg %d, veranderd %d; fouten %d" % (len(rijen), len(oud), len(v["erbij"]), len(v["weg"]), len(v["veranderd"]), len(fouten)))
    for k in ("erbij", "veranderd", "weg"):
        for r in v[k][:20]:
            print("  %s: %s" % (k, r))
    for f in fouten[:20]:
        print("  fout:", f)
    f = valideer(rijen)
    if f:
        print("\n".join(f[:20]))
        return 1
    if a.schrijf:
        schrijf_json(DATA / "sancties.json", rijen)
        schrijf_csv(rijen, DATA / "sancties.csv")
        schrijf_json(DATA / "status.json", {"gelezen_op": vandaag, "aantal": len(rijen), **v, "fouten": fouten})
    return 0


if __name__ == "__main__":
    sys.exit(main())
