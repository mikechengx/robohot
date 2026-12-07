from datetime import datetime, timedelta, timezone
import importlib.util
import json
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("publish_snapshot", Path(__file__).parents[1] / "scripts/publish_snapshot.py")
snapshot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(snapshot)


def test_backup_runs_only_when_the_published_edition_is_old():
    now = datetime.now(timezone.utc)
    assert not snapshot.due({"updated": (now - timedelta(minutes=30)).isoformat()}, now)
    assert snapshot.due({"updated": (now - timedelta(minutes=51)).isoformat()}, now)
    assert snapshot.due({"updated": (now + timedelta(minutes=2)).isoformat()}, now)
    assert snapshot.due({"updated": "broken"}, now)
    assert snapshot.due({}, now)


def test_shared_feed_comes_from_the_exact_published_html(tmp_path):
    source, destination = tmp_path / "site", tmp_path / "published"
    source.mkdir()
    data = {"updated": datetime.now(timezone.utc).isoformat(), "items": [{"id": "c1"}]}
    html = '<script id="rh-data" type="application/json">' + json.dumps(data) + '</script>'
    (source / "index.html").write_text(html)
    (source / "knowledge.html").write_text("knowledge")
    snapshot.publish(source, destination)
    assert json.loads((destination / "feed.json").read_text()) == data
    assert json.loads((destination / "status.json").read_text())["count"] == 1
    assert (destination / "index.html").read_text() == html


@pytest.mark.parametrize("items,age", [([], 0), ([{"id": "old"}], 3600), ([{"id": "future"}], -3600)])
def test_invalid_editions_never_replace_the_publication(tmp_path, items, age):
    data = {"updated": (datetime.now(timezone.utc) - timedelta(seconds=age)).isoformat(), "items": items}
    (tmp_path / "index.html").write_text('<script id="rh-data">' + json.dumps(data) + '</script>')
    destination = tmp_path / "published"
    with pytest.raises(ValueError):
        snapshot.publish(tmp_path, destination)
    assert not destination.exists()
