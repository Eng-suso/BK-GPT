"""LIC-01: lo script dell'audit delle licenze, senza rete.

Si provano le regole che decidono la categoria di una licenza, la lettura degli
ambienti (requisiti, ``setup_envs.sh``, lock npm, compose) e la strada. La
lettura da PyPI si prova sulla cache, come la usa ``--offline``.
"""

from __future__ import annotations

import importlib.util
import io
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "license_audit", ROOT / "scripts" / "license_audit.py"
)
audit = importlib.util.module_from_spec(_SPEC)
sys.modules["license_audit"] = audit
_SPEC.loader.exec_module(audit)

GPL3_HEAD = """                    GNU GENERAL PUBLIC LICENSE
                       Version 3, 29 June 2007
 Copyright (C) 2007 Free Software Foundation, Inc. <https://fsf.org/>
"""
# La GPL-3.0 cita la AGPL nella sezione 13, molto dopo l'intestazione.
GPL3_TEXT = (
    GPL3_HEAD + "x" * 3000 + "\n13. Use with the GNU Affero General Public License.\n"
)
MIT_TEXT = "MIT License\n\nCopyright (c) 2026 Someone\n\nPermission is hereby granted, free of charge, to any person"


@pytest.mark.parametrize(
    ("text", "spdx", "category"),
    [
        ("MIT", "MIT", "permissiva"),
        (MIT_TEXT, "MIT", "permissiva"),
        ("Apache Software License", "Apache-2.0", "permissiva"),
        ("BSD-3-Clause", "BSD", "permissiva"),
        ("0BSD", "0BSD", "permissiva"),
        (GPL3_TEXT, "GPL", "copyleft forte"),
        ("GNU Lesser General Public License v3 (LGPLv3)", "LGPL", "copyleft debole"),
        (
            "GNU AFFERO GENERAL PUBLIC LICENSE\nVersion 3",
            "AGPL-3.0",
            "copyleft di rete",
        ),
        ("Mozilla Public License 2.0 (MPL 2.0)", "MPL-2.0", "copyleft debole"),
        ("SIL Open Font License 1.1", "OFL-1.1", "permissiva"),
    ],
)
def test_family(text, spdx, category):
    assert audit.family(text) == (spdx, category)


def test_family_does_not_guess():
    assert audit.family("Copyright (c) 2013 Yhat, Inc.") is None
    # "submit" contiene "mit": non e' la MIT.
    assert audit.family("please submit patches") is None


@pytest.mark.parametrize(
    ("expression", "category"),
    [
        ("MIT OR GPL-3.0", "permissiva"),
        ("(MIT OR CC0-1.0)", "permissiva"),
        ("MPL-2.0 AND MIT", "copyleft debole"),
        ("Apache-2.0 AND Python-2.0", "permissiva"),
        ("LGPL-3.0-only", "copyleft debole"),
        ("GPL-2.0-or-later", "copyleft forte"),
    ],
)
def test_classify_expression(expression, category):
    assert audit.classify_expression(expression)[1] == category


def test_unknown_part_makes_the_expression_unknown():
    assert audit.classify_expression("MIT AND Proprietary-Thing") is None


def test_metadata_prefers_expression_then_classifier_then_free_text():
    found = audit.license_from_metadata(
        {
            "license_expression": "LGPL-3.0-only",
            "classifiers": ["License :: OSI Approved :: MIT License"],
        }
    )
    assert (found.spdx, found.category, found.source) == (
        "LGPL-3.0-only",
        "copyleft debole",
        "PyPI License-Expression",
    )
    # Dual license nelle classifier: vale la piu' permissiva.
    found = audit.license_from_metadata(
        {
            "classifiers": [
                "License :: OSI Approved :: Artistic License",
                "License :: OSI Approved :: GNU General Public License (GPL)",
            ]
        }
    )
    assert found.category == "copyleft debole"
    found = audit.license_from_metadata(
        {
            "license": "CVXOPT version 1.3\n\nThis program is free software under the GNU General Public License"
        }
    )
    assert found.category == "copyleft forte"
    assert audit.license_from_metadata({"license": "UNKNOWN"}) is None
    assert audit.license_from_metadata({}) is None


def test_files_take_the_most_restrictive():
    found = audit.license_from_files(
        {
            "pkg.dist-info/licenses/LICENSE": MIT_TEXT,
            "pkg/vendor/COPYING": GPL3_TEXT,
            "pkg/README.md": "GPL",
        },
        "file nella distribuzione",
    )
    assert (found.category, found.source) == (
        "copyleft forte",
        "file nella distribuzione: pkg/vendor/COPYING",
    )
    assert audit.license_from_files({"pkg/module.py": "MIT"}, "x") is None


def test_parse_requirements():
    text = """# generato
aiohttp==3.14.5
    # via langchain
psycopg[binary]==3.3.5 ; python_version >= '3.11'
en-core-web-sm @ https://example.org/en_core_web_sm-3.8.0-py3-none-any.whl
prosit-pm @ file:///cache/prosit
-r other.txt
"""
    assert audit.parse_requirements(text) == [
        ("aiohttp", "3.14.5", "pypi", ""),
        ("psycopg", "3.3.5", "pypi", ""),
        (
            "en-core-web-sm",
            "3.8.0",
            "url",
            "https://example.org/en_core_web_sm-3.8.0-py3-none-any.whl",
        ),
        ("prosit-pm", "prosit", "file", "file:///cache/prosit"),
    ]


def test_research_envs_read_setup_envs(tmp_path):
    envs = audit.research_envs(audit.RESEARCH_SETUP.read_text(), tmp_path)
    assert set(envs) == {"simod", "prosit", "agentsim", "atkde"}
    assert envs["simod"][0] == "3.12" and envs["agentsim"][0] == "3.9"
    assert str(tmp_path / "simod") in envs["simod"][1]
    assert "pm4py==2.7.11.13" in envs["agentsim"][1]


def test_npm_packages_split_product_and_dev():
    lock = {
        "packages": {
            "": {"name": "app"},
            "node_modules/react": {"version": "19.0.0", "license": "MIT"},
            "node_modules/axe-core": {
                "version": "4.13.0",
                "license": "MPL-2.0",
                "dev": True,
            },
            "node_modules/odd": {
                "version": "1.0.0",
                "license": {"type": "BSD-2-Clause"},
            },
            "node_modules/mystery": {"version": "1.0.0"},
            "packages/local": {"link": True},
        }
    }
    packages = {p.name: p for p in audit.npm_packages(lock, "frontend")}
    assert set(packages) == {"react", "axe-core", "odd", "mystery"}
    assert packages["react"].product and packages["react"].env == "frontend"
    assert (
        not packages["axe-core"].product and packages["axe-core"].env == "frontend-dev"
    )
    assert packages["odd"].license.category == "permissiva"
    assert packages["mystery"].license.category == "da verificare"
    assert not any(p.product for p in audit.npm_packages(lock, "e2e"))


def _package(name, category, product):
    package = audit.Package(name, "1.0", "runner" if product else "ricerca:x", product)
    package.license = audit.License("x", category, "test")
    audit.decide(package)
    return package


def test_decide_path():
    assert _package("numpy", "permissiva", True).path == "tenere"
    assert _package("prosimos", "nessuna licenza", True).path.startswith(
        "sostituzione: ENG-02"
    )
    assert _package("certifi", "copyleft debole", True).path == "tenere senza modifiche"
    assert _package("nuovo", "copyleft forte", True).path == "strada da decidere"
    research = _package("pm4py", "copyleft di rete", False)
    assert (
        research.path.startswith("nessuna per il prodotto")
        and research.compatibility == "no"
    )


def test_paths_use_normalized_names():
    assert all(audit.normalize(name) == name for name in audit.PATHS)


def test_compose_images(tmp_path):
    (tmp_path / "ops").mkdir()
    (tmp_path / "ops" / "docker-compose.yml").write_text(
        """services:
  app:
    image: ${DELIR_IMAGE:-delir:pilot}
  runner:
    image: delir-prosimos-runner:${DELIR_IMAGE_TAG:-pilot}
  graph:
    image: neo4j:5-community
  docs:
    image: quay.io/docling-project/docling-serve-cpu:${DOCLING_SERVE_TAG:-v1.35.0}
  plain:
    image: redis
"""
    )
    assert audit.compose_images(tmp_path) == [
        ("neo4j", "5-community", ["ops/docker-compose.yml"]),
        (
            "quay.io/docling-project/docling-serve-cpu",
            "v1.35.0",
            ["ops/docker-compose.yml"],
        ),
        ("redis", "latest", ["ops/docker-compose.yml"]),
    ]


def test_repo_license(tmp_path):
    assert audit.repo_license(tmp_path / "missing").category == "da verificare"
    nested = tmp_path / "nested"
    (nested / "pkg").mkdir(parents=True)
    (nested / "pkg" / "LICENSE.txt").write_text(MIT_TEXT)
    assert audit.repo_license(nested).source == "repository: pkg/LICENSE.txt"
    classified = tmp_path / "classified"
    classified.mkdir()
    (classified / "pyproject.toml").write_text(
        'classifiers = ["License :: OSI Approved :: Apache Software License"]\n'
    )
    assert audit.repo_license(classified).spdx == "Apache-2.0"
    readme = tmp_path / "readme"
    readme.mkdir()
    (readme / "README.md").write_text("# Tool\n\n## License\n\nMIT\n")
    assert "README" in audit.repo_license(readme).source
    empty = tmp_path / "empty"
    empty.mkdir()
    (empty / "README.md").write_text("# Tool\n")
    assert audit.repo_license(empty).category == "nessuna licenza"


def _wheel(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    return buffer.getvalue()


def _cache_pypi(
    cache: Path, name: str, version: str, info: dict, wheel: bytes | None
) -> None:
    url = f"https://files.example/{name}-{version}-py3-none-any.whl"
    meta = {
        "info": info,
        "urls": [{"packagetype": "bdist_wheel", "url": url}]
        if wheel is not None
        else [],
    }
    (cache / "pypi").mkdir(parents=True, exist_ok=True)
    (cache / "pypi" / f"{name}-{version}.json").write_text(json.dumps(meta))
    if wheel is not None:
        (cache / "dist").mkdir(parents=True, exist_ok=True)
        (cache / "dist" / url.rsplit("/", 1)[-1]).write_bytes(wheel)


def test_lookup_from_cache_without_network(tmp_path):
    lookup = audit.Lookup(tmp_path, offline=True)
    _cache_pypi(tmp_path, "declared", "1.0", {"license_expression": "MIT"}, None)
    _cache_pypi(
        tmp_path,
        "filed",
        "1.0",
        {},
        _wheel({"filed-1.0.dist-info/licenses/LICENSE": GPL3_TEXT}),
    )
    _cache_pypi(
        tmp_path,
        "bare",
        "2.1.0",
        {"classifiers": ["Programming Language :: Python :: 3"]},
        _wheel({"bare/__init__.py": ""}),
    )

    def lic(name, version="1.0"):
        return lookup.python(audit.Package(name, version, "runner", True))

    assert lic("declared").spdx == "MIT"
    assert lic("filed").category == "copyleft forte"
    # Il caso di Prosimos 2.1.0: niente metadata, niente file nella wheel.
    assert lic("bare", "2.1.0").category == "nessuna licenza"
    # Non in cache e offline: non si indovina.
    assert lic("absent").category == "da verificare"


def test_lookup_reads_a_wheel_installed_from_url(tmp_path):
    url = "https://example.org/model-3.8.0-py3-none-any.whl"
    (tmp_path / "dist").mkdir()
    metadata = "Metadata-Version: 2.1\nName: model\nLicense: MIT\n\nlong description mentioning GPL"
    (tmp_path / "dist" / "model-3.8.0-py3-none-any.whl").write_bytes(
        _wheel({"model-3.8.0.dist-info/METADATA": metadata})
    )
    found = audit.Lookup(tmp_path, offline=True).python(
        audit.Package("model", "3.8.0", "backend", True, "url", url)
    )
    assert (found.spdx, found.category) == ("MIT", "permissiva")


# --- casi della code review -------------------------------------------------- #


@pytest.mark.parametrize(
    ("expression", "category"),
    [
        ("GPL-3.0-only AND (MIT OR Apache-2.0)", "copyleft forte"),
        ("(MIT OR Apache-2.0) AND (BSD-3-Clause OR GPL-2.0)", "permissiva"),
        ("MIT OR GPL-3.0 AND LGPL-2.1", "permissiva"),
        ("GPL-3.0 AND LGPL-2.1 OR AGPL-3.0", "copyleft forte"),
        ("Apache-2.0 WITH LLVM-exception", "permissiva"),
    ],
)
def test_expression_precedence_and_parentheses(expression, category):
    assert audit.classify_expression(expression)[1] == category


@pytest.mark.parametrize("expression", ["(MIT", "MIT)", "MIT AND", "OR MIT"])
def test_malformed_expression_is_unknown(expression):
    assert audit.classify_expression(expression) is None


def test_gpl2_preamble_citing_lgpl_is_gpl():
    gpl2 = (
        "GNU GENERAL PUBLIC LICENSE\nVersion 2, June 1991\n\n"
        "Copyright (C) 1989, 1991 Free Software Foundation, Inc.\n\nPreamble\n\n"
        + "words " * 100
        + "(Some other Free Software Foundation software is covered by the GNU Lesser General Public License instead.)"
    )
    assert "Lesser" in gpl2[:800]
    assert audit.family(gpl2) == ("GPL", "copyleft forte")


def test_dev_optional_npm_package_counts_as_product():
    lock = {
        "packages": {
            "node_modules/fsevents": {
                "version": "2.3.3",
                "license": "MIT",
                "devOptional": True,
            }
        }
    }
    (package,) = audit.npm_packages(lock, "frontend")
    assert package.product and package.env == "frontend"


def test_url_dependency_that_is_not_a_wheel_does_not_crash(tmp_path):
    url = "https://example.org/broken-1.0-py3-none-any.whl"
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "broken-1.0-py3-none-any.whl").write_bytes(
        b"<html>error</html>"
    )
    found = audit.Lookup(tmp_path, offline=True).python(
        audit.Package("broken", "1.0", "backend", True, "url", url)
    )
    assert found.category == "da verificare"


def _git(path, *args):
    subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True)


def test_repo_license_checks_the_pinned_commit(tmp_path):
    repo = tmp_path / "tool"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "LICENSE").write_text(MIT_TEXT)
    _git(repo, "add", ".")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x")
    head = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert audit.repo_license(repo, head).spdx == "MIT"
    other = audit.repo_license(repo, "0" * 40)
    assert other.category == "da verificare" and "il manifest fissa" in other.source
    # Clone interrotto: solo .git, nessun albero. Non e' "nessuna licenza".
    broken = tmp_path / "broken"
    broken.mkdir()
    _git(broken, "init", "-q")
    assert audit.repo_license(broken, head).category == "da verificare"


def test_main_fails_when_licenses_were_not_read(tmp_path, monkeypatch):
    unread = audit.Package("x", "1.0", "backend", True)
    unread.license = audit.License(
        "sconosciuta", "da verificare", "PyPI non raggiungibile o versione assente"
    )
    audit.decide(unread)
    monkeypatch.setattr(audit, "collect", lambda args: ([unread], []))
    monkeypatch.setattr(audit, "compose_images", lambda root: [])
    assert audit.main(["--out", str(tmp_path), "--offline"]) == 1
    assert (tmp_path / "REPORT.md").exists()
