"""Durchläufe in echtem Chrome. SHOTS=ordner speichert Bildschirmfotos."""

import json
import os
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright

from server.main import create_app

FAKE = Path(__file__).with_name("fake_claude.js")
SHOTS = os.environ.get("SHOTS")


class Server:
    def __init__(self, data_dir, password=None):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self.uv = uvicorn.Server(uvicorn.Config(create_app(data_dir, password), port=self.port, log_level="error"))
        self.thread = threading.Thread(target=self.uv.run, daemon=True)
        self.thread.start()
        while not self.uv.started:
            time.sleep(0.02)

    def stop(self):
        self.uv.should_exit = True
        self.thread.join(5)


@pytest.fixture(autouse=True)
def no_claude(monkeypatch):
    for key in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "WADO_CLAUDE"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr("server.shop.program", lambda: None)
    monkeypatch.setenv("WADO_YOLO", "/gibt/es/nicht.pt")
    monkeypatch.setattr("server.match.MODEL", Path("/gibt/es/nicht"))


@pytest.fixture
def server(tmp_path):
    s = Server(tmp_path / "data")
    yield s
    s.stop()


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome")
        yield b
        b.close()


@pytest.fixture
def page(browser):
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="de-DE")
    ctx.set_default_timeout(6000)
    p = ctx.new_page()
    p.errors = []
    p.on("pageerror", lambda e: p.errors.append(str(e)))
    p.on("console", lambda m: m.type == "error" and p.errors.append(m.text))
    yield p
    ctx.close()
    assert p.errors == []


@pytest.fixture(scope="module")
def photos(browser, tmp_path_factory):
    """Gezeichnete Kleidungsfotos, größer als 1200 px."""
    out, folder = [], tmp_path_factory.mktemp("fotos")
    p = browser.new_page(viewport={"width": 1500, "height": 1900})
    shirt = "M8 3 3 6l2 5 2-1v11h10V10l2 1 2-5-5-3c-1 2.5-7 2.5-8 0z"
    socks = "M7 2h4v12l-2 6H5l2-6zM14 2h4v12l-2 6h-4l2-6z"
    shorts = "M5 5h14l2 13h-7l-2-7-2 7H3z"
    for name, path, color, bg in [("trikot", shirt, "#1f4fa8", "#e9e2da"), ("stutzen", socks, "#cf2027", "#ddd8d0"),
                                  ("hose", shorts, "#1c1c1c", "#e6e0d8"), ("hemd", shirt, "#8cc4ea", "#efe8de")]:
        p.set_content(f'<body style="margin:0;background:{bg}"><svg viewBox="0 0 24 30" style="width:100vw;height:100vh"><path transform="translate(0 3)" d="{path}" fill="{color}"/></svg>')
        f = folder / f"{name}.jpg"
        p.screenshot(path=str(f), type="jpeg")
        out.append(f)
    p.close()
    return out


def shot(page, name):
    if SHOTS:
        page.wait_for_timeout(250)
        page.screenshot(path=f"{SHOTS}/{name}.png", full_page="sheet" not in name)


def no_overflow(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def welcome(page, url):
    page.goto(url)
    page.get_by_label("Erster Standort").fill("Wohnung")
    page.get_by_label("Zweiter Standort").fill("Elternhaus")
    page.get_by_role("button", name="Loslegen").click()
    expect(page.get_by_role("heading", name="Drip")).to_be_visible()
    tab(page, "Schrank")
    expect(page.get_by_role("heading", name="Kleiderschrank")).to_be_visible()


def pick_files(page, button, files):
    with page.expect_file_chooser() as fc:
        page.get_by_role("button", name=button).click()
    fc.value.set_files([str(f) for f in files])


def add(page, name, category=None, hockey=None, location="Wohnung", number=None):
    d = page.get_by_role("dialog")
    d.get_by_label("Name").fill(name)
    if category:
        d.get_by_label("Kategorie").select_option(category)
    d.get_by_label("Standort").select_option(label=location)
    if hockey:
        d.get_by_role("combobox", name="Sport", exact=True).select_option(f"Hockey: {hockey}")
        if number:
            d.get_by_label("Nummer").fill(number)
    d.get_by_role("button", name="Speichern").click()


def folder(page, name):
    page.locator(f'[data-folder="{name}"]').click()
    expect(page.locator(".folder-open .grid")).to_be_visible()
    page.wait_for_timeout(400)      # Ordner ist aufgegangen
    return page.locator(".folder-open")


def tab(page, name):
    page.locator("#tabs").get_by_role("link", name=name).click()


def fill_wardrobe(page, photos):
    pick_files(page, "Teile fotografieren", photos)
    expect(page.get_by_text("Foto 1 von 4")).to_be_visible()
    expect(page.locator("dialog .big img")).to_be_visible()
    shot(page, "sheet-erfassen")
    add(page, "Heimtrikot", "Sportkleidung", "Trikot", number="17")
    expect(page.get_by_text("Foto 2 von 4")).to_be_visible()
    add(page, "Rote Stutzen", "Socken", "Stutzen", "Elternhaus")
    expect(page.get_by_text("Foto 3 von 4")).to_be_visible()
    add(page, "Schwarze Hockeyhose", "Hose", "Hose")
    expect(page.get_by_text("Foto 4 von 4")).to_be_visible()
    add(page, "Hellblaues Hemd", "Oberteil")
    expect(page.get_by_text("4 Teile an 2 Standorten")).to_be_visible()


def test_standalone_flow(page, server, photos, tmp_path):
    outside = []
    page.on("request", lambda r: outside.append(r.url) if not r.url.startswith(("http://127.0.0.1:", "blob:", "data:")) else None)
    welcome(page, server.url)
    shot(page, "leer")
    fill_wardrobe(page, photos)
    no_overflow(page)
    shot(page, "schrank")
    size = page.evaluate("async () => { const i = document.querySelector('.folder img'); await i.decode(); return Math.max(i.naturalWidth, i.naturalHeight) }")
    assert size == 1200

    tab(page, "Sport")
    expect(page.get_by_role("group", name="Trainingsset in Wohnung").get_by_text("Es fehlen Stutzen (in Elternhaus) und Sport-T-Shirt")).to_be_visible()
    no_overflow(page)
    shot(page, "hockey-unvollstaendig")

    # Verschieben, Hockey zeigt es, rückgängig machen
    tab(page, "Umziehen")
    page.get_by_role("button", name="Rote Stutzen").click()
    page.get_by_label("Wohin?").select_option(label="Wohnung")
    shot(page, "umziehen")
    page.get_by_role("button", name="1 Teil verschieben").click()
    expect(page.get_by_text("1 Teil nach Wohnung", exact=True)).to_be_visible()
    no_overflow(page)
    tab(page, "Sport")
    expect(page.get_by_role("group", name="Trainingsset in Wohnung").get_by_text("Es fehlt Sport-T-Shirt")).to_be_visible()
    shot(page, "hockey-komplett")
    tab(page, "Umziehen")
    page.get_by_role("button", name="Rückgängig").click()
    expect(page.get_by_text("Noch keine.")).to_be_visible()
    tab(page, "Sport")
    expect(page.get_by_role("group", name="Trainingsset in Wohnung").get_by_text("Es fehlen Stutzen (in Elternhaus) und Sport-T-Shirt")).to_be_visible()
    page.get_by_role("button", name="Trainingsset nach Elternhaus").click()
    expect(page.get_by_role("group", name="Trainingsset in Elternhaus").get_by_text("Es fehlt Sport-T-Shirt")).to_be_visible()

    # Voller Standort lässt sich nicht löschen
    tab(page, "Umziehen")
    page.get_by_role("button", name="Löschen").first.click()
    expect(page.locator("#toast")).to_contain_text("Verschieb sie zuerst")

    # Outfit
    tab(page, "Outfits")
    pick_files(page, "Outfit fotografieren", photos[3:])
    d = page.get_by_role("dialog")
    d.get_by_label("Style").select_option("Business")
    d.get_by_role("button", name="Hellblaues Hemd").click()
    shot(page, "sheet-outfit")
    d.get_by_role("button", name="Speichern").click()
    expect(page.get_by_text("1 Outfit festgehalten, 1 in diesem Monat")).to_be_visible()
    no_overflow(page)
    shot(page, "outfits")

    # Bearbeiten und Detail
    tab(page, "Schrank")
    folder(page, "Oberteil").get_by_role("button", name="Hellblaues Hemd").click()
    expect(page.get_by_text("1-mal getragen, zuletzt: Heute")).to_be_visible()
    shot(page, "sheet-detail")
    page.get_by_text("Bearbeiten", exact=True).click()
    page.get_by_role("dialog").last.get_by_label("Name").fill("Oxfordhemd")
    page.get_by_role("button", name="Änderungen speichern").click()
    expect(page.get_by_role("button", name="Oxfordhemd")).to_be_visible()
    page.locator(".folder-open").get_by_role("button", name="Schließen").click()
    expect(page.locator(".folder-open")).to_have_count(0)
    page.get_by_label("Suchen").fill("stutzen")
    expect(page.locator(".tile")).to_have_count(1)

    # Neustart des Servers: Daten sind noch da
    server.stop()
    again = Server(tmp_path / "data")
    page.goto(again.url + "/#schrank")
    expect(page.get_by_text("4 Teile an 2 Standorten")).to_be_visible()
    assert outside == []

    # Export, dann Import in einen leeren zweiten Schrank
    page.get_by_role("button", name="Einstellungen").click()
    page.get_by_role("button", name="Export erstellen").click()
    expect(page.get_by_text("Export fertig: 4 Teile, 4 Fotos")).to_be_visible()
    shot(page, "sheet-einstellungen")
    with page.expect_download() as dl:
        page.get_by_role("button", name="Datei speichern").click()
    export = tmp_path / "export.json"
    dl.value.save_as(export)
    rows = json.loads(export.read_text())
    assert len(rows) == 5
    assert all(r["jpeg"].startswith("/9j/") for r in rows[1:])
    other = Server(tmp_path / "zwei")
    page.goto(other.url)
    pick_files(page, "Export importieren", [export])
    tab(page, "Schrank")
    expect(page.get_by_text("4 Teile an 2 Standorten")).to_be_visible()
    page.wait_for_function("[...document.querySelectorAll('.folder img')].length === 4 && [...document.querySelectorAll('.folder img')].every(i => i.naturalWidth > 0)")

    # Das Hemdfoto gehört auch zum Outfit und bleibt deshalb liegen
    folder(page, "Oberteil").get_by_role("button", name="Oxfordhemd").click()
    page.get_by_role("button", name="Teil löschen").click()
    page.get_by_role("button", name="Löschen", exact=True).click()
    expect(page.get_by_text("3 Teile an 2 Standorten")).to_be_visible()
    expect(page.locator(".folder-open")).to_have_count(0)       # leerer Ordner schließt sich
    page.wait_for_timeout(200)
    assert len(list((tmp_path / "zwei/photos").glob("*.webp"))) == 4

    # Abgeschnittene Datei wird abgelehnt und hinterlässt nichts
    export.write_text(export.read_text()[:-200])
    page.get_by_role("button", name="Einstellungen").click()
    pick_files(page, "Importieren", [export])
    page.get_by_role("button", name="Importieren").last.click()
    expect(page.get_by_text("keine vollständige Wado-Exportdatei").first).to_be_visible()
    assert len(list((tmp_path / "zwei/photos").glob("*.webp"))) == 4
    again.stop()
    other.stop()


def test_password_page(page, tmp_path):
    s = Server(tmp_path / "data", "geheim")
    page.goto(s.url)
    page.get_by_label("Passwort").fill("falsch")
    page.get_by_role("button", name="Anmelden").click()
    expect(page.get_by_text("Das Passwort stimmt nicht.")).to_be_visible()
    page.get_by_label("Passwort").fill("geheim")
    page.get_by_role("button", name="Anmelden").click()
    expect(page.get_by_label("Erster Standort")).to_be_visible()
    s.stop()
    page.errors = [e for e in page.errors if "401" not in e]


def test_artifact_mode(page, server, photos):
    page.add_init_script(path=str(FAKE))
    page.route("**/_blob/**", lambda r: r.fulfill(path=str(photos[0]), content_type="image/jpeg"))
    welcome(page, server.url)
    page.locator("#mini").click()
    expect(page.get_by_label("Du bist in")).to_be_visible()
    expect(page.get_by_role("button", name="Standort erkennen")).to_have_count(0)   # im Artifact nicht möglich
    tab(page, "Schrank")

    # Claude-Vorschlag füllt das Formular, Markup bleibt Text
    pick_files(page, "Teile fotografieren", photos[:2])
    d = page.get_by_role("dialog")
    expect(d.get_by_text("Vorschlag von Claude")).to_be_visible()
    expect(d.get_by_label("Name")).to_have_value("<b>Trikot</b> Heim")
    expect(d.get_by_label("Nummer")).to_have_value("17")
    d.get_by_role("button", name="Speichern").click()
    expect(d.get_by_text("Foto 2 von 2")).to_be_visible()
    add(page, "Stutzen", hockey="Stutzen")
    expect(page.get_by_text("2 Teile an einem Standort")).to_be_visible()
    assert page.locator(".tile b").count() == 0

    # Umzug bricht nach der Hälfte ab und lässt sich fortsetzen
    tab(page, "Umziehen")
    page.get_by_role("button", name="Alle auswählen").click()
    page.get_by_label("Wohin?").select_option(label="Elternhaus")
    page.evaluate("window.__failAfter = 2")
    page.get_by_role("button", name="2 Teile verschieben").click()
    expect(page.get_by_text("2 von 3 Änderungen sind gespeichert.")).to_be_visible()
    page.get_by_role("button", name="Rest noch mal versuchen").click()
    expect(page.locator("#toast")).to_contain_text("2 Teile nach Elternhaus verschoben")
    assert page.evaluate("new Set(Object.values(__docs.items).map(i => i.locationId)).size") == 1
    assert page.evaluate("Object.keys(__docs.moves).length") == 1

    # Umzug per Foto: Erkanntes ist gewählt, Unsicheres nur vorgeschlagen, Fremdes wird genannt
    pick_files(page, "Das nehme ich alles mit", photos[:1])
    expect(d.get_by_text("1 Teil erkannt.")).to_be_visible()
    expect(d.locator("[aria-pressed=true]")).to_have_count(1)
    expect(d.get_by_text("Vielleicht dabei?")).to_have_count(1)
    expect(d.get_by_text("graue <i>Socken</i>")).to_be_visible()
    d.get_by_label("Wohin?").select_option(label="Elternhaus")
    expect(d.get_by_role("button", name="Liegt schon dort")).to_be_disabled()
    d.get_by_label("Wohin?").select_option(label="Wohnung")
    shot(page, "sheet-foto-umzug")
    d.get_by_role("button", name="1 Teil verschieben").click()
    expect(page.locator("#toast")).to_contain_text("1 Teil nach Wohnung verschoben")
    page.wait_for_function("new Set(Object.values(__docs.items).map(i => i.locationId)).size === 2")

    # Outfit: unbekannte Nummern werden ignoriert
    tab(page, "Outfits")
    pick_files(page, "Outfit fotografieren", photos[:1])
    expect(d.get_by_text("Vorschlag von Claude")).to_be_visible()
    expect(d.locator("[aria-pressed=true]")).to_have_count(1)
    expect(d.get_by_label("Style")).to_have_value("Stylisch")
    d.get_by_role("button", name="Speichern").click()
    expect(page.get_by_text("1 Outfit festgehalten")).to_be_visible()

    page.get_by_role("button", name="Einstellungen").click()
    page.get_by_role("button", name="Export erstellen").click()
    page.get_by_role("button", name="Datei speichern").click()
    page.wait_for_function("window.__saved")
    assert len(json.loads(page.evaluate("window.__saved"))) == 4


def test_old_styles_are_translated(page, tmp_path):
    from server.db import Store
    Store(tmp_path / "data").commit([
        {"type": "set", "collection": "locations", "id": "l", "data": {"name": "Wohnung", "order": 0}},
        {"type": "set", "collection": "items", "id": "a", "data": {"name": "Cardigan", "styles": ["Alltag", "Gemütlich"], "locationId": "l"}},
        {"type": "set", "collection": "items", "id": "b", "data": {"name": "Boxer", "category": "Unterhose", "locationId": "l"}},
        {"type": "set", "collection": "outfits", "id": "o", "data": {"date": "2026-12-01", "style": "Schick", "itemIds": ["a"]}}])
    s = Server(tmp_path / "data")
    page.goto(s.url + "/#schrank")
    folder(page, "Sonstiges").get_by_role("button", name="Cardigan").click()
    expect(page.get_by_role("dialog").last.get_by_text("Casual", exact=True).first).to_be_visible()
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).to_have_count(0)
    expect(folder(page, "Unterwäsche").get_by_role("button", name="Boxer")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator(".folder-open")).to_have_count(0)
    tab(page, "Outfits")
    expect(page.get_by_text("Business, 100 %")).to_be_visible()
    s.stop()


def test_recognition_declined(page, server, photos):
    page.add_init_script(path=str(FAKE))
    page.add_init_script("window.__answer = () => { throw { code: 'not_granted' } }")
    page.route("**/_blob/**", lambda r: r.fulfill(path=str(photos[0]), content_type="image/jpeg"))
    welcome(page, server.url)
    pick_files(page, "Teile fotografieren", photos[:1])
    expect(page.get_by_text("Trag die Angaben von Hand ein.")).to_be_visible()
    add(page, "Hemd")
    expect(page.get_by_text("1 Teil an einem Standort")).to_be_visible()

    # Der Foto-Umzug geht dann von Hand
    tab(page, "Umziehen")
    pick_files(page, "Das nehme ich alles mit", photos[:1])
    expect(page.get_by_text("Tipp die Teile vom Foto selbst an.")).to_be_visible()
    d = page.get_by_role("dialog")
    d.get_by_role("button", name="Hemd").click()
    d.get_by_label("Wohin?").select_option(label="Elternhaus")
    d.get_by_role("button", name="1 Teil verschieben").click()
    expect(page.locator("#toast")).to_contain_text("nach Elternhaus verschoben")


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_desktop(browser, server, photos, scheme):
    ctx = browser.new_context(viewport={"width": 1280, "height": 860}, color_scheme=scheme)
    ctx.set_default_timeout(6000)
    page = ctx.new_page()
    welcome(page, server.url)
    fill_wardrobe(page, photos)
    no_overflow(page)
    shot(page, f"desktop-{scheme}")
    tab(page, "Sport")
    shot(page, f"desktop-hockey-{scheme}")
    ctx.close()


def test_avatar_front_page(page, tmp_path):
    from server.db import Store
    store = Store(tmp_path / "data")
    wardrobe = [("hemd", "Weißes Hemd", "Oberteil", "Weiß", "Business", "a"), ("stoff", "Graue Stoffhose", "Hose", "Grau", "Business", "a"),
                ("loafer", "Braune Loafer", "Schuhe", "Braun", "Business", "a"), ("blazer", "Blauer Blazer", "Jacke", "Blau", "Business", "a"),
                ("shirt", "Rotes T-Shirt", "Oberteil", "Rot", "Casual", "a"), ("shirt2", "Grünes T-Shirt", "Oberteil", "Grün", "Casual", "a"),
                ("jeans", "Jeans", "Hose", "Blau", "Casual", "a"), ("sneaker", "Weiße Sneaker", "Schuhe", "Weiß", "Casual", "a"),
                ("band", "Vintage Bandshirt", "Oberteil", "Schwarz", "Stylisch", "a"), ("weit", "Weite Hose", "Hose", "Beige", "Stylisch", "a"),
                ("bag", "Stofftasche", "Accessoire", "Bunt", "Stylisch", "a"), ("lauf", "Laufshirt", "Sportkleidung", "Gelb", "Sport", "b")]
    store.commit([{"type": "set", "collection": "locations", "id": i, "data": {"name": n, "order": o}} for o, (i, n) in enumerate([("a", "Wohnung"), ("b", "Elternhaus")])]
                 + [{"type": "set", "collection": "items", "id": i, "data": {"name": n, "category": c, "color": f, "styles": [st], "locationId": l, "createdAt": 1}}
                    for i, n, c, f, st, l in wardrobe])
    s = Server(tmp_path / "data")
    page.goto(s.url)
    # Nur Styles, für die am Standort etwas liegt
    hint = lambda name: page.get_by_role("group", name="Vorschlag für").get_by_role("button", name=name, exact=True)
    expect(hint("Casual")).to_be_enabled()
    expect(hint("Sport")).to_be_disabled()
    expect(page.locator(".slide")).to_have_count(1)
    expect(page.locator("#mini svg")).to_be_visible()
    expect(page.get_by_text("In Wohnung hast du dafür noch nichts. Woanders liegt 1 Teil dafür.")).to_be_visible()
    for w in (360, 390):
        page.set_viewport_size({"width": w, "height": 740})
        no_overflow(page)
        assert page.evaluate("[...document.querySelectorAll('.slide h1')].every(h => h.scrollWidth <= h.clientWidth)")
    page.set_viewport_size({"width": 390, "height": 844})
    if SHOTS:
        shot(page, "sheet-start-0")

    # Vorschläge: noch mal tippen zeigt den nächsten
    worn = page.locator(".caption p")
    hint("Casual").click()
    before = worn.inner_text()
    hint("Casual").click()
    expect(worn).not_to_have_text(before)
    hint("Business").click()
    expect(worn).to_contain_text("Graue Stoffhose")
    expect(hint("Business")).to_have_attribute("aria-pressed", "true")

    # Einzelnes Teil wechseln, Standort beachten, Avatar ändern
    page.get_by_role("button", name="Unten: weiter").click()
    expect(page.locator(".worn").nth(3)).not_to_have_text("Graue Stoffhose")
    pants = page.locator(".worn").nth(3).inner_text()
    page.get_by_role("button", name="Avatar ändern").click()
    page.get_by_role("button", name="Locken").click()
    page.get_by_role("button", name="Rund").click()
    shot(page, "sheet-avatar")
    page.get_by_role("button", name="Fertig").click()
    page.wait_for_timeout(1000)
    saved = store.all()["settings"]
    assert saved["avatar"]["hair"] == "Locken" and saved["look"]["slots"]["top"] == "hemd"
    page.reload()
    expect(page.locator(".worn").nth(3)).to_have_text(pants)
    shot(page, "start-ganz")
    page.get_by_label("Du bist in").select_option(label="Elternhaus")
    expect(page.locator(".worn").nth(2)).to_have_text("Laufshirt")   # zieht an, was hier liegt
    expect(hint("Sport")).to_be_enabled()
    expect(hint("Casual")).to_be_disabled()

    page.get_by_label("Du bist in").select_option(label="Wohnung")
    expect(page.locator(".worn").nth(3)).to_have_text(pants)          # alter Look ist wieder da
    page.get_by_label("Du bist in").select_option(label="Elternhaus")

    # Heute tragen: einmal, nicht doppelt
    page.locator("#stylen").get_by_role("button", name="Das trage ich heute").click()
    expect(page.locator("#toast")).to_contain_text("eingetragen")
    page.locator("#stylen").get_by_role("button", name="Das trage ich heute").click()
    expect(page.locator("#toast")).to_contain_text("schon im Tagebuch")
    tab(page, "Outfits")
    expect(page.get_by_text("1 Outfit festgehalten")).to_be_visible()
    expect(page.locator("#mini svg")).to_be_visible()
    page.locator("#mini").click()
    expect(page.locator(".slide h1").first).to_be_visible()
    if SHOTS:
        page.get_by_label("Du bist in").select_option(label="Wohnung")
        page.evaluate("scrollTo(0, 0)")
        page.set_viewport_size({"width": 1280, "height": 800})
        shot(page, "sheet-start-desktop")
    s.stop()


def test_location_picks_the_wardrobe(browser, tmp_path):
    from server.db import Store
    store = Store(tmp_path / "data")
    store.commit([{"type": "set", "collection": "locations", "id": i, "data": {"name": n, "order": o}} for o, (i, n) in enumerate([("a", "Wohnung"), ("b", "Elternhaus")])]
                 + [{"type": "set", "collection": "items", "id": i, "data": {"name": n, "category": "Oberteil", "color": "Rot", "styles": [st], "locationId": l}}
                    for i, n, st, l in [("x", "T-Shirt", "Casual", "a"), ("y", "Hemd", "Business", "b")]])
    s = Server(tmp_path / "data")
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, geolocation={"latitude": 49.0069, "longitude": 8.4037}, permissions=["geolocation"])
    ctx.set_default_timeout(6000)
    page = ctx.new_page()
    page.goto(s.url)
    place, heads = page.get_by_label("Du bist in"), page.get_by_role("group", name="Vorschlag für").locator("button:enabled")
    expect(heads).to_have_text(["Casual"])

    # Beide Orte einmal zuordnen
    page.get_by_role("button", name="Standort erkennen").click()
    page.get_by_role("dialog").get_by_role("button", name="Wohnung").click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    ctx.set_geolocation({"latitude": 52.52, "longitude": 13.405})
    page.wait_for_timeout(200)
    page.reload()
    expect(place).to_have_value("a")   # unbekannter Ort: nichts ändern, nicht nachfragen
    expect(page.get_by_role("dialog")).to_have_count(0)
    page.get_by_role("button", name="Standort erkennen").click()
    page.get_by_role("dialog").get_by_role("button", name="Elternhaus").click()
    expect(heads).to_have_text(["Business"])
    assert store.all()["locations"]["b"] == {"name": "Elternhaus", "order": 1, "lat": 52.52, "lng": 13.405}

    # Zurück in der Nähe des ersten Orts: beim Öffnen von selbst erkannt
    ctx.set_geolocation({"latitude": 49.009, "longitude": 8.405})
    page.reload()
    expect(place).to_have_value("a")
    expect(heads).to_have_text(["Casual"])

    page.get_by_role("button", name="Einstellungen").click()
    page.get_by_role("button", name="Gespeicherte Positionen löschen").click()
    expect(page.locator("#toast")).to_contain_text("Positionen gelöscht")
    assert "lat" not in store.all()["locations"]["a"]
    page.get_by_role("button", name="Schließen").click()

    # Verweigert: verständliche Meldung, Auswahl von Hand bleibt
    ctx.clear_permissions()
    page.evaluate("() => { navigator.geolocation.getCurrentPosition = (ok, no) => no({ code: 1 }) }")
    page.get_by_role("button", name="Standort erkennen").click()
    expect(page.locator("#toast")).to_contain_text("darf deinen Standort nicht sehen")
    place.select_option("b")
    expect(heads).to_have_text(["Business"])
    ctx.close()
    s.stop()


def test_yolo_parts(page, server, photos, monkeypatch):
    """Oberfläche mit vorgegebenen Funden: ein Foto wird zu zwei Teilen, danach findet der Umzug sie wieder."""
    from server import detect
    part = lambda name, cat, color, box, **k: {"name": name, "category": cat, "color": color, "styles": ["Casual"], "hockeyType": "", "number": "", "confidence": .91, "box": box, **k}
    shirt, pants = part("Blaues T-Shirt", "Oberteil", "Blau", [.1, .1, .9, .5]), part("Schwarze Hose", "Hose", "Schwarz", [.2, .5, .8, .95])
    found = [shirt, pants]
    monkeypatch.setattr(detect, "enabled", lambda: True)
    monkeypatch.setattr(detect, "detect", lambda photo: found)
    monkeypatch.setattr("server.skin.enabled", lambda: False)
    welcome(page, server.url)
    pick_files(page, "Teile fotografieren", photos[:1])
    d = page.get_by_role("dialog")
    expect(d.get_by_text("2 Teile erkannt. Jetzt: Blaues T-Shirt.")).to_be_visible()
    expect(d.get_by_text("Teil 1 von 2")).to_be_visible()
    expect(d.get_by_label("Kategorie")).to_have_value("Oberteil")
    expect(d.locator(".big canvas")).to_be_visible()
    shot(page, "sheet-yolo")
    d.get_by_role("button", name="Speichern und weiter").click()
    expect(d.get_by_text("Teil 2 von 2")).to_be_visible()
    expect(d.get_by_label("Name")).to_have_value("Schwarze Hose")
    d.get_by_role("button", name="Speichern", exact=True).click()
    expect(page.get_by_text("2 Teile an einem Standort")).to_be_visible()
    # Jedes Teil hat seinen eigenen Ausschnitt, nicht das ganze Foto
    sizes = page.evaluate("Promise.all([...document.querySelectorAll('.folder img')].map(async i => { await i.decode(); return i.naturalWidth + 'x' + i.naturalHeight }))")
    assert len(set(sizes)) == 2

    found.append(part("Rote Schuhe", "Schuhe", "Rot", [.3, .9, .5, 1]))
    tab(page, "Umziehen")
    pick_files(page, "Das nehme ich alles mit", photos[:1])
    expect(d.get_by_text("2 Teile erkannt. Prüf kurz")).to_be_visible()
    expect(d.get_by_text("Nicht in deinem Schrank gefunden: Rote Schuhe")).to_be_visible()
    d.get_by_label("Wohin?").select_option(label="Elternhaus")
    d.get_by_role("button", name="2 Teile verschieben").click()
    expect(page.locator("#toast")).to_contain_text("nach Elternhaus verschoben")
    tab(page, "Outfits")
    page.get_by_role("button", name="Einstellungen").click()
    expect(d.get_by_label("Teile im Foto mit YOLO erkennen")).to_be_checked()


def test_amounts_and_lean_outfits(page, server, photos, tmp_path):
    """Gleiche Teile sind ein Eintrag mit Anzahl, Outfits ohne Foto zeigt der Avatar."""
    welcome(page, server.url)
    pick_files(page, "Teile fotografieren", photos[2:3])
    d = page.get_by_role("dialog")
    d.get_by_label("Anzahl gleicher Teile").fill("5")
    add(page, "Boxershorts", "Unterwäsche")
    expect(page.get_by_text("5 Teile an einem Standort")).to_be_visible()
    expect(folder(page, "Unterwäsche").locator(".tag")).to_have_text("Wohnung · 5×")
    page.keyboard.press("Escape")
    expect(page.locator(".folder-open")).to_have_count(0)

    # Drei von fünf einpacken, das Teil steht danach an beiden Orten
    tab(page, "Umziehen")
    page.get_by_role("button", name="Boxershorts").click()
    page.get_by_label("Wohin?").select_option(label="Elternhaus")
    page.locator(".amount input").fill("3")
    shot(page, "umziehen-anzahl")
    page.get_by_role("button", name="3 Teile verschieben").click()
    expect(page.locator("#toast")).to_contain_text("3 Teile nach Elternhaus")
    expect(page.get_by_text("Wohnung 2×, Elternhaus 3×").or_(page.get_by_text("Elternhaus 3×, Wohnung 2×"))).to_be_visible()
    no_overflow(page)
    tab(page, "Schrank")
    page.get_by_label("Standort", exact=True).select_option(label="Elternhaus")
    expect(page.locator(".folder .where")).to_have_text("3 Teile")
    page.get_by_label("Standort", exact=True).select_option(label="Alle Standorte")
    expect(folder(page, "Unterwäsche").locator(".tag")).to_have_text("Elternhaus 3×, Wohnung 2×")
    assert len(list((tmp_path / "data/photos").iterdir())) == 1

    # Aus dem Detail eins zurück, dann beides rückgängig
    page.locator(".tile").first.click()
    d.last.get_by_label("Von wo?").select_option(label="Elternhaus (3×)")
    d.last.get_by_label("Wie viele?").fill("1")
    shot(page, "sheet-anzahl")
    d.last.get_by_role("button", name="Nach Wohnung").click()
    expect(page.locator(".tag")).to_have_text("Wohnung 3×, Elternhaus 2×")
    page.keyboard.press("Escape")
    expect(page.locator(".folder-open")).to_have_count(0)
    tab(page, "Umziehen")
    page.get_by_role("button", name="Rückgängig").click()
    expect(page.locator(".list b", has_text="nach")).to_have_count(1)
    page.get_by_role("button", name="Rückgängig").click()
    expect(page.get_by_text("Noch keine.")).to_be_visible()
    tab(page, "Schrank")
    expect(folder(page, "Unterwäsche").locator(".tag")).to_have_text("Wohnung · 5×")
    page.keyboard.press("Escape")
    expect(page.locator(".folder-open")).to_have_count(0)

    # Outfit fotografieren, nur die Teile behalten
    tab(page, "Outfits")
    pick_files(page, "Outfit fotografieren", photos[:1])
    d.get_by_label("Foto behalten").uncheck()
    d.get_by_role("button", name="Speichern").click()
    expect(page.locator("#toast")).to_contain_text("Wähl mindestens ein Teil")
    d.get_by_role("button", name="Boxershorts").click()
    shot(page, "sheet-outfit-avatar")
    d.get_by_role("button", name="Speichern").click()
    expect(page.locator(".day svg.avatar")).to_be_visible()
    shot(page, "outfits-avatar")
    assert len(list((tmp_path / "data/photos").iterdir())) == 1

    # Foto nachträglich weglassen löscht die Datei
    pick_files(page, "Outfit fotografieren", photos[1:2])
    d.get_by_label("Foto behalten").check()
    d.get_by_role("button", name="Boxershorts").click()
    d.get_by_role("button", name="Speichern").click()
    expect(page.locator(".day img")).to_be_visible()
    assert len(list((tmp_path / "data/photos").iterdir())) == 2
    page.locator(".day", has=page.locator("img")).click()
    d.get_by_label("Foto behalten").uncheck()
    d.get_by_role("button", name="Speichern").click()
    expect(page.locator(".day svg.avatar")).to_have_count(2)
    page.wait_for_timeout(200)
    assert len(list((tmp_path / "data/photos").iterdir())) == 1

    page.get_by_role("button", name="Einstellungen").click()
    expect(d.get_by_text("1 Foto:")).to_be_visible()
    d.get_by_role("button", name="Aufräumen").click()
    expect(page.locator("#toast")).to_contain_text("Schon alles schlank")
    shot(page, "sheet-speicher")


def test_recognise_and_learn(page, server, photos, monkeypatch):
    """Zwei gleichfarbige Shirts: Der Fingerabdruck entscheidet, und die Bestätigung wird gelernt."""
    from server import detect, match
    welcome(page, server.url)
    for name in ("Bandshirt", "Basicshirt"):
        page.get_by_role("button", name="Ohne Foto").click()
        page.get_by_role("dialog").get_by_label("Farbe").select_option("Schwarz")
        add(page, name, "Oberteil")
        expect(page.locator("#toast")).to_contain_text("1 Teil hinzugefügt")
        expect(page.get_by_role("dialog")).to_have_count(0)
    ids = page.evaluate("fetch('/api/data').then(r => r.json()).then(d => Object.fromEntries(Object.entries(d.items).map(([id, i]) => [i.name, id])))")
    scores, learned = {ids["Bandshirt"]: .82, ids["Basicshirt"]: .55}, []
    part = {"name": "Schwarzes T-Shirt", "category": "Oberteil", "color": "Schwarz", "styles": ["Casual"], "hockeyType": "", "number": "", "confidence": .9, "box": [.1, .1, .9, .9], "scores": scores}
    monkeypatch.setattr(detect, "enabled", lambda: True)
    monkeypatch.setattr(match, "enabled", lambda: True)
    monkeypatch.setattr(match, "match", lambda store, photo: {"token": "t", "parts": [part]})
    monkeypatch.setattr(match, "learn", lambda store, token, outfit, pairs: learned.append((token, pairs)) or 1)
    page.goto(server.url + "/#outfits")
    page.reload()
    d = page.get_by_role("dialog")
    pick_files(page, "Outfit fotografieren", photos[:1])
    expect(d.get_by_text("Vorschlag von YOLO")).to_be_visible()
    expect(d.locator(".pick [aria-pressed=true]")).to_contain_text("Bandshirt")
    d.get_by_role("button", name="Speichern").click()
    expect(page.get_by_text("1 Outfit festgehalten")).to_be_visible()
    assert learned == [("t", {0: ids["Bandshirt"]})]

    # Zu ähnlich: fragen statt raten. Deine Korrektur wird gelernt.
    scores[ids["Basicshirt"]] = .80
    pick_files(page, "Outfit fotografieren", photos[:1])
    expect(d.get_by_text("Nichts ist eindeutig")).to_be_visible()
    expect(d.get_by_text("Vielleicht dabei?")).to_have_count(2)
    d.get_by_role("button", name="Basicshirt").click()
    d.get_by_role("button", name="Speichern").click()
    expect(page.get_by_text("2 Outfits festgehalten")).to_be_visible()
    assert learned[1] == ("t", {0: ids["Basicshirt"]})


def test_running_shoes(page, server, tmp_path):
    """Laufschuhe erscheinen im Reiter Sport, ob am Namen erkannt oder ausgewählt."""
    from server.db import Store
    store = Store(tmp_path / "data")
    store.commit([{"type": "set", "collection": "locations", "id": i, "data": {"name": n, "order": o}} for o, (i, n) in enumerate([("a", "Wohnung"), ("b", "Elternhaus")])]
                 + [{"type": "set", "collection": "items", "id": "alt", "data": {"name": "Blaue Laufschuhe", "category": "Schuhe", "color": "Blau", "locationId": "b"}}])
    page.goto(server.url + "/#hockey")      # alter Link
    running = page.get_by_role("region", name="Laufen")
    expect(running.get_by_role("group", name="Laufset in Elternhaus").get_by_text("Es fehlen Sportoberteil und Sporthose")).to_be_visible()
    expect(page.get_by_role("region", name="Hockey").get_by_text("Leg deine Trikots")).to_be_visible()
    running.get_by_role("button", name="Ohne Foto").click()
    d = page.get_by_role("dialog")
    expect(d.get_by_role("combobox", name="Sport", exact=True)).to_have_value("Laufen: Laufschuhe")
    expect(d.get_by_label("Nummer")).to_be_hidden()
    add(page, "Pegasus")
    expect(running.get_by_role("button", name="Pegasus")).to_be_visible()
    no_overflow(page)
    shot(page, "sport")
    # Bewusst abgewählt bleibt abgewählt
    running.get_by_role("button", name="Blaue Laufschuhe").click()
    d.get_by_text("Bearbeiten", exact=True).click()
    d.get_by_role("combobox", name="Sport", exact=True).select_option("")
    d.get_by_role("button", name="Änderungen speichern").click()
    expect(running.get_by_role("group", name="Laufset in Wohnung").get_by_text("Es fehlen Sportoberteil und Sporthose")).to_be_visible()
    expect(running.get_by_role("button", name="Blaue Laufschuhe")).to_have_count(0)
    assert store.all()["items"]["alt"]["sport"] is None


def test_running_sets(page, server, tmp_path):
    """Spielset braucht beide Farben, Training und Laufen teilen sich Hose und Oberteil."""
    from server.db import Store
    store = Store(tmp_path / "data")
    def put(id, name, color="Blau", **k):
        store.commit([{"type": "set", "collection": "items", "id": id, "data": {"name": name, "category": "Sportkleidung", "color": color, "locationId": "a", **k}}])
    hockey = lambda t: {"hockey": {"type": t, "number": "", "kit": ""}}
    store.commit([{"type": "set", "collection": "locations", "id": i, "data": {"name": n, "order": o}} for o, (i, n) in enumerate([("a", "Wohnung"), ("b", "Elternhaus")])]
                 + [{"type": "set", "collection": "settings", "id": "hockey", "data": {"requiredTypes": ["Trikot", "Handschuhe"]}}])
    put("t1", "Trikot dunkel", "Schwarz", **hockey("Trikot"))
    put("s1", "Stutzen dunkel", "Schwarz", **hockey("Stutzen"))
    put("h", "Rock", "Schwarz", **hockey("Hose"))
    put("sh", "Asics", **hockey("Schuhe"))
    put("l", "Brooks", category="Schuhe", sport={"name": "Laufen", "type": "Laufschuhe"})
    page.goto(server.url + "/#sport")
    game, run = page.get_by_role("region", name="Hockey"), page.get_by_role("region", name="Laufen")
    expect(game.get_by_text("Es fehlen Trikot weiß und Stutzen weiß")).to_be_visible()
    expect(game.get_by_role("group", name="Trainingsset").get_by_text("Es fehlt Sport-T-Shirt")).to_be_visible()     # Trikot zählt nicht
    expect(run.get_by_text("Es fehlt Sportoberteil")).to_be_visible()
    # Am Handy steht Laufen ohne Scrollen auf dem ersten Bildschirm
    assert page.evaluate("document.querySelector('[aria-label=Laufen]').getBoundingClientRect().top") < 600
    put("t2", "Trikot hell", "Weiß", **hockey("Trikot"))
    put("s2", "Stutzen hell", "Weiß", **hockey("Stutzen"))
    put("o", "Funktionsshirt", category="Oberteil", styles=["Sport"])
    page.reload()
    for box, name in ((game, "Spielset"), (game, "Trainingsset"), (run, "Laufset")):
        expect(box.get_by_role("group", name=f"{name} in Wohnung").get_by_text("komplett")).to_be_visible()
    expect(page.get_by_text("Handschuhe")).to_have_count(0)
    no_overflow(page)
    shot(page, "sets")
    game.get_by_role("button", name="Ohne Foto").click()
    types = page.get_by_role("dialog").get_by_role("combobox", name="Sport", exact=True).locator("option").all_text_contents()
    assert "Hockey: Hallenschuhe" in types and "Hockey: Handschuhe" not in types


def test_shop_mode(page, server, photos, monkeypatch, tmp_path):
    welcome(page, server.url)
    pick_files(page, "Teile fotografieren", photos[:1])
    add(page, "Trikot", "Oberteil")
    expect(page.locator(".folder")).to_have_count(1)
    page.wait_for_timeout(300)      # Die Meldung vom Speichern soll den Hinweis unten nicht überschreiben
    mode = page.locator("#mode")
    expect(mode.get_by_role("button", name="Shop")).to_have_attribute("aria-pressed", "true")
    mode.get_by_role("button", name="Shop").click()
    expect(page.get_by_text("Noch keine Shop-Bilder")).to_be_visible()
    folder(page, "Oberteil").get_by_role("button", name="Trikot").click()
    d = page.get_by_role("dialog", name="Trikot")
    make = d.get_by_role("button", name="Shop-Bild erstellen")
    expect(make).to_be_hidden()
    d.get_by_text("Bearbeiten", exact=True).click()
    expect(make).to_be_disabled()
    expect(d.get_by_text("noch nicht eingerichtet")).to_be_visible()
    # Ein fertiges Bild lässt sich trotzdem einsetzen und wieder entfernen
    with page.expect_file_chooser() as fc:
        d.get_by_role("button", name="Eigenes Shop-Bild").click()
    fc.value.set_files(str(photos[3]))
    expect(d.locator(".big.shop img")).to_be_visible()
    d.get_by_role("button", name="Shop-Bild entfernen").click()
    expect(d.locator(".big.shop")).to_have_count(0)
    expect(d.locator(".big img")).to_be_visible()

    # Claude liefert ein SVG, der Browser macht daraus das Foto
    monkeypatch.setattr("server.shop.program", lambda: "claude")
    monkeypatch.setattr("server.shop._ask", lambda prompt, sent: f'Hier: <svg viewBox="0 0 800 1000"><circle cx="400" cy="500" r="300" fill="{"teal" if "wichtigste" in prompt else "navy"}"/></svg>')
    page.reload()
    first = page.locator(".folder img").first
    own = first.get_attribute("src")
    folder(page, "Oberteil").get_by_role("button", name="Trikot").click()
    d.get_by_text("Bearbeiten", exact=True).click()
    # Beim Zeichnen steht da, was gerade passiert, auch nach dem Schließen und Öffnen. Fehler bleiben stehen.
    from server import shop as drawer
    answer, go = drawer._ask, threading.Event()
    def slow(prompt, sent):
        drawer._now.update(step="draw", text=["<path/><rect/>"])
        go.wait(20)
        raise drawer.ShopError("Das Limit deines Claude-Abos ist gerade erreicht.")
    monkeypatch.setattr("server.shop._ask", slow)
    make.click()
    expect(d.get_by_text("Claude zeichnet, bisher 2 Formen")).to_be_visible()
    expect(d.get_by_role("button", name="Wird gezeichnet")).to_be_disabled()
    shot(page, "sheet-drawing")
    d.get_by_role("button", name="Schließen").click()
    page.locator(".folder-open").get_by_role("button", name="Trikot").click()
    d.get_by_text("Bearbeiten", exact=True).click()
    expect(d.get_by_text("Claude zeichnet, bisher 2 Formen")).to_be_visible()
    go.set()
    expect(d.get_by_role("alert")).to_contain_text("Limit")
    page.errors.clear()
    monkeypatch.setattr("server.shop._ask", answer)
    make.click()
    expect(d.locator(".big.shop img")).to_be_visible()
    shot(page, "sheet-shop")
    d.get_by_role("button", name="Schließen").click()
    page.locator(".folder-open").get_by_role("button", name="Schließen").click()
    expect(page.locator(".folder .pic.shop")).to_have_count(1)
    assert first.get_attribute("src") != own
    no_overflow(page)
    shot(page, "schrank-shop")
    mode.get_by_role("button", name="IRL").click()
    expect(page.locator(".folder .pic.shop")).to_have_count(0)
    assert first.get_attribute("src") == own
    page.reload()
    expect(mode.get_by_role("button", name="IRL")).to_have_attribute("aria-pressed", "true")
    assert first.get_attribute("src") == own

    # Outfit ohne Foto: IRL zeigt den Avatar, Shop das erstellte Bild, auch nach dem Speichern
    tab(page, "Outfits")
    page.get_by_role("button", name="Ohne Foto").click()
    o = page.get_by_role("dialog")
    o.get_by_role("button", name="Trikot").click()
    o.get_by_role("button", name="Speichern").click()
    page.locator(".day").click()
    o.get_by_role("button", name="Shop-Bild erstellen").click()
    expect(o.locator(".big.shop img")).to_be_visible()
    o.get_by_role("button", name="Speichern").click()
    expect(page.locator(".day .pic.shop")).to_have_count(1)
    mode.get_by_role("button", name="IRL").click()
    expect(page.locator(".day .avatar")).to_have_count(1)

    # Export und Import nehmen die Shop-Bilder mit
    page.get_by_role("button", name="Einstellungen").click()
    page.get_by_role("button", name="Export erstellen").click()
    expect(page.get_by_text("3 Fotos, ")).to_be_visible()
    with page.expect_download() as dl:
        page.get_by_role("button", name="Datei speichern").click()
    dl.value.save_as(tmp_path / "export.json")
    other = Server(tmp_path / "anders")
    page.goto(other.url)
    pick_files(page, "Export importieren", [tmp_path / "export.json"])
    tab(page, "Outfits")
    mode.get_by_role("button", name="Shop").click()
    expect(page.locator(".day .pic.shop")).to_have_count(1)
    page.goto("about:blank")
    other.stop()
    page.goto(server.url + "/#schrank")

    # Neues Foto: Das alte Shop-Bild passt nicht mehr und verschwindet
    folder(page, "Oberteil").get_by_role("button", name="Trikot").click()
    with page.expect_file_chooser() as fc:
        d.get_by_role("button", name="Foto ersetzen").click()
    fc.value.set_files(str(photos[3]))
    expect(page.get_by_text("Foto ersetzt")).to_be_visible()
    docs = page.evaluate("fetch('/api/data').then(r => r.json())")
    assert [i["shopId"] for i in docs["items"].values()] == [None]
    assert page.evaluate("fetch('/api/storage').then(r => r.json())")["photos"] == 2


def test_avatar_wears_the_drawn_garment(page, server, photos, monkeypatch):
    """Der Avatar zeichnet nach dem Schnitt aus dem Foto. Ungültige Angaben kommen nicht in die Zeichnung."""
    asked = []
    cut = {"main": "#123456", "sleeve": "lang", "side": '"/><script>', "collar": "#abcdef", "close": "",
           "bands": [{"c": "#aa1111", "h": .5, "c2": "#eeeeee", "m": "raute"}, {"c": "url(#x)", "h": .2}, {"c": "#11aa11", "h": .5}],
           "art": {"box": [100, 100, 400, 400], "size": [100, 200], "shapes": [{"c": "#fedcba", "d": "M100 100L400 100L400 400Z"}, {"c": "#fedcbb", "d": '"onload="alert(1)'}]}}
    monkeypatch.setattr("server.skin.enabled", lambda: True)
    monkeypatch.setattr("server.skin.pattern", lambda path, slot: asked.append(slot) or cut)
    welcome(page, server.url)
    pick_files(page, "Teile fotografieren", photos[:1])
    add(page, "Muster", "Oberteil")
    page.locator("a.brand").click()
    avatar = page.locator(".slide svg.avatar")
    expect(avatar.locator('[fill="#aa1111"]').first).to_be_attached()
    html = avatar.evaluate("e => e.innerHTML")
    assert "#fedcba" in html and "#abcdef" in html and "#11aa11" in html
    assert "script" not in html and "onload" not in html and "url(#x)" not in html and "#fedcbb" not in html
    page.reload()
    expect(avatar.locator('[fill="#aa1111"]').first).to_be_attached()
    assert asked == ["top"]     # einmal gerechnet, danach aus dem Browser


def test_avatar_follows_the_entered_color(page, server):
    """Die eingetragene Farbe gilt. Das Foto liefert nur die Nuance und die Streifen."""
    page.goto(server.url)
    look = lambda color, cut, name="Hemd": page.evaluate(
        "([color, cut, name]) => tailor({ name, category: 'Oberteil', color, styles: [] }, 'top', { Weiß: '#ffffff', Schwarz: '#1c1c1c', Blau: '#1f4fa8' }, cut)", [color, cut, name])
    tone = lambda color, main: [int(look(color, {"main": main})["main"][n:n + 2], 16) for n in (1, 3, 5)]
    assert min(tone("Weiß", "#9c9d9e")) > 240                       # graues Foto, weiß eingetragen
    assert max(tone("Schwarz", "#484c5c")) < 50
    r, g, b = tone("Blau", "#1d1e1f")
    assert b > r + 15 and b < 100                                   # dunkle Jeans bleibt dunkel, wird aber blau
    assert look("Blau", {"main": "#3f5a96"})["main"] == "#3f5a96"   # passt schon
    assert look("Bunt", {"main": "#2d2b29"})["main"] == "#2d2b29"
    stripes = {"c": "#b7b8b9", "c2": "#30406a", "gap": .05, "w": .3, "way": "längs"}
    white = look("Weiß", {"main": "#b7b8b9", "stripes": stripes})
    assert white["main"] > "#f0f0f0" and white["lines"]["down"]
    # Blau eingetragen, im Foto überwiegt Weiß: Die Streifen sind das Blaue
    blue = look("Blau", {"main": "#b7b8b9", "stripes": stripes})
    assert blue["main"] > "#f0f0f0" and blue["lines"]["c"][5:] > blue["lines"]["c"][1:3]
    assert look("Weiß", {"main": "#b7b8b9", "stripes": {**stripes, "c2": "url(#x)"}}).get("lines") is None
    # Ein langärmliges Shirt darf auch „T-Shirt“ heißen
    assert look("Weiß", {"sleeve": "lang"}, "Bretagne T-Shirt")["sleeve"] == "lang"
    assert look("Weiß", {"sleeve": "kurz"}, "Honda T-Shirt")["sleeve"] == "kurz"


def test_stage_word_is_typed(page, server):
    """Das Wort auf der Bühne wird gelöscht und neu geschrieben. Jedes passt zwischen die Scheinwerfer."""
    welcome(page, server.url)
    page.goto(server.url)
    word = page.locator(".slide .word")
    expect(word).to_have_text("Drip")
    expect(page.locator(".slide .light")).to_have_count(2)
    for text in ("Stylé", "Estiloso"):
        expect(word).to_have_text(text, timeout=9000)
        shot(page, "sheet-stage-" + text)
        for w in (360, 1280):
            page.set_viewport_size({"width": w, "height": 740})
            left, right, lamp, lamp2 = page.evaluate("""() => { const b = document.querySelector(".slide .word").getBoundingClientRect();
                return [b.left, b.right, ...[...document.querySelectorAll(".light")].map(l => l.getBoundingClientRect().left)]; }""")
            assert lamp < left and right < lamp2
            no_overflow(page)
    expect(page.get_by_role("heading", name="Drip")).to_be_visible()        # Vorlesen lassen bleibt ruhig
    page.emulate_media(reduced_motion="reduce")
    page.reload()
    page.wait_for_timeout(3000)
    expect(word).to_have_text("Drip")
