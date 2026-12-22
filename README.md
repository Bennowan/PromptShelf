# PromptShelf

Lokale Bibliothek für AI-Prompts, Parameter und Notizen — **komplett neu überarbeitet in v2**.

Keine Anmeldung, kein API-Key, kein Internet nötig. Die Daten bleiben lokal in deinem Repo-Ordner.

## Starten

Voraussetzung: Python 3.10+ (keine Third-Party-Abhängigkeiten).

```bash
python3 main.py
# öffnet http://127.0.0.1:8765/ im Browser
```

Optionen: `python3 main.py --port 9000 --no-browser`

## Was ist neu in v2

- **Neues Design:** Hell-/Dunkelmodus, responsive (Desktop + Handy), Karten-Ansicht, Tag-Filter, Statistiken
- **Suche über alles:** Titel, Prompt, Notizen, Tags, Modell — plus Sortierung
- **Favoriten, Duplizieren, Kopieren** (positiv + negativ), Import/Export als JSON
- **Editor mit Tag-Chips** statt Freitext, Parameter (Steps, Sampler, CFG, Seed, Größe) werden endlich korrekt gespeichert
- **Sammlungen anlegen** ohne externen Modellordner; Modellordner-Scan bleibt optional
- **Kompatibel zu v1:** Bestehende `model_sessions/*.json` (auch mit `positive_prompt`) und `tags.json` werden weiterhin gelesen.

## Datenformat

```text
model_sessions/<Sammlung>/<Zeitstempel>.json
tags.json
config.json        # lokal, wird nicht eingecheckt
```

## Entwicklung

```bash
python3 -m unittest discover -s tests
```

## Architektur

- `promptshelf/store.py` — Datenlogik (CRUD, Suche, Tags, Import/Export)
- `promptshelf/server.py` — HTTP-API + Statics (nur Standardbibliothek)
- `promptshelf/static/` — UI (HTML/CSS/JS, keine CDN, offline)

> v1 war eine PyQt5-Anwendung mit 800 Zeilen in einer Datei. Der kaputte Farb-Plugin-Mechanismus wurde durch eingebaute Themes ersetzt.
