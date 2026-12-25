"""I log della ricerca sulla discovery: quali si aprono, quali no, e chi li ha aperti."""

from __future__ import annotations

import json

import pytest

from scripts import dataset_registry, fetch_datasets
from scripts.benchmark_pdc import HOLDOUT

REGISTERED = {one["id"]: one for one in json.loads(fetch_datasets.REGISTRY.read_text(encoding="utf-8"))["datasets"]}
SPLITS = json.loads(dataset_registry.SPLITS.read_text(encoding="utf-8"))


def test_every_log_has_a_split_a_family_and_a_source():
    manifest = fetch_datasets.load_manifest()
    for dataset_id, one in REGISTERED.items():
        assert one["split"] in {"development", "validation", "final", "sealed"}
        assert one["family"]
        assert dataset_id in manifest or dataset_id in HOLDOUT
        assert all(other in manifest for other in one.get("related", ()))
        # Un log usato per scegliere non torna una prova: al piu' resta chiuso.
        assert not (one["used_in_development"] and one["split"] in {"validation", "final"}), dataset_id


def test_the_contests_kept_aside_have_no_address():
    assert all(REGISTERED[edition]["split"] == "sealed" for edition in HOLDOUT)
    assert not HOLDOUT & set(fetch_datasets.load_manifest())


def test_a_family_is_never_both_seen_and_kept_for_the_final_test():
    seen = {one["family"] for one in REGISTERED.values() if one["split"] == "development"}
    final = [one for one in REGISTERED.values() if one["split"] == "final" and one["family"] in seen]
    # Dichiarata nel registro: stesso ospedale, processo diverso.
    assert [one["id"] for one in final] == ["hospital-billing"]


def test_the_ranges_of_generated_processes_do_not_touch():
    ranges = sorted(tuple(one) for kind in ("development", "validation", "final") for one in SPLITS["generated"][kind])
    assert all(last < first for (_, last), (first, _) in zip(ranges, ranges[1:], strict=False))


def test_a_sealed_log_is_downloaded_only_with_a_written_reason(tmp_path, monkeypatch):
    monkeypatch.setenv("DELIR_DATASETS_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr(fetch_datasets, "ACCESS_LOG", tmp_path / "access.jsonl")
    downloaded = []
    monkeypatch.setattr(fetch_datasets, "_download", lambda url, target, md5: downloaded.append(target.name))
    sealed = fetch_datasets.load_manifest()["road-traffic-fines"]

    for reason in (None, "  "):
        with pytest.raises(fetch_datasets.DatasetError, match="chiuso"):
            fetch_datasets.fetch(sealed, open_sealed=reason)
    assert not downloaded and not fetch_datasets.ACCESS_LOG.exists()

    fetch_datasets.fetch(sealed, open_sealed="valutazione finale")
    assert downloaded
    assert json.loads(fetch_datasets.ACCESS_LOG.read_text(encoding="utf-8"))["what"] == "valutazione finale"


def test_who_opened_a_sealed_log_is_written_down():
    log = [json.loads(line) for line in (fetch_datasets.ROOT / "datasets" / "access_log.jsonl").read_text(encoding="utf-8").splitlines()]
    opened = {one["id"] for one in REGISTERED.values() if one["split"] == "sealed" and one["used_in_development"]}
    assert opened == {line["dataset"] for line in log if line.get("error")}


def test_a_sealed_log_is_opened_one_at_a_time_and_never_with_all_the_others(monkeypatch):
    taken = []
    monkeypatch.setattr(fetch_datasets, "fetch", lambda entry, **_: taken.append(entry["id"]))

    assert fetch_datasets.main(["fetch", "--all", "--collection", "radar", "--open-sealed", "prova"]) == 0

    assert "bpic2019" in taken
    assert not [one for one in taken if fetch_datasets.locked(one)]
