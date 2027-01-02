"""Interfejs language-learning ↔ model-service: te same adresy (przez nginx frontendu), które
wywołuje strona lekcji, prawdziwe modele z wydania GitHub i prawdziwe nagrania PJM z data-collection."""
import asyncio
import json

import numpy as np
import cv2
import pytest
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

from conftest import (APP_URL, DATA, PJM_GLOSSES, insecure_ssl, needs_recordings, read_frames,
                      recording_param, recordings, stream_frames, stream_url, word_error_rate)

ISOLATED = recordings("isolated")
SEQUENCES = recordings("sequence")


def test_models_loaded_from_release(client, admin_headers):
    # Tę listę pokazuje panel administratora (backend LL pyta model-service).
    rows = {row["language"]: row for row in client.get("/api/v1/models", headers=admin_headers).json()}
    assert rows["pjm"]["loaded"] and rows["asl"]["loaded"]
    assert rows["pjm"]["manifest"]["encoder_model"] == "transformer"


def test_lesson_reads_classes_of_its_language(client):
    pjm = client.get("/model-service/api/v1/models/pjm/classes")
    asl = client.get("/model-service/api/v1/models/asl/classes")
    assert pjm.status_code == asl.status_code == 200
    assert set(pjm.json()) == PJM_GLOSSES
    assert len(asl.json()) == 32


def test_frontend_cannot_change_models(client):
    # nginx frontendu przepuszcza do modeli tylko GET; zmiany idą przez backend z tokenem.
    response = client.post("/model-service/api/v1/models/factory-reset")
    assert response.status_code == 403


def test_predict_requires_known_language(client):
    response = client.post("/model-service/api/v1/predict?language=xyz",
                           files={"video": ("gesture.webm", b"\x1a\x45\xdf\xa3", "video/webm")})
    assert response.status_code == 400


@needs_recordings(ISOLATED)
@pytest.mark.parametrize("row", [recording_param(r) for r in ISOLATED])
def test_predict_recorded_sign(client, row):
    """Nagranie przesłane w całości (POST /predict) daje glosę z anotacji."""
    with open(DATA / row["file"], "rb") as video:
        response = client.post("/model-service/api/v1/predict?language=pjm",
                               files={"video": ("gesture.mp4", video, "video/mp4")})
    assert response.status_code == 200, response.text
    assert response.json()["label"] == row["glosses"][0]


@needs_recordings(ISOLATED)
@pytest.mark.parametrize("row", [recording_param(r) for r in ISOLATED])
def test_stream_recorded_sign(client, row):
    """Nagranie odtwarzane jak kamera przez WebSocket: każda decyzja to glosa z anotacji.

    Klipy zbioru PL są krótkie i ciasno przycięte (2-3 s, część w 10-20 kl./s), a decyzja okna wymaga
    ok. 1,7 s migania (okno 1,2 s i 3 zgodne oceny z 4 co 0,16 s), więc część z nich kończy się bez
    decyzji. To, że decyzja zapada, sprawdzają sekwencje i scenariusz w przeglądarce."""
    frames, fps = read_frames(DATA / row["file"])
    result = asyncio.run(stream_frames(frames, fps))
    print(row["id"], row["glosses"], result["decisions"], f"{result['fps_sent']:.1f} kl./s")
    assert result["hand_frames"] > 0
    assert set(result["labels"]) <= set(row["glosses"])


@needs_recordings(SEQUENCES)
@pytest.mark.parametrize("row", [recording_param(r) for r in SEQUENCES])
def test_stream_sign_sequence(client, row):
    """Kilka glos pod rząd: decyzje w kolejności anotacji (WER jak w rozdziale o rozpoznawaniu ciągłym)."""
    frames, fps = read_frames(DATA / row["file"])
    result = asyncio.run(stream_frames(frames, fps))
    wer = word_error_rate(row["glosses"], result["labels"])
    print(row["id"], row["glosses"], result["decisions"], f"WER {wer:.2f}", f"{result['fps_sent']:.1f} kl./s")
    assert wer <= 0.34


# Tempa strumienia jak przy wolnym łączu. MediaPipe działa na serwerze na każdej wysłanej klatce, więc
# wynik obejmuje też śledzenie dłoni przy rzadkich klatkach (w odróżnieniu od oceny na gotowych punktach).
STREAM_RATES = [2, 3, 5, 7.5, 10, 12.5]
MIN_STREAM_RATE = 7.5  # od tego tempa sekwencje mają WER jak przy pełnym tempie (rozdział 7 pracy)


@needs_recordings(SEQUENCES)
@pytest.mark.parametrize("rate", STREAM_RATES)
def test_stream_rate_limit(client, rate):
    """Sekwencje glos przy ograniczonym tempie: WER wszystkich nagrań razem, zapisany do data/stream-rate.json.
    Od MIN_STREAM_RATE rozpoznawanie ma działać; niższe tempa są tylko mierzone (przy 2-3 kl./s decyzji
    praktycznie nie ma)."""
    errors = glosses = decisions = 0
    sent = []
    for row in SEQUENCES:
        frames, fps = read_frames(DATA / row["file"])
        result = asyncio.run(stream_frames(frames, fps, max_fps=rate))
        errors += round(word_error_rate(row["glosses"], result["labels"]) * len(row["glosses"]))
        glosses += len(row["glosses"])
        decisions += len(result["labels"])
        sent.append(result["fps_sent"])
    wer = errors / glosses
    print(f"{rate} kl./s: WER {wer:.2f}, decyzje {decisions}/{glosses}, wysłane {np.mean(sent):.1f} kl./s")
    path = DATA / "stream-rate.json"
    results = json.loads(path.read_text()) if path.exists() else {}
    results[f"{rate:g}"] = {"wer": wer, "errors": errors, "glosses": glosses, "decisions": decisions,
                            "fps_sent": float(np.mean(sent))}
    path.write_text(json.dumps(results, indent=1))
    assert np.mean(sent) <= rate * 1.05
    if rate >= MIN_STREAM_RATE:
        assert wer <= 0.34


def test_stream_without_hands_gives_no_decision(client):
    """5 s obrazu bez osoby: żadnej decyzji i żadnej wykrytej dłoni."""
    rng = np.random.default_rng(0)
    frames = []
    for _ in range(75):
        noise = rng.integers(90, 110, size=(360, 640, 3), dtype=np.uint8)
        frames.append(cv2.imencode(".jpg", noise, [cv2.IMWRITE_JPEG_QUALITY, 70])[1].tobytes())
    result = asyncio.run(stream_frames(frames, 15.0))
    assert result["frames_sent"] > 30
    assert result["hand_frames"] == 0
    assert result["decisions"] == []


def test_stream_rejects_unknown_language():
    async def run():
        async with connect(stream_url("xyz"), ssl=insecure_ssl(), origin=APP_URL) as socket:
            message = json.loads(await socket.recv())
            with pytest.raises(ConnectionClosed):
                await socket.recv()
            return message
    message = asyncio.run(run())
    assert message["type"] == "error"


def test_stream_rejects_foreign_origin():
    async def run():
        async with connect(stream_url("pjm"), ssl=insecure_ssl(), origin="https://evil.example") as socket:
            await socket.recv()
    with pytest.raises(Exception):  # zamknięcie 1008 albo odmowa handshake
        asyncio.run(run())
