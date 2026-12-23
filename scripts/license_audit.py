"""LIC-01: audit delle licenze di DeliR, ripetibile.

Inventaria ogni componente di simulazione e discovery (versione e commit in uso)
e tutte le dipendenze, anche transitive, degli ambienti di DeliR:

- ``backend`` e ``backend-dev``: il lock del backend (``uv.lock``), separando
  quello che va nel prodotto dagli strumenti di sviluppo;
- ``runner``: il venv del runner Prosimos (``ops/prosimos/runner/requirements.txt``,
  Python 3.12), risolto come lo risolve la build dell'immagine;
- ``ricerca:<env>``: gli ambienti della discovery di ricerca
  (``tests/simulation/benchmark/g3b/setup_envs.sh``), mai importati dal prodotto;
- ``frontend`` e ``frontend-dev``, ``e2e-dev``: i lock npm.

Per ogni pacchetto: licenza (dalla metadata di PyPI o del lock npm; se manca,
dal file di licenza dentro la distribuzione), compatibilita' con un prodotto
commerciale a codice chiuso e strada. Il risultato va in
``docs/vpt/lic-01/inventory.json`` (completo) e ``docs/vpt/lic-01/REPORT.md``
(da rileggere). Non e' un parere legale: e' l'inventario su cui decidere.

Le risposte di PyPI e le distribuzioni lette si tengono in cache
(``DELIR_LICENSE_CACHE``, default ``~/.cache/delir-license-audit``): un secondo
giro non riscarica nulla. I repository dei componenti di ricerca si leggono
dalla cache dei dataset (``scripts/fetch_datasets.py fetch <id>``); quelli
assenti si dicono "non verificati", non si indovinano.

Uso:
    uv run python scripts/fetch_datasets.py fetch prosimos simod prosit   # facoltativo
    uv run python scripts/license_audit.py
    uv run python scripts/license_audit.py --exclude-newer 2026-12-16    # runner come a quella data
"""

from __future__ import annotations

import argparse
import http.client
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from datetime import date

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import fetch_datasets  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "docs" / "vpt" / "lic-01"
RUNNER_REQUIREMENTS = ROOT / "ops" / "prosimos" / "runner" / "requirements.txt"
RESEARCH_SETUP = ROOT / "tests" / "simulation" / "benchmark" / "g3b" / "setup_envs.sh"
NPM_LOCKS = {
    "frontend": ROOT / "frontend" / "package-lock.json",
    "e2e": ROOT / "package-lock.json",
}
PYPI = "https://pypi.org/pypi/{name}/{version}/json"

# --------------------------------------------------------------------------- #
# Licenze: famiglia, categoria, compatibilita'
# --------------------------------------------------------------------------- #

# Dalla meno alla piu' restrittiva per un prodotto commerciale chiuso.
CATEGORIES = (
    "permissiva",
    "copyleft debole",
    "da verificare",
    "copyleft forte",
    "copyleft di rete",
    "nessuna licenza",
)
_RANK = {name: i for i, name in enumerate(CATEGORIES)}

# (espressione, id, categoria). L'ordine conta: AGPL prima di LGPL prima di GPL,
# 0BSD prima di BSD. Vale sia per i nomi brevi sia per il testo di un file LICENSE.
_PATTERNS: tuple[tuple[str, str, str], ...] = (
    (r"\bAGPL|Affero General Public", "AGPL-3.0", "copyleft di rete"),
    (r"\bLGPL|Lesser General Public|Library General Public", "LGPL", "copyleft debole"),
    (r"\bGPL|General Public License", "GPL", "copyleft forte"),
    (r"\bMPL\b|MPL-|Mozilla Public", "MPL-2.0", "copyleft debole"),
    (r"\bEPL\b|EPL-|Eclipse Public", "EPL", "copyleft debole"),
    (r"\bCDDL|Common Development and Distribution", "CDDL", "copyleft debole"),
    (r"\bArtistic", "Artistic-2.0", "copyleft debole"),
    (r"\bApache|Apache Software License", "Apache-2.0", "permissiva"),
    (r"\b0BSD\b", "0BSD", "permissiva"),
    (r"\bMIT-0\b", "MIT-0", "permissiva"),
    (r"\bMIT\b|Permission is hereby granted, free of charge", "MIT", "permissiva"),
    (r"\bBSD|Redistribution and use in source and binary forms", "BSD", "permissiva"),
    (
        r"\bISC\b|Permission to use, copy, modify, and(/or)? distribute",
        "ISC",
        "permissiva",
    ),
    (r"\bPSF|Python Software Foundation|Python-2\.0", "PSF-2.0", "permissiva"),
    (r"Unlicense|free and unencumbered software", "Unlicense", "permissiva"),
    (r"\bBSL-1\.0|Boost Software License", "BSL-1.0", "permissiva"),
    (r"\bOFL|Open Font License|\bSIL\b", "OFL-1.1", "permissiva"),
    (r"\bCC0|CC0-1\.0|Public Domain Dedication", "CC0-1.0", "permissiva"),
    (r"\bCC-BY-4|Creative Commons Attribution 4", "CC-BY-4.0", "permissiva"),
    (r"BlueOak", "BlueOak-1.0.0", "permissiva"),
    (r"\bZlib\b|zlib License", "Zlib", "permissiva"),
    (r"\bHPND|Historical Permission Notice", "HPND", "permissiva"),
    (r"Public Domain", "Public-Domain", "permissiva"),
    (r"\bWTFPL", "WTFPL", "permissiva"),
)
_COMPILED = tuple(
    (re.compile(p, re.IGNORECASE), spdx, cat) for p, spdx, cat in _PATTERNS
)

# Nomi delle classifier di PyPI che non contengono il nome breve.
_CLASSIFIER_PREFIX = "License :: "

COMPATIBILITY = {
    "permissiva": "si'",
    "copyleft debole": "si', a condizioni",
    "da verificare": "da verificare",
    "copyleft forte": "no nel prodotto distribuito",
    "copyleft di rete": "no",
    "nessuna licenza": "no",
}
OBLIGATION = {
    "permissiva": "conservare l'avviso di copyright e il testo della licenza (NOTICE)",
    "copyleft debole": "usarla senza modificarla; le modifiche ai suoi file vanno pubblicate; per LGPL la libreria deve restare sostituibile",
    "da verificare": "leggere la licenza nella distribuzione prima di decidere",
    "copyleft forte": "chi riceve il binario riceve il sorgente dell'intera opera derivata: ammessa solo come strumento di sviluppo o di ricerca",
    "copyleft di rete": "anche offerta come servizio obbliga a pubblicare il sorgente dell'opera: ammessa solo fuori dal prodotto",
    "nessuna licenza": "senza licenza il titolare non concede alcun permesso d'uso, copia o distribuzione",
}

# Strade scritte a mano per i pacchetti del prodotto che non sono permissivi.
# Chiave: nome normalizzato. Un problema nel prodotto senza una voce qui finisce
# nel report come "strada da decidere".
PATHS: dict[str, str] = {
    "prosimos": (
        "sostituzione: ENG-02, motore sull'IR dietro ENG-01 (candidati con licenza MIT nel manifest: "
        "SimPy, salabim) o implementazione indipendente; finche' non c'e', Prosimos resta solo per l'MVP "
        "e i test con le aziende, senza consegnare l'immagine del runner a terzi"
    ),
    "pylint": (
        "rimozione: la tira dentro Prosimos (dipendenza dichiarata, non usata dal runner a runtime); "
        "sparisce con la sostituzione di Prosimos, oppure si installa Prosimos senza dipendenze e con le sole necessarie"
    ),
    "astroid": "come pylint: dipendenza di pylint, esce con lei",
    "psycopg": "tenere senza modifiche: driver Postgres usato come libreria (LGPL-3.0)",
    "psycopg-binary": "tenere senza modifiche: binari del driver Postgres (LGPL-3.0)",
    "psycopg-pool": "tenere senza modifiche: pool del driver Postgres (LGPL-3.0)",
}


# Le immagini dei servizi nei compose: la licenza del software che contengono,
# letta a mano (la metadata delle immagini non la dichiara in modo affidabile).
# Le immagini costruite da DeliR (``delir*``) si coprono con gli ambienti sopra.
IMAGES: dict[str, tuple[str, str, str, str]] = {
    "neo4j": (
        "GPL-3.0",
        "copyleft forte",
        "si', come servizio separato non modificato",
        "servizio separato e non modificato, raggiunto in rete: in SaaS nessun obbligo; consegnato al cliente "
        "va accompagnato dal sorgente o dall'offerta del sorgente; alternativa: Neo4j Enterprise con licenza commerciale",
    ),
    "pgvector/pgvector": ("PostgreSQL", "permissiva", "si'", "tenere"),
    "ghcr.io/docling-project/docling-serve-cpu": ("MIT", "permissiva", "si'", "tenere"),
}
COMPOSE_FILES = ("ops/docker-compose*.yml", "docker-compose*.yml")


def compose_images(root: Path) -> list[tuple[str, str, list[str]]]:
    """Le immagini di terzi nei compose: (nome, tag, file che le usano)."""
    found: dict[tuple[str, str], set[str]] = {}
    for pattern in COMPOSE_FILES:
        for path in sorted(root.glob(pattern)):
            for image in re.findall(
                r"^\s+image:\s*(\S+)", path.read_text(), flags=re.MULTILINE
            ):
                image = re.sub(
                    r"\$\{[^}:]+:-([^}]*)\}", r"\1", image
                )  # ${VAR:-default} -> default
                image = image.split("@")[0]  # l'impronta non dice la versione
                name, _, tag = (
                    image.rpartition(":")
                    if ":" in image.split("/")[-1]
                    else (image, "", "latest")
                )
                if name.split("/")[-1].startswith("delir") or name.startswith("$"):
                    continue
                found.setdefault((name, tag), set()).add(str(path.relative_to(root)))
    return [(name, tag, sorted(files)) for (name, tag), files in sorted(found.items())]


@dataclass(frozen=True)
class License:
    spdx: str
    category: str
    source: str
    read: bool = True  # False: la licenza non e' stata letta (rete, download)


UNKNOWN = License(
    "sconosciuta",
    "da verificare",
    "nessuna metadata e nessun file di licenza leggibile",
)


# Di un testo di licenza decide l'intestazione: la GPL-2.0 cita la LGPL nel
# preambolo, la GPL-3.0 cita la AGPL nella sezione 13. Si guarda prima il
# titolo, poi, se non dice nulla, un tratto piu' lungo dell'inizio.
TITLE_CHARS = 200
HEAD_CHARS = 800


def family(text: str) -> tuple[str, str] | None:
    """La famiglia di licenza (id, categoria) di un nome breve o dell'inizio del testo di un file LICENSE."""
    collapsed = " ".join(text[: HEAD_CHARS * 2].split())
    for head in (collapsed[:TITLE_CHARS], collapsed[:HEAD_CHARS]):
        for pattern, spdx, category in _COMPILED:
            if pattern.search(head):
                return spdx, category
    return None


_TOKEN = re.compile(r"\(|\)|\bAND\b|\bOR\b|\bWITH\b|[^()\s]+", flags=re.IGNORECASE)


def classify_expression(expression: str) -> tuple[str, str] | None:
    """Un'espressione SPDX con parentesi, AND che lega piu' di OR.

    Con OR vale la piu' permissiva, con AND la piu' restrittiva; ``X WITH
    eccezione`` vale come X. Un termine che non si riconosce rende sconosciuta
    l'espressione: None.
    """
    tokens = [
        t.upper() if t.upper() in {"AND", "OR", "WITH"} else t
        for t in _TOKEN.findall(expression)
    ]
    position = 0

    def peek() -> str | None:
        return tokens[position] if position < len(tokens) else None

    def take() -> str:
        nonlocal position
        position += 1
        return tokens[position - 1]

    def term() -> str | None:
        if peek() == "(":
            take()
            value = either()
            if peek() != ")":
                raise ValueError("parentesi non chiusa")
            take()
            return value
        words = []
        while peek() not in (None, "(", ")", "AND", "OR"):
            if take() == "WITH":  # l'eccezione non cambia la famiglia
                while peek() not in (None, "(", ")", "AND", "OR"):
                    take()
                break
            words.append(tokens[position - 1])
        if not words:
            raise ValueError("termine vuoto")
        hit = family(" ".join(words))
        return hit[1] if hit else None

    def combine(parts: list[str | None], pick) -> str | None:
        if any(part is None for part in parts):
            return None
        return pick(parts, key=_RANK.__getitem__)

    def both() -> str | None:
        parts = [term()]
        while peek() == "AND":
            take()
            parts.append(term())
        return combine(parts, max)

    def either() -> str | None:
        parts = [both()]
        while peek() == "OR":
            take()
            parts.append(both())
        return combine(parts, min)

    try:
        category = either()
    except ValueError:
        return None
    if category is None or position != len(tokens):
        return None
    return expression.strip(), category


def license_from_metadata(info: dict) -> License | None:
    """La licenza dalla metadata di PyPI: espressione SPDX, poi classifier, poi il campo libero."""
    expression = (info.get("license_expression") or "").strip()
    if expression and (hit := classify_expression(expression)):
        return License(hit[0], hit[1], "PyPI License-Expression")
    classifiers = [
        c[len(_CLASSIFIER_PREFIX) :]
        for c in info.get("classifiers") or []
        if c.startswith(_CLASSIFIER_PREFIX)
    ]
    found = [hit for c in classifiers if (hit := family(c))]
    if found:
        spdx, category = min(found, key=lambda item: _RANK[item[1]])
        return License(spdx, category, "PyPI classifier")
    free = (info.get("license") or "").strip()
    if free and free.upper() not in {"UNKNOWN", "NONE"}:
        first = free.splitlines()[0][:120]
        if hit := (classify_expression(first) if len(free) < 120 else None) or family(
            free
        ):
            return License(hit[0], hit[1], f"PyPI License: {first}")
    return None


_LICENSE_FILE = re.compile(r"(^|/)(LICEN[CS]E|COPYING|NOTICE)[^/]*$", re.IGNORECASE)


def license_from_files(files: dict[str, str], where: str) -> License | None:
    """La licenza dai file di licenza (nome -> testo) di una distribuzione o di un repository."""
    texts = {name: text for name, text in files.items() if _LICENSE_FILE.search(name)}
    found = [
        (name, hit) for name, text in sorted(texts.items()) if (hit := family(text))
    ]
    if found:
        name, (spdx, category) = max(found, key=lambda item: _RANK[item[1][1]])
        return License(spdx, category, f"{where}: {name}")
    return None


# --------------------------------------------------------------------------- #
# Ambienti Python
# --------------------------------------------------------------------------- #


def normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


@dataclass
class Package:
    name: str
    version: str
    env: str
    product: bool
    origin: str = "pypi"  # pypi | file | url | npm
    location: str = ""
    license: License = UNKNOWN
    compatibility: str = ""
    path: str = ""


def parse_requirements(text: str) -> list[tuple[str, str, str, str]]:
    """``(nome, versione, origine, posizione)`` dalle righe ``nome==versione`` o ``nome @ url``."""
    out: list[tuple[str, str, str, str]] = []
    for raw in text.splitlines():
        line = raw.split(" ;")[0].strip()
        if not line or line.startswith(("#", "-")):
            continue
        if " @ " in line:
            name, url = (part.strip() for part in line.split(" @ ", 1))
            origin = "file" if url.startswith("file:") else "url"
            filename = url.rsplit("/", 1)[-1]
            parts = filename.split("-")
            version = (
                parts[1] if filename.endswith(".whl") and len(parts) > 2 else filename
            )
            out.append((normalize(name), version, origin, url))
        elif "==" in line:
            name, version = line.split("==", 1)
            out.append((normalize(name.split("[")[0]), version.strip(), "pypi", ""))
    return out


def _run(cmd: list[str]) -> str:
    env = {**os.environ, "UV_NO_PROGRESS": "1"}
    return subprocess.run(
        cmd, cwd=ROOT, check=True, capture_output=True, text=True, env=env
    ).stdout


def backend_requirements(dev: bool) -> str:
    flag = "--only-dev" if dev else "--no-dev"
    return _run(["uv", "export", "--frozen", "--no-hashes", "--no-emit-project", flag])


def compile_requirements(
    lines: list[str], python: str, exclude_newer: str | None
) -> str:
    with tempfile.NamedTemporaryFile("w", suffix=".in", delete=False) as handle:
        handle.write("\n".join(lines) + "\n")
    cmd = [
        "uv", "pip", "compile", handle.name, "--quiet", "--no-header", "--no-annotate",
        "--python-version", python, "--python-platform", "x86_64-unknown-linux-gnu",
    ]  # fmt: skip
    if exclude_newer:
        cmd += ["--exclude-newer", exclude_newer]
    try:
        return _run(cmd)
    finally:
        os.unlink(handle.name)


def research_envs(script: str, cache: Path) -> dict[str, tuple[str, list[str]]]:
    """Gli ambienti di ``setup_envs.sh``: nome -> (python, requisiti), con ``$C/<id>`` risolto nella cache."""
    envs: dict[str, tuple[str, list[str]]] = {}
    for match in re.finditer(
        r"uv venv -q -p (\S+) \$E/(\w+) && VIRTUAL_ENV=\$E/\w+ uv pip install -q ([^;}]+)",
        script,
    ):
        python, name, args = match.groups()
        requirements = []
        for token in re.findall(r'"[^"]+"|\S+', args):
            token = token.strip('"')
            if token.startswith("$C/"):
                requirements.append(str(cache / token[3:]))
            else:
                requirements.append(token)
        envs[name] = (python, requirements)
    return envs


# --------------------------------------------------------------------------- #
# Lettura delle licenze (rete, con cache)
# --------------------------------------------------------------------------- #


class Lookup:
    def __init__(self, cache: Path, offline: bool = False) -> None:
        self.cache = cache
        self.offline = offline
        cache.mkdir(parents=True, exist_ok=True)

    def _get(self, url: str, key: str) -> bytes | None:
        path = self.cache / key
        if path.exists():
            return path.read_bytes()
        if self.offline:
            return None
        try:
            with urllib.request.urlopen(url, timeout=60) as response:  # noqa: S310 - URL di PyPI
                data = response.read()
        except OSError, ValueError, http.client.HTTPException:
            # Rete o risposta rotta: None, e chi chiama lo dice ("da verificare"), non "nessuna licenza".
            return None
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return data

    def pypi(self, name: str, version: str) -> dict | None:
        data = self._get(
            PYPI.format(name=name, version=version), f"pypi/{name}-{version}.json"
        )
        return json.loads(data) if data else None

    def distribution_files(self, meta: dict) -> dict[str, str] | None:
        """I file di licenza della distribuzione (wheel se c'e'), None se non si scarica."""
        urls = sorted(
            meta.get("urls") or [], key=lambda u: u.get("packagetype") != "bdist_wheel"
        )
        if not urls:
            return None
        url = urls[0]["url"]
        data = self._get(url, f"dist/{url.rsplit('/', 1)[-1]}")
        return _license_texts(data, url) if data else None

    def url_wheel(self, url: str) -> License:
        """Una dipendenza installata da URL (una wheel): la licenza dalla sua METADATA o dai suoi file."""
        data = (
            self._get(url, f"dist/{url.rsplit('/', 1)[-1]}")
            if url.endswith(".whl")
            else None
        )
        if not data:
            return License(
                "sconosciuta",
                "da verificare",
                f"installata da URL, non letta: {url}",
                read=False,
            )
        try:
            archive = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile:
            return License(
                "sconosciuta",
                "da verificare",
                f"installata da URL, non e' una wheel leggibile: {url}",
            )
        with archive:
            names = [n for n in archive.namelist() if n.endswith(".dist-info/METADATA")]
            metadata = (
                archive.read(names[0]).decode("utf-8", "replace") if names else ""
            )
        info: dict = {"classifiers": [], "license": ""}
        for line in metadata.split("\n\n", 1)[0].splitlines():
            key, _, value = line.partition(": ")
            if key == "Classifier":
                info["classifiers"].append(value)
            elif key in ("License", "License-Expression"):
                info[
                    {"License": "license", "License-Expression": "license_expression"}[
                        key
                    ]
                ] = value
        found = license_from_metadata(info) or license_from_files(
            _license_texts(data, url), "file nella wheel"
        )
        if found:
            return License(found.spdx, found.category, f"wheel da URL: {found.source}")
        return License(
            "sconosciuta",
            "da verificare",
            f"wheel da URL senza licenza leggibile: {url}",
        )

    def python(self, package: Package) -> License:
        if package.origin == "file":
            return repo_license(Path(package.location.removeprefix("file://")))
        if package.origin == "url":
            return self.url_wheel(package.location)
        meta = self.pypi(package.name, package.version)
        if meta is None:
            return License(
                "sconosciuta",
                "da verificare",
                "PyPI non raggiungibile o versione assente",
                read=False,
            )
        found = license_from_metadata(meta.get("info") or {})
        if found:
            return found
        files = self.distribution_files(meta)
        if files is None:
            return License(
                "sconosciuta",
                "da verificare",
                "nessuna licenza nella metadata di PyPI, distribuzione non scaricata",
                read=False,
            )
        if found := license_from_files(files, "file nella distribuzione"):
            return found
        if files:
            return License(
                "sconosciuta",
                "da verificare",
                f"file di licenza non riconosciuto: {', '.join(sorted(files))}",
            )
        return License(
            "nessuna",
            "nessuna licenza",
            "nessuna licenza nella metadata di PyPI ne' file di licenza nella distribuzione",
        )


def _license_texts(data: bytes, url: str) -> dict[str, str]:
    texts: dict[str, str] = {}
    try:
        if url.endswith((".whl", ".zip")):
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                for name in archive.namelist():
                    if _LICENSE_FILE.search(name):
                        texts[name] = archive.read(name).decode("utf-8", "replace")
        elif url.endswith((".tar.gz", ".tgz")):
            with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
                for member in archive.getmembers():
                    if member.isfile() and _LICENSE_FILE.search(member.name):
                        handle = archive.extractfile(member)
                        if handle:
                            texts[member.name] = handle.read().decode(
                                "utf-8", "replace"
                            )
    except zipfile.BadZipFile, tarfile.TarError:
        return {}
    return texts


def _checkout(path: Path) -> str | None:
    """Il commit del checkout in cache, None se il clone non ha un albero (fetch o checkout falliti)."""
    try:
        head = subprocess.run(
            ["git", "-C", str(path), "rev-parse", "--verify", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
    except OSError, subprocess.CalledProcessError:
        return None
    return head if any(p.name != ".git" for p in path.iterdir()) else None


def repo_license(path: Path, commit: str | None = None) -> License:
    """La licenza di un repository in cache.

    In ordine: un file di licenza nella radice o in una cartella di primo livello
    (salabim la tiene nel pacchetto), il ``license`` o le classifier del
    ``pyproject.toml``, la sezione "License" del README (dichiarazione piu' debole:
    la fonte lo dice). Con ``commit``, il checkout deve essere quello: un altro
    commit, o un clone senza albero, e' "non verificata", mai "nessuna licenza".
    """
    if not path.exists():
        return License(
            "non verificata",
            "da verificare",
            f"repository non in cache ({path.name}): scripts/fetch_datasets.py fetch {path.name}",
        )
    if commit is not None:
        head = _checkout(path)
        if head is None:
            return License(
                "non verificata",
                "da verificare",
                f"clone in cache senza checkout ({path.name}): rifare il fetch",
            )
        if head != commit:
            return License(
                "non verificata",
                "da verificare",
                f"cache su {head[:10]}, il manifest fissa {commit[:10]}: rifare il fetch",
            )
    candidates = [p for p in path.iterdir() if p.is_file()]
    candidates += [
        p
        for d in path.iterdir()
        if d.is_dir() and not d.name.startswith(".")
        for p in d.iterdir()
        if p.is_file()
    ]
    files = {
        str(p.relative_to(path)): p.read_text("utf-8", "replace")
        for p in candidates
        if _LICENSE_FILE.search(p.name)
    }
    if found := license_from_files(files, "repository"):
        return found
    pyproject = path / "pyproject.toml"
    if pyproject.exists():
        text = pyproject.read_text("utf-8")
        found_all = [
            hit
            for item in re.findall(
                r'^license\s*=\s*"([^"]+)"', text, flags=re.MULTILINE
            )
            if (hit := classify_expression(item))
        ]
        found_all += [
            hit
            for item in re.findall(r'"License :: ([^"]+)"', text)
            if (hit := family(item))
        ]
        if found_all:
            spdx, category = min(found_all, key=lambda item: _RANK[item[1]])
            return License(spdx, category, "repository: pyproject.toml")
    for readme in sorted(path.glob("README*")):
        section = re.search(
            r"^#+\s*Licen[cs]e\s*$\n+(.{1,300})",
            readme.read_text("utf-8", "replace"),
            flags=re.MULTILINE | re.DOTALL,
        )
        if section and (hit := family(section.group(1))):
            return License(
                hit[0],
                hit[1],
                f"repository: sezione License di {readme.name}, senza file di licenza",
            )
    return License(
        "nessuna",
        "nessuna licenza",
        "repository senza file di licenza, campo license o sezione License nel README",
    )


# --------------------------------------------------------------------------- #
# npm
# --------------------------------------------------------------------------- #


def npm_packages(lock: dict, base: str) -> list[Package]:
    out: list[Package] = []
    for key, entry in (lock.get("packages") or {}).items():
        if not key or entry.get("link"):
            continue
        name = entry.get("name") or key.split("node_modules/")[-1]
        # Solo ``dev``: ``devOptional`` e' anche dipendenza opzionale di un pacchetto del prodotto.
        dev = bool(entry.get("dev"))
        raw = entry.get("license")
        raw = raw.get("type") if isinstance(raw, dict) else raw
        package = Package(
            name,
            entry.get("version", "?"),
            f"{base}-dev" if dev else base,
            not dev and base == "frontend",
            "npm",
        )
        hit = classify_expression(str(raw)) if raw else None
        package.license = (
            License(hit[0], hit[1], "package-lock.json")
            if hit
            else License(
                str(raw or "sconosciuta"), "da verificare", "package-lock.json"
            )
        )
        out.append(package)
    return out


# --------------------------------------------------------------------------- #
# Strada e report
# --------------------------------------------------------------------------- #


def decide(package: Package) -> None:
    category = package.license.category
    package.compatibility = COMPATIBILITY[category]
    if category == "permissiva":
        package.path = "tenere"
    elif not package.product:
        package.path = "nessuna per il prodotto: resta strumento di sviluppo o di ricerca; se entra nel prodotto va sostituito o riscritto"
    elif package.name in PATHS:
        package.path = PATHS[package.name]
    elif category == "copyleft debole":
        package.path = "tenere senza modifiche"
    else:
        package.path = "strada da decidere"


@dataclass
class Component:
    id: str
    version: str
    commit: str
    where: str
    declared: str
    verified: str
    uses: list[str] = field(default_factory=list)


def components(entries: Iterable[dict], runner: list[Package]) -> list[Component]:
    """I componenti di simulazione e discovery: quelli del runner e i repository di codice del manifest."""
    out = []
    pins = {p.name: p for p in runner}
    for name in ("prosimos", "pix-framework", "log-distance-measures"):
        if name in pins:
            p = pins[name]
            out.append(
                Component(
                    name,
                    p.version,
                    "",
                    "runner (prodotto)",
                    p.license.spdx,
                    p.license.source,
                    [],
                )
            )
    for entry in entries:
        if "git" not in entry or (
            entry.get("kind") not in (None, "code", "code+dataset")
        ):
            continue
        repo = repo_license(fetch_datasets.dataset_path(entry), entry["git_commit"])
        out.append(
            Component(
                entry["id"],
                "",
                entry["git_commit"],
                "ricerca (cache dei dataset)",
                entry.get("license", ""),
                f"{repo.spdx} ({repo.source})",
                list(entry.get("use") or []),
            )
        )
    return out


def report(
    packages: list[Package],
    comps: list[Component],
    meta: dict,
    images: list[tuple[str, str, list[str]]] = (),
) -> str:
    envs = sorted(
        {p.env for p in packages},
        key=lambda e: (not any(q.product for q in packages if q.env == e), e),
    )
    lines = [
        "# LIC-01 — audit delle licenze",
        "",
        f"Generato da `scripts/license_audit.py` il {meta['generated']} su `{meta['commit']}`. "
        "Il dettaglio completo (ogni pacchetto con la fonte della licenza) e' in `inventory.json`.",
        "Non e' un parere legale: e' l'inventario su cui decidere. Rilettura: Sohayb.",
        "",
        "## Sintesi per ambiente",
        "",
        "| Ambiente | Prodotto | Pacchetti | " + " | ".join(CATEGORIES) + " |",
        "| --- | --- | --- | " + " | ".join("---" for _ in CATEGORIES) + " |",
    ]
    for env in envs:
        group = [p for p in packages if p.env == env]
        counts = [sum(p.license.category == c for p in group) for c in CATEGORIES]
        lines.append(
            f"| `{env}` | {'si' if group[0].product else 'no'} | {len(group)} | "
            + " | ".join(str(c) for c in counts)
            + " |"
        )
    blocking = [p for p in packages if p.product and _RANK[p.license.category] > 0]
    lines += ["", "## Nel prodotto: tutto cio' che non e' permissivo", ""]
    if blocking:
        lines += [
            "| Pacchetto | Versione | Ambiente | Licenza | Fonte | Compatibile | Strada |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
        for p in sorted(
            blocking, key=lambda p: (-_RANK[p.license.category], p.env, p.name)
        ):
            lines.append(
                f"| `{p.name}` | {p.version} | `{p.env}` | {p.license.spdx} ({p.license.category}) | {p.license.source} | "
                f"{p.compatibility} | {p.path} |"
            )
    else:
        lines.append("Nessuno.")
    lines += [
        "",
        "## Componenti di simulazione e discovery",
        "",
        "| Componente | Versione | Commit | Dove | Licenza dichiarata | Licenza verificata | Usi |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for c in comps:
        lines.append(
            f"| `{c.id}` | {c.version or '-'} | {c.commit[:10] or '-'} | {c.where} | {c.declared} | {c.verified} | {'; '.join(c.uses)} |"
        )
    lines += [
        "",
        "## Servizi nei compose (immagini di terzi)",
        "",
        "| Immagine | Tag | Licenza | Compatibile | Strada | Compose |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for name, tag, files in images:
        spdx, category, compatible, path = IMAGES.get(
            name,
            ("sconosciuta", "da verificare", "da verificare", "strada da decidere"),
        )
        lines.append(
            f"| `{name}` | {tag} | {spdx} ({category}) | {compatible} | {path} | {', '.join(files)} |"
        )
    research = [
        p
        for p in packages
        if not p.product and _RANK[p.license.category] >= _RANK["copyleft forte"]
    ]
    lines += [
        "",
        "## Fuori dal prodotto: copyleft forte, di rete o senza licenza",
        "",
        "Ammessi negli strumenti di sviluppo e nella ricerca; non possono entrare nel prodotto cosi' come sono.",
        "",
        "| Pacchetto | Versione | Ambienti | Licenza | Fonte |",
        "| --- | --- | --- | --- | --- |",
    ]
    seen: dict[tuple[str, str], list[Package]] = {}
    for p in research:
        seen.setdefault((p.name, p.version), []).append(p)
    for (name, version), group in sorted(seen.items()):
        first = group[0]
        lines.append(
            f"| `{name}` | {version} | {', '.join(sorted({f'`{p.env}`' for p in group}))} | "
            f"{first.license.spdx} ({first.license.category}) | {first.license.source} |"
        )
    unknown = [
        p for p in packages if not p.product and p.license.category == "da verificare"
    ]
    if unknown:
        lines += ["", "## Fuori dal prodotto: licenza da verificare", ""]
        lines += [
            f"- `{p.name}` {p.version} (`{p.env}`): {p.license.source}"
            for p in sorted(unknown, key=lambda p: (p.env, p.name))
        ]
    lines += [
        "",
        "## Obblighi per categoria",
        "",
        *[
            f"- **{c}** — compatibile: {COMPATIBILITY[c]}. {OBLIGATION[c]}."
            for c in CATEGORIES
        ],
        "",
        "## Come si rigenera",
        "",
        "```bash",
        "uv run python scripts/fetch_datasets.py fetch prosimos simod prosit   # verifica dei repository",
        "uv run python scripts/license_audit.py",
        "```",
        "",
        f"Runner risolto con `uv pip compile` (Python 3.12, Linux x86_64){meta['runner_note']}.",
        "",
    ]
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #


def collect(args: argparse.Namespace) -> tuple[list[Package], list[Component]]:
    lookup = Lookup(Path(args.cache), offline=args.offline)
    cache = fetch_datasets.cache_dir()
    packages: list[Package] = []

    def add(env: str, product: bool, text: str) -> list[Package]:
        group = [
            Package(n, v, env, product, o, loc)
            for n, v, o, loc in parse_requirements(text)
        ]
        packages.extend(group)
        return group

    add("backend", True, backend_requirements(dev=False))
    add("backend-dev", False, backend_requirements(dev=True))
    runner_in = [
        line
        for line in RUNNER_REQUIREMENTS.read_text().splitlines()
        if line.strip() and not line.startswith("#")
    ]
    runner = add(
        "runner", True, compile_requirements(runner_in, "3.12", args.exclude_newer)
    )
    for name, (python, requirements) in research_envs(
        RESEARCH_SETUP.read_text(), cache
    ).items():
        try:
            add(
                f"ricerca:{name}",
                False,
                compile_requirements(requirements, python, args.exclude_newer),
            )
        except subprocess.CalledProcessError as exc:
            packages.append(
                Package(
                    name,
                    "?",
                    f"ricerca:{name}",
                    False,
                    "file",
                    "",
                    License("non risolto", "da verificare", exc.stderr.strip()[-300:]),
                )
            )
    seen: dict[tuple[str, str, str, str], License] = {}
    for index, package in enumerate(packages, 1):
        if package.license is UNKNOWN:
            key = (package.origin, package.name, package.version, package.location)
            if key not in seen:
                seen[key] = lookup.python(package)
            package.license = seen[key]
        if index % 50 == 0:
            print(f"  {index}/{len(packages)} pacchetti Python", file=sys.stderr)
    for base, lock in NPM_LOCKS.items():
        packages.extend(npm_packages(json.loads(lock.read_text()), base))
    for package in packages:
        decide(package)
    return packages, components(fetch_datasets.load_manifest().values(), runner)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default=str(OUT_DIR))
    parser.add_argument(
        "--cache",
        default=os.environ.get(
            "DELIR_LICENSE_CACHE", str(Path.home() / ".cache" / "delir-license-audit")
        ),
    )
    parser.add_argument(
        "--exclude-newer",
        help="risolve runner e ricerca come a questa data (AAAA-MM-GG)",
    )
    parser.add_argument(
        "--offline", action="store_true", help="usa solo la cache, niente rete"
    )
    args = parser.parse_args(argv)

    packages, comps = collect(args)
    commit = _run(["git", "rev-parse", "--short", "HEAD"]).strip()
    meta = {
        "generated": date.today().isoformat(),
        "commit": commit,
        "runner_note": f", pacchetti pubblicati entro il {args.exclude_newer}" if args.exclude_newer else
        ": le dipendenze transitive non hanno un lock, quindi un giro in un altro giorno puo' trovare versioni diverse",
    }  # fmt: skip
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    inventory = {
        **meta,
        "categories": list(CATEGORIES),
        "packages": [{**asdict(p), "license": asdict(p.license)} for p in packages],
        "components": [asdict(c) for c in comps],
    }
    images = compose_images(ROOT)
    inventory["images"] = [
        {
            "name": n,
            "tag": t,
            "compose": f,
            "license": IMAGES.get(n, ("sconosciuta",))[0],
        }
        for n, t, f in images
    ]
    (out / "inventory.json").write_text(
        json.dumps(inventory, indent=1, ensure_ascii=False) + "\n"
    )
    (out / "REPORT.md").write_text(report(packages, comps, meta, images))
    blocking = [
        p
        for p in packages
        if p.product and _RANK[p.license.category] >= _RANK["da verificare"]
    ]
    print(
        f"{len(packages)} pacchetti, {len(blocking)} nel prodotto da decidere o non compatibili: {out / 'REPORT.md'}"
    )
    unread = [p for p in packages if not p.license.read]
    if unread:
        # Un giro senza rete non e' un report: lo si dice e si esce con errore.
        names = ", ".join(sorted({f"{p.name} {p.version}" for p in unread})[:10])
        print(
            f"{len(unread)} licenze non lette (rete o cache): {names}", file=sys.stderr
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
