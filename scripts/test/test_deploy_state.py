import subprocess

from deploy_state import fingerprint


def git(root, *args):
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


def test_cache_push_without_deploy_still_needs_retry(tmp_path):
    git(tmp_path, "init", "-q")
    (tmp_path / "source").mkdir()
    cache = tmp_path / "source" / "official.json"
    cache.write_text("old")
    git(tmp_path, "add", ".")
    git(tmp_path, "-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid",
        "commit", "-qm", "initial")
    deployed = fingerprint(tmp_path)
    cache.write_text("new")
    built = fingerprint(tmp_path)
    git(tmp_path, "add", ".")
    git(tmp_path, "-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid",
        "commit", "-qm", "cache push")
    git(tmp_path, "diff", "--exit-code", "--quiet")
    assert fingerprint(tmp_path) == built != deployed
    # The next scheduled run can skip translation, but must retry deployment.
    deployed = built
    assert fingerprint(tmp_path) == deployed


def test_fingerprint_tracks_actual_input_bytes_not_dist(tmp_path):
    git(tmp_path, "init", "-q")
    (tmp_path / "source").mkdir()
    (tmp_path / "source" / "new.json").write_text("{}")
    first = fingerprint(tmp_path)
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "index.html").write_text("generated")
    assert fingerprint(tmp_path) == first
    git(tmp_path, "add", "source")
    assert fingerprint(tmp_path) == first
    (tmp_path / "source" / "new.json").write_text("[]")
    assert fingerprint(tmp_path) != first
    (tmp_path / "source" / "new.json").unlink()
    assert fingerprint(tmp_path) != first
