# Wadorobu

Digitaler Kleiderschrank: Welches Teil liegt an welchem Standort, ist das Hockey-Set komplett, wo stehen die Laufschuhe, was trägst du wie oft?

## Starten

```bash
python3 start.py          # nur auf diesem Rechner: http://localhost:8420
python3 start.py --lan    # auch fürs Handy im selben WLAN, mit Passwort
```

Beim ersten Start lädt das Skript die nötigen Pakete in `.venv`. Danach läuft alles ohne Internet. Mit `--lan` zeigt das Terminal die Adresse fürs Handy und das Passwort.

`--lan` überträgt unverschlüsselt (http). Nutze es nur in einem WLAN, dem du vertraust. Für den Zugriff von unterwegs braucht es ein Hosting mit https, das ist noch nicht eingebaut.

## Kleidungserkennung (optional)

Ohne Einrichtung trägst du Name, Farbe und Kategorie von Hand ein. Es gibt zwei Helfer, einzeln oder zusammen.

### YOLO, auf diesem Rechner

```bash
python3 start.py --yolo
```

Das installiert einmalig [Ultralytics](https://github.com/ultralytics/ultralytics) und lädt ein auf Kleidung trainiertes Modell nach `models/` (24 MB, dazu 88 MB fürs Wiedererkennen, Prüfsummen werden geprüft). Danach reicht `python3 start.py`. Kein Foto verlässt den Rechner, und es kostet nichts pro Foto.

- **Modell:** [YOLOv8s-seg von Samuel77](https://huggingface.co/Samuel77/YOLOv8s-seg-fashionpedia), trainiert auf DeepFashion2 und Fashionpedia. Es kennt 13 Arten: Hemd, T-Shirt, Pullover, Cardigan, Jacke, Mantel, Hose, Shorts, Rock, Kleid, Jumpsuit, Schuhe, Tasche. Der Autor nennt keine Trefferquote.
- **Wiedererkennen:** Ein zweites Modell ([DINOv2 klein](https://huggingface.co/timm/vit_small_patch14_dinov2.lvd142m), 88 MB, Apache-2.0) vergleicht jedes gefundene Teil mit den Fotos im Schrank. Neue Teile sind sofort bekannt, ohne Training.
- **Lernen:** Bestätigst du ein Outfit, merkt sich die App pro Teil einen Fingerabdruck aus Zahlen (768 Byte, höchstens zehn pro Teil), kein Bild. Löschst du das Outfit oder nimmst das Teil heraus, vergisst sie ihn wieder. Das Gelernte steht nicht im Export. Es entsteht nur, wenn YOLO sucht, nicht Claude.
- **Farbe:** misst die App selbst innerhalb des erkannten Umrisses.
- **Mehrere Teile in einem Foto:** Jedes wird ein eigener Eintrag mit eigenem Ausschnitt.
- **Grenzen:** Socken, Stutzen, Trikotnummern, Muster und Marken kennt das Modell nicht. Ein Trikot erscheint als T-Shirt.
- **Eigenes Modell:** Pfad als `WADOROBU_YOLO` in `.env`. Welche Klassennamen die App versteht, steht in `CLASSES` in `server/detect.py`, auch `trikot`, `stutzen` und `hockeyhose`.
- **Lizenz:** Ultralytics steht unter AGPL-3.0. Privat ist das egal. Wer die App für andere anbietet, muss den Quellcode offenlegen oder eine Lizenz kaufen.

### Claude

Mit eigenem Claude-Zugang macht die App Vorschläge. Dafür geht jedes neue Foto an die Claude-API und kostet dort Geld.

`.env.example` nach `.env` kopieren und `ANTHROPIC_API_KEY` eintragen. Oder ohne Key: `ant auth login` und `WADOROBU_CLAUDE=1` in `.env` ([ant CLI](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart)).

Sind beide an, findet YOLO die Teile und Claude ergänzt Style, Name und Hockey-Angaben. Beim Vergleich mit dem Schrank sucht dann Claude.

Die Erkennung hilft an drei Stellen: beim Anlegen neuer Teile, beim Outfit-Foto und beim Umzug per Foto („Das nehme ich alles mit“). Welcher Style wann passt, steht als feste Regel in `app/prompts.json` und für die Anzeige in `STYLE_RULES` in `app/app.js`.

In den Einstellungen der App lässt sich die Erkennung abschalten.

## Shop und IRL

Der Schrank legt für jede Kategorie von selbst einen Ordner an. Oben rechts wechselst du die Ansicht: **IRL** zeigt deine eigenen Fotos, **Shop** die erstellten Shop-Bilder. Wo es noch keins gibt, bleibt dein Foto stehen. Die Wahl gilt pro Gerät.

Ein Shop-Bild erstellst du beim Teil unter „Bearbeiten“ oder im geöffneten Outfit. Mit „Eigenes Shop-Bild“ setzt du dort auch ein fertiges Bild ein, zum Beispiel aus ChatGPT. Es liegt als `shopId` neben dem Originalfoto (`photoId`). Ersetzt du das Foto, wird das Shop-Bild gelöscht.

**Noch offen:** der Aufruf von Nano Banana 3. Bis dahin ist der Knopf grau.

1. `create()` in `server/shop.py` ausfüllen. Es bekommt JPEGs und gibt die Bytes des fertigen Bildes zurück. Modellname und Bildanweisungen stehen in derselben Datei.
2. `GEMINI_API_KEY` in `.env` eintragen und neu starten. Damit wird der Knopf aktiv.

## Avatar im Zeichentrick-Stil

Der Avatar trägt gezeichnete Kleidung, keine Fotoausschnitte. Das läuft in zwei Schritten:

1. **Schnitt lesen:** `pattern()` in `server/skin.py` liest aus dem Schrankfoto Farben, Ärmellänge, abgesetzte Seiten, Kragen, Reißverschluss, Querstreifen mit Strickmotiven, Hosenweite und den Aufdruck als Farbflächen. Das braucht YOLO, läuft auf deinem Rechner und wird nicht gespeichert.
2. **Zeichnen:** `tailor()` in `app/avatar.js` verbindet das mit Name und Kategorie, `drawAvatar()` zeichnet. Der Name geht vor: „Baggy“, „Halfzip“, „Hoodie“, „Hemd“, „Strick“, „Cargo“ oder „Kurz“ bestimmen die Form.

Schuhe, Socken, Kleider und andere Accessoires sowie Teile ohne Foto und das Artifact zeichnet er nur nach Name und Farbe. Längsstreifen, Karos und Muster auf der ganzen Fläche erkennt er nicht.

## Standort erkennen

Auf der Startseite zeigt der Avatar nur Outfits aus Teilen, die dort liegen, wo du gerade bist. „Standort erkennen“ merkt sich pro Ort eine auf etwa 100 m gerundete Position. Ab dann wählt die App den Ort beim Öffnen selbst.

Browser geben die Position nur auf `localhost` oder über https frei. Mit `--lan` am Handy und im Claude-Artifact wählst du den Ort von Hand.

## Sport

Der Reiter „Sport“ zeigt pro Sportart, wo die Sachen liegen und ob an einem Ort alles Nötige da ist. Die Sets stehen in `SPORTS` in `app/app.js`:

- **Spielset:** Trikot schwarz und weiß, Stutzen schwarz und weiß, Spielhose, Hallenschuhe. Die Farbe kommt aus dem Feld „Farbe“.
- **Trainingsset:** Stutzen, kurze Hose, Sport-T-Shirt.
- **Laufset:** Sportoberteil, Sporthose, Laufschuhe.

Sporthosen und Sportoberteile zählen für Training und Laufen, Trikots nur fürs Spiel. Teile ohne Sport-Angabe zählen mit, wenn sie den Style Sport oder die Kategorie Sportkleidung haben.

 Laufschuhe erkennt die App am Namen („Laufschuh“, „Running“, „Jogging“, Kategorie Schuhe). Eine weitere Sportart ist ein Eintrag in `SPORTS` in `app/app.js`.

## Daten

Alles liegt in `data/`: `wadorobu.db` (SQLite), `photos/` und `wadorobu-vault/`. Der Ordner ist nicht im Git. Für ein Backup reicht es, ihn zu kopieren oder in den Einstellungen einen Export zu erstellen.

### Speicherplatz

Fast der ganze Platz geht für Fotos drauf, die Datenbank selbst ist winzig. Deshalb tauscht die App Rechenzeit gegen Platz:

- **WebP statt JPEG:** Der Server rechnet jedes Foto einmal um. Im Test wurde aus 152 KB 57 KB.
- **Gleiche Teile:** ein Eintrag, ein Foto, eine Anzahl pro Standort. Beim Umziehen wählst du, wie viele mitkommen.
- **Gleiches Foto:** Die Prüfsumme ist der Dateiname, dasselbe Bild liegt nur einmal da.
- **Outfits:** Beim Eintragen entscheidest du, ob das Foto bleibt. Ohne Foto speichert die App nur die Liste der Teile, und der Avatar zeichnet das Outfit bei jeder Anzeige neu.

„Aufräumen“ in den Einstellungen wandelt ältere JPEGs um und löscht Fotos ohne Eintrag. Im Artifact bleiben Fotos JPEG.

### Obsidian-Vault, auch für Claude

Der Server schreibt den Schrank nach jeder Änderung als Markdown nach `data/wadorobu-vault/`: eine Notiz pro Teil, Standort und Outfit, dazu `Kleiderschrank.md` als Übersicht. Den Ordner in Obsidian als Vault öffnen oder in Claude hinzufügen. Eine `CLAUDE.md` darin erklärt Claude den Aufbau.

- **Eigener Ort:** `WADOROBU_VAULT` in `.env`, zum Beispiel ein Unterordner in einem bestehenden Vault. `aus` schaltet ihn ab. Fremde Dateien bleiben unberührt.
- **Nur eine Richtung:** Die App liest den Vault nicht zurück. Umzüge machst du in der App.
- **Eigene Notizen** unter der Trennlinie bleiben erhalten, auch beim Umbenennen. Alles darüber wird überschrieben.
- **Kein doppelter Platz:** Fotos sind Hardlinks auf `photos/`. Liegt der Vault auf einem anderen Laufwerk, sind es Kopien.
- **Nicht enthalten:** deine Positionen und Outfit-Fotos.

## Als Claude-Artifact

Der Ordner `app/` läuft unverändert auch als Claude-Artifact. Dort übernimmt das Artifact Speicher, Fotos und Erkennung. Beide Varianten gleichen sich nicht ab. Mit Export und Import ziehst du um.

Das Artifact braucht `db` (Lesen und Schreiben nur für den Eigentümer), `assets`, `sample` mit Bildern und `downloads`.

## Aufbau

| Pfad | Aufgabe |
|---|---|
| `app/app.js` | Oberfläche: Startseite mit Avatar und vier Nebenseiten |
| `app/avatar.js` | Avatar zeichnen, Regeln für die Outfit-Vorschläge |
| `app/parts.js` | Funde im Foto einzeichnen, ausschneiden, mit dem Schrank vergleichen |
| `app/store.js` | Speicherschicht für beide Varianten, Export und Import |
| `app/prompts.json` | Anweisungen für die Erkennung, von beiden Varianten genutzt |
| `server/` | FastAPI, SQLite, Fotos, Claude-API, YOLO (`detect.py`), Wiedererkennen (`match.py`), Schnitt für den Avatar (`skin.py`), Shop-Bilder (`shop.py`), Obsidian-Vault (`vault.py`) |

## Tests

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

Die Tests in `tests/test_app.py` brauchen ein installiertes Google Chrome.
