# Boetes en dwangsommen van de Kansspelautoriteit, besluit voor besluit

Een overzicht van [onlinecasinozondercruks.io](https://onlinecasinozondercruks.io/boetes-kansspelautoriteit/), waar dezelfde gegevens als leesbare pagina staan.

De Kansspelautoriteit (KSA) maakt elk sanctiebesluit openbaar op [kansspelautoriteit.nl/sanctiebesluiten](https://kansspelautoriteit.nl/sanctiebesluiten).
Wie wil weten wie wanneer is beboet, voor welk bedrag en of de rechter er iets van vond, moet nu bladeren langs tientallen
pagina's. Hier staat het naast elkaar: één rij per besluitpagina, met een link naar die pagina en naar de stukken erop.

Besluiten zijn geen auteursrechtelijk beschermd werk (artikel 11 Auteurswet) en feiten zijn vrij. Wij schrijven daarom
alleen eigen rijen en eigen labels, en nemen geen zinnen van de KSA over. Het is geen juridisch advies; voor de geldende
tekst kijk je in het besluit zelf.

## Wat staat waar

| Pad | Inhoud |
|---|---|
| `data/sancties.json` | Alle besluiten, nieuwste eerst. |
| `data/sancties.csv` | Dezelfde rijen als CSV (UTF-8; lijsten met `;` gescheiden). |
| `data/status.json` | Wat de laatste leesronde vond: aantal, nieuwe rijen, gewijzigde rijen, fouten. |
| `scripts/bijwerken.py` | Leest de KSA-pagina's en bouwt de bestanden. |
| `tests/` | Tests met zelfgeschreven voorbeeldpagina's. |

Velden per rij:

| Veld | Betekenis |
|---|---|
| `id`, `bron_url` | Het laatste deel van het adres, en de besluitpagina op kansspelautoriteit.nl. |
| `datum`, `partij` | De publicatiedatum en de naam waaronder de KSA het besluit publiceert (soms geen bedrijfsnaam). |
| `soort`, `soorten` | Hoofdsoort (`boete`, `last_onder_dwangsom`, `invordering`, `bestuursdwang`, `aanwijzing`, `bindende_aanwijzing`, `waarschuwing`) en alles wat op de pagina voorkomt. Leeg als de inleiding niets duidelijks zegt. |
| `bedrag_eur` | Alleen gevuld bij een boete of invordering waarvan de inleiding precies één bedrag noemt. Anders `null`. |
| `bedragen_eur`, `verlaagd` | Alle bedragen uit de inleiding, en of daar staat dat een boete is verlaagd. |
| `merk_of_site` | Merknaam of website die de inleiding noemt; leeg als er geen staat. |
| `reden`, `reden_nl` | Onze indeling in vaste categorieën (bijvoorbeeld `zorgplicht`, `aanbod_zonder_vergunning`) en de zin die erbij hoort. Leeg als we het niet kunnen indelen. |
| `stand`, `uitkomst` | Hoe ver bezwaar en beroep zijn, en wat de rechter oordeelde, volgens de statusregels op de pagina. Leeg als de pagina daar niets over zegt. |
| `uitspraken` | ECLI's die de KSA-pagina zelf noemt, met link naar rechtspraak.nl. Wij koppelen niets op eigen gezag. |
| `documenten` | De stukken op de pagina: soort, datum en adres van het pdf-bestand. |
| `gelezen_op` | De dag waarop we de pagina lazen. |

## Wat wij er zelf van maken, en wat niet

- Indelingen als `reden`, `stand` en `uitkomst` komen uit zoekpatronen bovenin `scripts/bijwerken.py`. Het zijn onze
  etiketten, geen woorden van de KSA. Past er geen patroon, dan blijft het veld leeg in plaats van een gok.
- De pdf-bestanden zelf lezen we niet. Een bedrag dat alleen in een pdf staat, ontbreekt dus.
- Bij een besluit dat is gewijzigd door bezwaar of beroep kan het bedrag in de inleiding het oorspronkelijke zijn; kijk dan
  naar `verlaagd` en naar de besluitpagina.
- Vier pdf-bestanden over Casino Zoetermeer laat de KSA in haar `robots.txt` buiten bereik; die zijn niet gelezen. Alleen
  hun adres staat er.

## Bijwerken

```
python -I scripts/bijwerken.py --dry-run          # laat zien wat er zou veranderen
python -I scripts/bijwerken.py --schrijf          # nieuwe en nog niet afgesloten besluiten lezen en opslaan
python -I scripts/bijwerken.py --schrijf --alles  # alles opnieuw lezen
python -I scripts/bijwerken.py --valideer         # de opbouw controleren, zonder netwerk
```

We lezen wekelijks. Alleen de standaardbibliotheek van Python 3, hoogstens één verzoek per seconde, een eigen
User-Agent en `robots.txt` als regel. Noemt een site daarin een AI-agent bij naam, dan lezen we hem niet. Tests:
`python -m unittest discover -s tests`.

## Licentie

Gegevens en tekst: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), met vermelding van "onlinecasinozondercruks.io, naar
besluiten van de Kansspelautoriteit". Code: MIT. Een fout of een ontbrekend besluit meld je via een issue.
Er staan hier geen casinolijsten, aanbiedingen of affiliatelinks.
