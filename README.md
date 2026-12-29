# Wado

Digitaler Kleiderschrank: Welches Teil liegt an welchem Standort, ist das Hockey-Set komplett, wo stehen die Laufschuhe, was trägst du wie oft?

## Starten

```bash
python3 start.py          # nur auf diesem Rechner: http://localhost:8420
python3 start.py --lan    # auch fürs Handy im selben WLAN, mit Passwort
python3 start.py --server # Dauerbetrieb hinter Tailscale, siehe unten
```

Beim ersten Start lädt das Skript die nötigen Pakete in `.venv`. Danach läuft alles ohne Internet. Mit `--lan` zeigt das Terminal die Adresse fürs Handy und das Passwort.

`--lan` überträgt unverschlüsselt (http). Nutze es nur in einem WLAN, dem du vertraust. Von unterwegs geht es über Tailscale.

## Eigener Server auf Windows, mit App fürs Handy

Der Windows-Rechner läuft durch, [Tailscale](https://tailscale.com) verbindet ihn verschlüsselt mit deinen Geräten. Die App ist nicht im Internet sichtbar, nur in deinem Tailscale-Netz, und fragt zusätzlich einmal pro Gerät nach dem Passwort.

1. **Code holen:** Dieses Repository klonen (`git clone`, mit [Git für Windows](https://git-scm.com/downloads/win)) oder als ZIP laden und entpacken, zum Beispiel nach `C:\Wado`.
2. **Schrank mitnehmen:** Wado auf dem bisherigen Rechner beenden und den Ordner `data` in den neuen Wado-Ordner kopieren. `models` darf auch mit, dann entfällt der Download.
3. **Einrichten:** `windows\einrichten.bat` doppelklicken. Das Skript installiert Python und die Pakete, startet Wado bei jedem Hochfahren und gibt es in Tailscale frei. Vor Installationen und Energie-Einstellungen fragt es. Am Ende stehen Adresse und Passwort im Fenster.
4. **Handy:** Tailscale-App installieren und mit demselben Konto anmelden. Dann die Adresse (`https://….ts.net`) öffnen und installieren:
   - iPhone, Safari: Teilen, „Zum Home-Bildschirm“
   - Android, Chrome: Menü, „App installieren“

Ab dann ist der Windows-Rechner der einzige Ort für die Daten. Öffne auch am Laptop die Tailscale-Adresse, sonst pflegst du zwei getrennte Schränke.

- **Aktualisieren:** `windows\aktualisieren.bat`. **Meldungen:** `data\server.log`.
- **Backup:** den Ordner `data` kopieren.
- **Shop-Bilder:** brauchen Claude Code auch auf dem Windows-Rechner, einmal mit `claude` angemeldet.
- **Wieder entfernen:** `tailscale serve reset`, in der Aufgabenplanung die Aufgabe „Wado“ löschen, dann den Ordner.
- **Nicht `tailscale funnel` benutzen:** Das stellt die App ins offene Internet.

### Was der Rechner können muss

Gemessen auf einem Mac mit M4, 35 Fotos. Windows-Werte weichen ab.

| | Gemessen | Empfehlung |
|---|---|---|
| Arbeitsspeicher | 100 MB nach dem Start, 800 MB nach der ersten Erkennung | Rechner mit 8 GB |
| Festplatte | 1,2 GB für Programm und Modelle, etwa 85 KB pro Foto | 5 GB frei |
| Prozessor | 0,1 s pro Erkennung, im Leerlauf unter 1 % | jeder 64-Bit-Prozessor der letzten zehn Jahre, keine Grafikkarte nötig |
| System | | Windows 10 oder 11, 64 Bit, Python 3.11 bis 3.13 |

**Strom:** Wado selbst braucht fast nichts, der laufende Rechner schon. Watt im Leerlauf × 8,76 ergibt kWh im Jahr: 40 W sind rund 350 kWh, bei 35 ct etwa 120 €. Ein Mini-PC mit 8 W liegt bei etwa 25 €.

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
- **Eigenes Modell:** Pfad als `WADO_YOLO` in `.env`. Welche Klassennamen die App versteht, steht in `CLASSES` in `server/detect.py`, auch `trikot`, `stutzen` und `hockeyhose`.
- **Lizenz:** Ultralytics steht unter AGPL-3.0. Privat ist das egal. Wer die App für andere anbietet, muss den Quellcode offenlegen oder eine Lizenz kaufen.

### Claude

Aus, solange du nichts einträgst. Mit eigenem API-Zugang macht die App Vorschläge. Dafür geht jedes neue Foto an die Claude-API und kostet dort Geld.

`.env.example` nach `.env` kopieren und `ANTHROPIC_API_KEY` eintragen. Oder ohne Key: `ant auth login` und `WADO_CLAUDE=1` in `.env` ([ant CLI](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart)).

Sind beide an, findet YOLO die Teile und Claude ergänzt Style, Name und Hockey-Angaben. Beim Vergleich mit dem Schrank sucht dann Claude.

Die Erkennung hilft an drei Stellen: beim Anlegen neuer Teile, beim Outfit-Foto und beim Umzug per Foto („Das nehme ich alles mit“). Welcher Style wann passt, steht als feste Regel in `app/prompts.json` und für die Anzeige in `STYLE_RULES` in `app/app.js`.

In den Einstellungen der App lässt sich die Erkennung abschalten.

## Shop und IRL

Der Schrank legt für jede Kategorie von selbst einen Ordner an. Oben rechts wechselst du die Ansicht: **IRL** zeigt deine eigenen Fotos, **Shop** die erstellten Shop-Bilder. Wo es noch keins gibt, bleibt dein Foto stehen. Die Wahl gilt pro Gerät.

Ein Shop-Bild erstellst du beim Teil unter „Bearbeiten“ oder im geöffneten Outfit. Mit „Eigenes Shop-Bild“ setzt du dort auch ein fertiges Bild ein, zum Beispiel aus ChatGPT. Es liegt als `shopId` neben dem Originalfoto (`photoId`). Ersetzt du das Foto, wird das Shop-Bild gelöscht.

**Claude zeichnet, ohne API-Kosten:** Claude kann keine Fotos erzeugen, aber Zeichnungen als SVG-Code schreiben. `server/shop.py` schickt das Foto dafür an das Programm [Claude Code](https://code.claude.com/docs/en/setup) auf diesem Rechner. Das läuft über dessen Anmeldung und zählt zum Limit deines Abos. Ein API-Key wird dabei nie benutzt, auch wenn einer in `.env` steht. Ein Bild dauert etwa drei Minuten. Ist in deinem Claude-Konto Zusatznutzung eingeschaltet, kann Claude nach Erreichen des Limits darüber abrechnen.

## Avatar im Zeichentrick-Stil

Der Avatar trägt gezeichnete Kleidung, keine Fotoausschnitte. Das läuft in zwei Schritten:

1. **Schnitt lesen:** `pattern()` in `server/skin.py` liest aus dem Schrankfoto Farben, Ärmellänge, abgesetzte Seiten, Kragen, Reißverschluss, gleichmäßige Streifen quer oder längs, Strickmuster, Hosenweite und den Aufdruck als Farbflächen. Streifen zählen nur, wenn sie sich fast überall auf dem Stoff wiederholen. Das braucht YOLO, läuft auf deinem Rechner und wird nicht gespeichert.
2. **Zeichnen:** `tailor()` in `app/avatar.js` verbindet das mit deinen Angaben, `drawAvatar()` zeichnet. Deine Farbe gilt, das Foto liefert nur die Nuance: Weiß bleibt weiß, auch wenn das Foto dunkel ist. Nur bei „Bunt“ oder ohne Angabe entscheidet das Foto. Auch der Name geht vor: „Baggy“, „Halfzip“, „Hoodie“, „Hemd“, „Strick“, „Cargo“ oder „Kurz“ bestimmen die Form.

Schuhe, Socken, Kleider und andere Accessoires sowie Teile ohne Foto und das Artifact zeichnet er nur nach Name und Farbe. Karos und kleine Muster auf der ganzen Fläche erkennt er nicht.

## Standort erkennen

Auf der Startseite zeigt der Avatar nur Outfits aus Teilen, die dort liegen, wo du gerade bist. „Standort erkennen“ merkt sich pro Ort eine auf etwa 100 m gerundete Position. Ab dann wählt die App den Ort beim Öffnen selbst.

Browser geben die Position nur auf `localhost` oder über https frei, also auch über Tailscale. Mit `--lan` am Handy und im Claude-Artifact wählst du den Ort von Hand.

## Sport

Der Reiter „Sport“ zeigt eine Kachel pro Set: wo die Sachen liegen, was fehlt und kleine Bilder der Teile. Am Handy wischst du seitlich durch die Sets. Teile, die zu keinem Set gehören, stehen unter „Weitere Teile“. Die Sets stehen in `SPORTS` in `app/app.js`:

- **Spielset:** Trikot schwarz und weiß, Stutzen schwarz und weiß, Spielhose, Hallenschuhe. Die Farbe kommt aus dem Feld „Farbe“.
- **Trainingsset:** Stutzen, kurze Hose, Sport-T-Shirt.
- **Laufset:** Sportoberteil, Sporthose, Laufschuhe.

Sporthosen und Sportoberteile zählen für Training und Laufen, Trikots nur fürs Spiel. Teile ohne Sport-Angabe zählen mit, wenn sie den Style Sport oder die Kategorie Sportkleidung haben.

 Laufschuhe erkennt die App am Namen („Laufschuh“, „Running“, „Jogging“, Kategorie Schuhe). Eine weitere Sportart ist ein Eintrag in `SPORTS` in `app/app.js`.

## Daten

Alles liegt in `data/`: `wado.db` (SQLite), `photos/` und `wado-vault/`. Der Ordner ist nicht im Git. Für ein Backup reicht es, ihn zu kopieren oder in den Einstellungen einen Export zu erstellen.

### Speicherplatz

Fast der ganze Platz geht für Fotos drauf, die Datenbank selbst ist winzig. Deshalb tauscht die App Rechenzeit gegen Platz:

- **WebP statt JPEG:** Der Server rechnet jedes Foto einmal um. Im Test wurde aus 152 KB 57 KB.
- **Gleiche Teile:** ein Eintrag, ein Foto, eine Anzahl pro Standort. Beim Umziehen wählst du, wie viele mitkommen.
- **Gleiches Foto:** Die Prüfsumme ist der Dateiname, dasselbe Bild liegt nur einmal da.
- **Outfits:** Beim Eintragen entscheidest du, ob das Foto bleibt. Ohne Foto speichert die App nur die Liste der Teile, und der Avatar zeichnet das Outfit bei jeder Anzeige neu.

„Aufräumen“ in den Einstellungen wandelt ältere JPEGs um und löscht Fotos ohne Eintrag. Im Artifact bleiben Fotos JPEG.

### Obsidian-Vault, auch für Claude

Der Server schreibt den Schrank nach jeder Änderung als Markdown nach `data/wado-vault/`: eine Notiz pro Teil, Standort und Outfit, dazu `Kleiderschrank.md` als Übersicht. Den Ordner in Obsidian als Vault öffnen oder in Claude hinzufügen. Eine `CLAUDE.md` darin erklärt Claude den Aufbau.

- **Eigener Ort:** `WADO_VAULT` in `.env`, zum Beispiel ein Unterordner in einem bestehenden Vault. `aus` schaltet ihn ab. Fremde Dateien bleiben unberührt.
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
| `server/` | FastAPI, SQLite, Fotos, Claude-API, YOLO (`detect.py`), Wiedererkennen (`match.py`), Schnitt für den Avatar (`skin.py`), Zeichnungen von Claude (`shop.py`), Obsidian-Vault (`vault.py`) |
| `windows/` | Einrichten und Aktualisieren auf einem Windows-Server |

Bis Dezember 2026 hieß die App „Wadorobu“. Alte Datenbank, Vault-Ordner, Einstellungen und Exporte übernimmt sie beim Start von selbst.

## Tests

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

Die Tests in `tests/test_app.py` brauchen ein installiertes Google Chrome.
