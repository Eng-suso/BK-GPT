"""Il catalogo dei dataset e' coerente con cio' che c'e' nel repo.

Nessun accesso alla rete: controlla solo il manifest e i file vendored.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "fetch_datasets", ROOT / "scripts" / "fetch_datasets.py"
)
assert SPEC and SPEC.loader
fetch_datasets = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fetch_datasets)

MANIFEST = fetch_datasets.load_manifest()
MD5 = re.compile(r"^[0-9a-f]{32}$")
COMMIT = re.compile(r"^[0-9a-f]{40}$")
REDISTRIBUTABLE = {"CC-BY-4.0", "Apache-2.0"}


def test_duplicate_ids_are_rejected(tmp_path: Path) -> None:
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        '{"datasets": [{"id": "a", "mode": "fetch"}, {"id": "a", "mode": "fetch"}]}',
        encoding="utf-8",
    )
    with pytest.raises(fetch_datasets.DatasetError):
        fetch_datasets.load_manifest(manifest)


def test_modes_licences_and_sources_are_declared() -> None:
    assert MANIFEST, "manifest vuoto"
    for entry in MANIFEST.values():
        assert entry["mode"] in {"vendored", "fetch", "academic"}, entry["id"]
        assert entry["license"], entry["id"]
        assert entry["source"].startswith("https://"), entry["id"]


@pytest.mark.parametrize(
    "entry",
    [e for e in MANIFEST.values() if e["mode"] == "vendored"],
    ids=lambda e: e["id"],
)
def test_vendored_datasets_are_present_and_redistributable(entry: dict) -> None:
    path = ROOT / entry["path"]
    assert path.is_dir() and any(path.iterdir()), f"{path} mancante"
    assert entry["license"] in REDISTRIBUTABLE, (
        f"{entry['id']}: {entry['license']} non si ripubblica in un repo pubblico"
    )
    attribution = path / "ATTRIBUTION.md"
    if not attribution.exists():
        attribution = path.parent / "ATTRIBUTION.md"
    assert attribution.exists(), f"{entry['id']}: manca ATTRIBUTION.md"


@pytest.mark.parametrize(
    "entry",
    [e for e in MANIFEST.values() if e["mode"] != "vendored"],
    ids=lambda e: e["id"],
)
def test_downloadable_datasets_are_pinned(entry: dict) -> None:
    if "git" in entry:
        assert COMMIT.match(entry["git_commit"]), entry["id"]
        return
    for item in entry.get("files") or [entry]:
        assert item["url"].startswith("https://"), entry["id"]
        assert MD5.match(item["md5"]), entry["id"]
        assert item["bytes"] > 0, entry["id"]


def test_noncommercial_data_needs_explicit_opt_in() -> None:
    academic = [e for e in MANIFEST.values() if "NC" in e["license"]]
    assert academic, "il caso non commerciale non e' coperto"
    for entry in academic:
        assert entry["mode"] == "academic", entry["id"]
        with pytest.raises(fetch_datasets.DatasetError):
            fetch_datasets.fetch(entry)


def test_extraneous_delays_inputs_have_the_expected_processes() -> None:
    synthetic = ROOT / "datasets/extraneous-delays/inputs/synthetic"
    for process in (
        "Insurance_Claims",
        "Loan_Application",
        "Pharmacy",
        "Procure_to_Pay",
    ):
        for variant in ("", "_1_timer", "_3_timers", "_5_timers"):
            for ext in (".bpmn", ".json", ".csv.gz"):
                assert (synthetic / f"{process}{variant}{ext}").exists(), (
                    f"{process}{variant}{ext}"
                )


def test_reextracts_when_the_archive_changes(tmp_path: Path, monkeypatch) -> None:
    import zipfile

    def make_zip(text: str) -> bytes:
        archive = tmp_path / "src.zip"
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.writestr("data.txt", text)
        return archive.read_bytes()

    monkeypatch.setenv("DELIR_DATASETS_CACHE", str(tmp_path / "cache"))
    for text in ("old", "new"):
        payload = make_zip(text)
        md5 = fetch_datasets.hashlib.md5(payload).hexdigest()  # noqa: S324
        entry = {
            "id": "demo",
            "mode": "fetch",
            "file": "demo.zip",
            "url": "https://example.test/demo.zip",
            "md5": md5,
            "extract": True,
        }

        def fake_download(url: str, target: Path, expected: str, data=payload) -> None:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)

        monkeypatch.setattr(fetch_datasets, "_download", fake_download)
        out = fetch_datasets.fetch(entry)
        assert (out / "data.txt").read_text() == text


def test_path_of_unknown_id_is_an_error(capsys) -> None:
    assert fetch_datasets.main(["path", "nessuno"]) == 1
    assert "non nel manifest" in capsys.readouterr().err


def _fetched_ids(monkeypatch, argv: list[str]) -> list[str]:
    seen: list[str] = []

    def fake_fetch(entry: dict, **_: object) -> Path:
        seen.append(entry["id"])
        return Path("/dev/null")

    monkeypatch.setattr(fetch_datasets, "fetch", fake_fetch)
    assert fetch_datasets.main(argv) == 0
    return seen


def test_fetch_all_leaves_the_radar_collection_out(monkeypatch) -> None:
    radar = {i for i, e in MANIFEST.items() if e.get("collection") == "radar"}
    assert radar, "la collezione radar e' vuota"
    core = _fetched_ids(monkeypatch, ["fetch", "--all"])
    assert core and not radar & set(core)
    # I log chiusi della ricerca sulla discovery si aprono solo per nome.
    radar_fetch = {i for i in radar if MANIFEST[i]["mode"] == "fetch" and not fetch_datasets.locked(i)}
    assert (
        set(_fetched_ids(monkeypatch, ["fetch", "--collection", "radar"]))
        == radar_fetch
    )
    both = _fetched_ids(monkeypatch, ["fetch", "--all", "--collection", "radar"])
    assert set(both) == set(core) | radar_fetch


def test_radar_entries_declare_kind_and_plan_use() -> None:
    for entry in MANIFEST.values():
        if entry.get("collection") != "radar":
            continue
        assert entry["kind"] in {"dataset", "code", "code+dataset"}, entry["id"]
        assert entry["use"], entry["id"]
        assert entry["mode"] != "vendored", f"{entry['id']}: il radar resta in cache"


def test_a_sealed_holdout_needs_an_explicit_opening(monkeypatch) -> None:
    sealed = {i for i, e in MANIFEST.items() if e.get("sealed")}
    assert sealed, "nessun holdout chiuso nel manifest"
    for dataset_id in sealed:
        with pytest.raises(fetch_datasets.DatasetError, match="holdout chiuso"):
            fetch_datasets.fetch(MANIFEST[dataset_id])
        assert fetch_datasets.main(["fetch", dataset_id]) == 1
    everything = ["fetch", "--all", "--collection", "kdb"]
    assert not sealed & set(_fetched_ids(monkeypatch, everything))
    assert sealed <= set(_fetched_ids(monkeypatch, [*everything, "--open-holdout"]))


def test_a_tar_that_writes_outside_its_folder_is_refused(
    tmp_path: Path, monkeypatch
) -> None:
    import io
    import tarfile

    def make_tar(name: str) -> bytes:
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:gz") as bundle:
            info = tarfile.TarInfo(name)
            info.size = 2
            bundle.addfile(info, io.BytesIO(b"ok"))
        return buffer.getvalue()

    monkeypatch.setenv("DELIR_DATASETS_CACHE", str(tmp_path / "cache"))

    def entry_for(name: str) -> dict:
        payload = make_tar(name)

        def fake_download(url: str, target: Path, expected: str) -> None:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(payload)

        monkeypatch.setattr(fetch_datasets, "_download", fake_download)
        return {
            "id": "demo",
            "mode": "fetch",
            "file": "demo.tgz",
            "url": "https://example.test/demo.tgz",
            "md5": fetch_datasets.hashlib.md5(payload).hexdigest(),  # noqa: S324
            "extract": True,
        }

    out = fetch_datasets.fetch(entry_for("dentro.txt"))
    assert (out / "dentro.txt").read_text() == "ok"
    with pytest.raises(tarfile.OutsideDestinationError):
        fetch_datasets.fetch(entry_for("../../fuori.txt"))
    assert not (tmp_path / "fuori.txt").exists()
