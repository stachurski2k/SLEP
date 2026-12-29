"""fetch na atrapie API data-collection (te same ścieżki i pola co backend)."""
import io
import json
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import pytest

from isolated_sign_trainer.fetch import DCError, fetch


def _sequences_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for video in range(3):
            arr = io.BytesIO()
            np.save(arr, np.full((40, 225), 0.5, dtype=np.float32))
            z.writestr(f"sequences/{video}/landmarks.npy", arr.getvalue())
            clips = [{"clip_id": 10 * video + i, "gloss": label, "start_frame": 20 * i, "end_frame": 20 * i + 19,
                      "start_s": None, "end_s": None} for i, label in enumerate(("dzień", "dobry"))]
            z.writestr(f"sequences/{video}/clips.json", json.dumps(
                {"video_id": video, "video_name": "v", "frame_count": 40, "fps": 30, "clips": clips}))
    return buf.getvalue()


@pytest.fixture
def dc_server():
    state = {"polls": 0, "logged_out": False, "export_body": None, "auth": [], "format": "sequences"}
    payload = _sequences_zip()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _json(self, code, body):
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _body(self):
            return json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")

        def do_POST(self):
            body = self._body()
            if self.path == "/api/v1/auth/login":
                if body == {"email": "a@b.pl", "password": "tajne"}:
                    return self._json(200, {"access_token": "AT", "refresh_token": "RT", "user": {}})
                return self._json(401, {"detail": "Invalid credentials"})
            state["auth"].append(self.headers.get("Authorization"))
            if self.path == "/api/v1/auth/logout":
                state["logged_out"] = body == {"refresh_token": "RT"}
                self.send_response(204)
                self.end_headers()
                return None
            if self.path == "/api/v1/export-dataset-jobs/":
                state["export_body"] = body
                return self._json(200, {"id": 7, "status": "in_queue", "format": state["format"],
                                        "error_message": None})
            return self._json(404, {})

        def do_GET(self):
            if self.path.startswith("/slep-bucket/"):
                assert self.headers.get("Authorization") is None
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return None
            state["auth"].append(self.headers.get("Authorization"))
            if self.path.startswith("/api/v1/datasets/"):
                return self._json(200, [{"id": 2, "name": "PL"}, {"id": 6, "name": "TEST"}])
            if self.path == "/api/v1/export-dataset-jobs/7":
                state["polls"] += 1
                status = "done" if state["polls"] >= 2 else "processing"
                return self._json(200, {"id": 7, "status": status, "error_message": None})
            if self.path == "/api/v1/export-dataset-jobs/7/download-url":
                return self._json(200, {"url": "/slep-bucket/exports/dataset_2_export_9_sequences.zip?sig=x"})
            return self._json(404, {})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", state
    server.shutdown()


def test_fetch_creates_new_export_and_downloads(dc_server, tmp_path, monkeypatch):
    url, state = dc_server
    monkeypatch.setenv("DC_EMAIL", "a@b.pl")
    monkeypatch.setenv("DC_PASSWORD", "tajne")
    monkeypatch.setattr("isolated_sign_trainer.fetch.time.sleep", lambda s: None)
    target = fetch("pl", str(tmp_path / "dc"), base_url=url)
    assert target.exists() and target.name.startswith("PL-") and target.name.endswith("export7_sequences.zip")
    assert state["export_body"] == {"original_dataset_id": 2}
    assert state["polls"] == 2
    assert set(state["auth"]) == {"Bearer AT"}
    assert state["logged_out"]


def test_fetch_wrong_password(dc_server, tmp_path, monkeypatch):
    url, _ = dc_server
    monkeypatch.setenv("DC_EMAIL", "a@b.pl")
    monkeypatch.setenv("DC_PASSWORD", "zle")
    with pytest.raises(DCError, match="401"):
        fetch("PL", str(tmp_path), base_url=url)


def test_fetch_unknown_dataset(dc_server, tmp_path, monkeypatch):
    url, state = dc_server
    monkeypatch.setenv("DC_EMAIL", "a@b.pl")
    monkeypatch.setenv("DC_PASSWORD", "tajne")
    with pytest.raises(DCError, match="dostępne: 2: PL, 6: TEST"):
        fetch("ASL", str(tmp_path), base_url=url)
    assert state["logged_out"]


def test_fetch_rejects_an_older_data_collection(dc_server, tmp_path, monkeypatch):
    url, state = dc_server
    state["format"] = "raw"
    monkeypatch.setenv("DC_EMAIL", "a@b.pl")
    monkeypatch.setenv("DC_PASSWORD", "tajne")
    with pytest.raises(DCError, match="zaktualizuj DC"):
        fetch("PL", str(tmp_path), base_url=url)
    assert state["logged_out"]
