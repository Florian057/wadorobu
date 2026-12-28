#!/usr/bin/env python3
"""Startet Wado.

    python3 start.py          nur auf diesem Rechner
    python3 start.py --lan    auch fürs Handy im selben WLAN, mit Passwort
    python3 start.py --server Dauerbetrieb hinter Tailscale, mit Passwort (siehe windows/)
    python3 start.py --yolo   einmalig: Kleidungserkennung auf diesem Rechner einrichten
"""

import argparse
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV_PYTHON = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def ensure_dependencies() -> None:
    """Beim ersten Start: eigene Umgebung in .venv anlegen und darin weiterlaufen."""
    try:
        import anthropic, fastapi, PIL, uvicorn  # noqa: F401, E401
        return
    except ImportError:
        pass
    if Path(sys.prefix).resolve() == (ROOT / ".venv").resolve() or not VENV_PYTHON.exists():
        print("Richte Wado ein, das dauert nur beim ersten Mal …")
        if not VENV_PYTHON.exists():
            subprocess.check_call([sys.executable, "-m", "venv", str(ROOT / ".venv")])
        subprocess.check_call(
            [str(VENV_PYTHON), "-m", "pip", "install", "-q", "-r", str(ROOT / "requirements.txt")]
        )
    sys.exit(subprocess.call([str(VENV_PYTHON), str(ROOT / "start.py"), *sys.argv[1:]]))


def setup_yolo() -> None:
    print("Richte die YOLO-Erkennung ein. Das lädt einmalig einige hundert MB …", flush=True)
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "-r", str(ROOT / "requirements-yolo.txt")])
    from server import detect, match

    detect.download()
    match.download()


def load_env() -> None:
    path = ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text("utf-8").splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and not key.startswith("#") and value.strip():
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def vault_dir(data_dir: Path) -> Path | None:
    wanted = os.environ.get("WADO_VAULT", "")
    if wanted.lower() == "aus":
        return None
    if wanted:
        return Path(wanted).expanduser().resolve()
    vault, old = data_dir.resolve() / "wado-vault", data_dir.resolve() / "wadorobu-vault"      # früherer Name der App
    if old.exists() and not vault.exists():
        old.rename(vault)
    return vault


def lan_password(data_dir: Path) -> str:
    if os.environ.get("WADO_PASSWORD"):
        return os.environ["WADO_PASSWORD"]
    path = data_dir / "password.txt"
    if not path.exists():
        data_dir.mkdir(parents=True, exist_ok=True)
        path.touch(mode=0o600)
        path.write_text(secrets.token_hex(5))
    return path.read_text().strip()


def lan_address() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))  # sendet nichts, wählt nur die Netzwerkkarte
            return s.getsockname()[0]
        except OSError:
            return socket.gethostname()


def tailscale_address() -> str | None:
    """Name dieses Rechners im eigenen Tailscale-Netz, zum Beispiel pc.tail1234.ts.net."""
    program = shutil.which("tailscale") or shutil.which("tailscale", path=r"C:\Program Files\Tailscale")
    if not program:
        return None
    try:
        out = subprocess.run([program, "status", "--json"], capture_output=True, timeout=10,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        return (json.loads(out).get("Self") or {}).get("DNSName", "").rstrip(".") or None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def main() -> None:
    parser = argparse.ArgumentParser(description="Wado, dein digitaler Kleiderschrank")
    parser.add_argument("--lan", action="store_true", help="im WLAN erreichbar, mit Passwort")
    parser.add_argument("--server", action="store_true", help="Dauerbetrieb: mit Passwort, von außen nur über Tailscale erreichbar")
    parser.add_argument("--port", type=int, default=8420)
    parser.add_argument("--data", type=Path, default=ROOT / "data", help="Ordner für Daten und Fotos")
    parser.add_argument("--yolo", action="store_true", help="YOLO-Kleidungserkennung einrichten und starten")
    parser.add_argument("--setup", action="store_true", help="nur einrichten, nicht starten")
    parser.add_argument("--log", type=Path, help="Meldungen in diese Datei schreiben statt ins Fenster")
    args = parser.parse_args()
    if args.lan and args.server:
        parser.error("--lan und --server schließen sich aus.")

    ensure_dependencies()
    load_env()
    sys.path.insert(0, str(ROOT))
    if args.yolo:
        setup_yolo()
    if args.setup:
        return
    if args.log:
        args.log.parent.mkdir(parents=True, exist_ok=True)
        sys.stdout = sys.stderr = open(args.log, "w", encoding="utf-8", buffering=1)
    import uvicorn
    from server import analyze, detect, match, shop
    from server.main import create_app

    password = lan_password(args.data) if args.lan or args.server else None
    print(f"\n  Auf diesem Rechner:  http://localhost:{args.port}")
    if args.server:
        # Der Server hört nur auf diesen Rechner. `tailscale serve` reicht ihn verschlüsselt an die eigenen Geräte weiter.
        name = tailscale_address()
        print(f"  Über Tailscale:      {f'https://{name}' if name else 'Tailscale läuft nicht'}")
        print(f"  Passwort:            steht in {args.data / 'password.txt'}")
    elif password:
        print(f"  Am Handy im WLAN:    http://{lan_address()}:{args.port}")
        print(f"  Passwort:            {password}")
    vault = vault_dir(args.data)
    print(f"  Obsidian-Vault:      {vault or 'aus'}")
    print(f"  YOLO-Erkennung:      {'an, auf diesem Rechner' if detect.enabled() else 'aus, einrichten mit: python3 start.py --yolo'}")
    if detect.enabled():
        print(f"  Wiedererkennen:      {'an' if match.enabled() else 'aus, nachrüsten mit: python3 start.py --yolo'}")
    print(f"  Claude-Erkennung:    {'an (kostet pro Foto)' if analyze.enabled() else 'aus'}")
    print(f"  Shop-Bilder:         {'an, Claude zeichnet über dein Abo' if shop.enabled() else 'aus, dafür fehlt Claude Code'}")
    print("  Beenden mit Strg+C\n", flush=True)
    uvicorn.run(
        create_app(args.data, password, vault),
        host="0.0.0.0" if args.lan else "127.0.0.1",
        port=args.port,
        log_level="warning",
    )


if __name__ == "__main__":
    main()
