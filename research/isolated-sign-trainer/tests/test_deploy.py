import io
import json
import zipfile

import pytest

from isolated_sign_trainer import deploy


@pytest.fixture
def package(tmp_path):
    root = tmp_path / "pkg"
    for name in deploy.PACKAGE_FILES:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(b"x")
    (root / "manifest.json").write_text(json.dumps({"language": "pjm", "encoder_model": "transformer"}))
    return root


def test_zip_has_exactly_the_package_files(package):
    language, archive = deploy.resolve_package(str(package))
    assert language == "pjm" and archive.name == "pjm.zip"
    with zipfile.ZipFile(archive) as zf:
        assert sorted(zf.namelist()) == sorted(deploy.PACKAGE_FILES)
    assert deploy.resolve_package(str(archive)) == ("pjm", archive)


def test_package_without_language_is_rejected(package):
    (package / "manifest.json").write_text(json.dumps({"encoder_model": "transformer"}))
    with pytest.raises(ValueError, match="--language"):
        deploy.resolve_package(str(package))


def test_upload_sends_put_with_token(package, monkeypatch):
    sent = {}

    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def fake_urlopen(request, timeout):
        sent.update(url=request.full_url, method=request.get_method(), headers=dict(request.header_items()),
                    body=request.data)
        return Response(json.dumps({"num_classes": 7}).encode())

    monkeypatch.setattr(deploy.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setenv(deploy.TOKEN_ENV, "t0ken")
    deploy.upload(str(package), "http://localhost:5001/")
    assert sent["url"] == "http://localhost:5001/api/v1/models/pjm" and sent["method"] == "PUT"
    assert sent["headers"]["Authorization"] == "Bearer t0ken"
    assert b'name="package"; filename="pjm.zip"' in sent["body"]


def test_upload_without_token_stops(package, monkeypatch):
    monkeypatch.delenv(deploy.TOKEN_ENV, raising=False)
    with pytest.raises(SystemExit):
        deploy.upload(str(package), "http://localhost:5001")


def test_release_creates_then_uploads(package, monkeypatch):
    calls = []

    class Done:
        returncode = 1

    def fake_run(args, **kwargs):
        calls.append(args)
        return Done()

    monkeypatch.setattr(deploy.subprocess, "run", fake_run)
    deploy.release(str(package), "owner/repo")
    assert calls[0][:3] == ["gh", "release", "view"]
    assert calls[1][:3] == ["gh", "release", "create"]
    assert calls[2][:4] == ["gh", "release", "upload", "models"] and "--clobber" in calls[2]
