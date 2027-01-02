"""Wspólne elementy testów integracyjnych: adres aplikacji, oczekiwanie na modele, nagrania z DC
i klient strumienia, który wysyła klatki tak jak strona lekcji (`useFrameStream.ts`)."""
import asyncio
import json
import os
import ssl
import time
from pathlib import Path

import cv2
import httpx
import pytest
from websockets.asyncio.client import connect

APP_URL = os.environ.get("APP_URL", "https://language-learning-frontend")
DATA = Path(__file__).resolve().parent / "data"
PJM_GLOSSES = {"dzień", "dobry", "do", "widzieć", "dziękuje", "proszę", "przepraszam"}  # nazwy klas jak w DC
ADMIN = {"email": "admin@admin.pl", "password": "admin"}  # domyślne konto świeżej bazy testowej

# Jak w useFrameStream.ts: szerokość klatki, jakość JPEG i najmniejszy odstęp między klatkami.
FRAME_WIDTH = 640
JPEG_QUALITY = 70
MIN_FRAME_S = 0.066
TAIL_S = 1.5  # po końcu nagrania kamera nadal pokazuje ostatnią klatkę


def http() -> httpx.Client:
    # Frontend ma certyfikat self-signed, tak jak w środowisku deweloperskim.
    return httpx.Client(base_url=APP_URL, verify=False, timeout=120)


@pytest.fixture(scope="session")
def client():
    with http() as c:
        deadline = time.monotonic() + 600
        while True:  # pierwszy start model-service pobiera modele z wydania GitHub
            try:
                health = c.get("/model-service/api/v1/health").json()
                if set(health["languages"]) >= {"pjm", "asl"}:
                    break
            except (httpx.HTTPError, ValueError):
                pass
            if time.monotonic() > deadline:
                pytest.fail("model-service nie wczytał modeli pjm i asl w 10 minut")
            time.sleep(3)
        yield c


def login(client: httpx.Client, email: str, password: str) -> dict:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    response.raise_for_status()
    return {"Authorization": f"Bearer {response.json()['tokens']['accessToken']}"}


@pytest.fixture(scope="session")
def admin_headers(client) -> dict:
    return login(client, **ADMIN)


@pytest.fixture(scope="session")
def user_headers(client) -> dict:
    email = f"learner-{int(time.time())}@example.com"
    response = client.post("/api/v1/auth/register",
                           json={"email": email, "password": "secret1", "passwordConfirmation": "secret1"})
    response.raise_for_status()
    return login(client, email, "secret1")


def recordings(kind: str) -> list[dict]:
    """Nagrania pobrane przez fetch_videos.py; bez nich testy na nagraniach są pomijane."""
    index = DATA / "videos.json"
    if not index.exists():
        return []
    return [row for row in json.loads(index.read_text()) if row["kind"] == kind]


def recording_param(row: dict):
    return pytest.param(row, id=f"{row['id']}-{'-'.join(row['glosses'])}")


def needs_recordings(rows: list[dict]):
    return pytest.mark.skipif(not rows, reason="brak nagrań; uruchom tests/integration/fetch_videos.py")


def read_frames(path: Path) -> tuple[list[bytes], float]:
    """Klatki nagrania jako JPEG o szerokości 640 px oraz liczba klatek na sekundę."""
    capture = cv2.VideoCapture(str(path))
    fps = capture.get(cv2.CAP_PROP_FPS) or 30.0
    frames = []
    while True:
        ok, frame = capture.read()
        if not ok:
            break
        height, width = frame.shape[:2]
        if width > FRAME_WIDTH:
            frame = cv2.resize(frame, (FRAME_WIDTH, round(height * FRAME_WIDTH / width)), interpolation=cv2.INTER_AREA)
        frames.append(cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])[1].tobytes())
    capture.release()
    return frames, fps


def stream_url(language: str) -> str:
    return f"{APP_URL.replace('https://', 'wss://')}/model-service/api/v1/frames/stream?language={language}"


def insecure_ssl() -> ssl.SSLContext:
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    return context


async def stream_frames(frames: list[bytes], fps: float, language: str = "pjm", max_fps: float | None = None) -> dict:
    """Odtwarza nagranie w czasie rzeczywistym jak kamera: wysyła klatkę widoczną w danej chwili,
    następną dopiero po odpowiedzi serwera i nie częściej niż co 66 ms. ``max_fps`` dodatkowo ogranicza
    tempo, jak wolne łącze (strona wysyła wtedy rzadziej). Zwraca decyzje z czasem."""
    min_interval = max(MIN_FRAME_S, 1.0 / max_fps) if max_fps else MIN_FRAME_S
    decisions, sent, hands = [], 0, 0
    async with connect(stream_url(language), ssl=insecure_ssl(), origin=APP_URL, max_size=None) as socket:
        assert json.loads(await socket.recv())["type"] == "ready"
        duration = len(frames) / fps
        start = last = time.monotonic()
        last -= min_interval
        while True:
            wait = min_interval - (time.monotonic() - last)
            if wait > 0:
                await asyncio.sleep(wait)
            t = time.monotonic() - start
            if t > duration + TAIL_S:
                break
            last = time.monotonic()
            await socket.send(frames[min(int(t * fps), len(frames) - 1)])
            reply = json.loads(await socket.recv())
            assert reply["type"] == "frame_received"
            sent += 1
            hands += reply["hand_detected"]
            if reply["prediction"]:
                decisions.append((round(t, 2), reply["prediction"]["label"]))
    return {"decisions": decisions, "labels": [label for _, label in decisions], "frames_sent": sent,
            "hand_frames": hands, "fps_sent": sent / (duration + TAIL_S)}


def word_error_rate(reference: list[str], hypothesis: list[str]) -> float:
    """(zamiany + usunięcia + wstawienia) / długość wzorca, jak w ocenie rozpoznawania ciągłego."""
    rows = len(reference) + 1
    cols = len(hypothesis) + 1
    d = [[0] * cols for _ in range(rows)]
    for i in range(rows):
        d[i][0] = i
    for j in range(cols):
        d[0][j] = j
    for i in range(1, rows):
        for j in range(1, cols):
            cost = reference[i - 1] != hypothesis[j - 1]
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost)
    return d[-1][-1] / len(reference)
