import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from common.storage import read_json, write_json


def test_atomic_replace_keeps_concurrent_reads_valid(tmp_path):
    path = tmp_path / "snapshot.json"
    write_json(path, {"batch": 0, "zones": list(range(100))})

    def writer():
        for i in range(100):
            write_json(path, {"batch": i, "zones": list(range(100))})

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(writer)
        for _ in range(200):
            assert len(json.loads(path.read_text())["zones"]) == 100
        future.result()
    assert read_json(path)["batch"] == 99
    assert not list(tmp_path.glob(".pending-*"))


def test_failed_serialization_preserves_previous_file(tmp_path):
    path = tmp_path / "snapshot.json"
    write_json(path, {"valid": True})
    with pytest.raises(ValueError):
        write_json(path, {"invalid": float("nan")})
    assert read_json(path) == {"valid": True}
    assert not list(tmp_path.glob(".pending-*"))
