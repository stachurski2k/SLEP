"""Scenariusz end-to-end w przeglądarce: administrator wgrywa film wzorcowy i zakłada lekcję PJM przez
API, uczeń loguje się w interfejsie, otwiera lekcję (ekran startowy z podglądem kamery), ogląda wzorzec z opisem, a po końcu filmu próba
startuje sama i uczeń miga do kamery. Kamerą jest nagranie z data-collection podane
Chromium jako sztuczne urządzenie (--use-file-for-fake-video-capture), więc przechodzi tę samą drogę
co obraz z prawdziwej kamery: strona → WebSocket → model-service → ocena odpowiedzi w backendzie."""
from fractions import Fraction
from pathlib import Path

import cv2
import numpy as np
import pytest
from playwright.sync_api import expect, sync_playwright

from conftest import APP_URL, DATA, FRAME_WIDTH, needs_recordings, recordings

ISOLATED = recordings("isolated")
INSTRUCTIONS = "Pokaż znak tak jak na wzorcu."


def write_y4m(video: Path, target: Path) -> None:
    """Nagranie jako plik Y4M (YUV 4:2:0), który Chromium odtwarza w pętli jako kamerę."""
    capture = cv2.VideoCapture(str(video))
    rate = Fraction(capture.get(cv2.CAP_PROP_FPS) or 30).limit_denominator(1001)
    with open(target, "wb") as out:
        header_written = False
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            height, width = frame.shape[:2]
            if width > FRAME_WIDTH:
                frame = cv2.resize(frame, (FRAME_WIDTH, round(height * FRAME_WIDTH / width) // 2 * 2),
                                   interpolation=cv2.INTER_AREA)
            if not header_written:
                h, w = frame.shape[:2]
                out.write(f"YUV4MPEG2 W{w} H{h} F{rate.numerator}:{rate.denominator} Ip A1:1 C420jpeg\n".encode())
                header_written = True
            out.write(b"FRAME\n" + cv2.cvtColor(frame, cv2.COLOR_BGR2YUV_I420).tobytes())
    capture.release()


def example_video() -> bytes:
    """Sekunda kolorowych klatek jako WebM (VP8), który Chromium odtwarza."""
    path = DATA / "example.webm"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"VP80"), 10, (160, 120))
    for i in range(10):
        writer.write(np.full((120, 160, 3), (25 * i, 80, 200 - 15 * i), np.uint8))
    writer.release()
    data = path.read_bytes()
    path.unlink()
    return data


@pytest.fixture
def lesson(client, admin_headers):
    """Dział PJM z jedną opublikowaną lekcją i jednym ćwiczeniem: zamigaj glosę z nagrania.
    Wzorcem jest krótki syntetyczny film (bez osób) wgrany do MinIO przez panel administratora."""
    row = ISOLATED[0]
    gloss = row["glosses"][0]
    media = client.post("/api/v1/exercises/media", headers=admin_headers,
                        files={"file": ("wzorzec.webm", example_video(), "video/webm")})
    assert media.status_code == 201, media.text
    unit = client.post("/api/v1/units", headers=admin_headers,
                       json={"title": "Test integracyjny", "order": 99, "language": "pjm"}).json()
    lesson = client.post(f"/api/v1/lessons/for-unit/{unit['id']}", headers=admin_headers,
                         json={"title": "Powitania", "description": "", "order": 1}).json()
    exercise = client.post(f"/api/v1/exercises/for-lesson/{lesson['id']}", headers=admin_headers,
                           json={"type": "single", "difficulty": "beginner", "points": 10,
                                 "content": f"Zamigaj {gloss}", "answer": gloss,
                                 "instructions": INSTRUCTIONS,
                                 "media": [media.json()]})
    assert exercise.status_code == 201, exercise.text
    assert client.post(f"/api/v1/lessons/{lesson['id']}/publish", headers=admin_headers).status_code == 200
    yield {"id": lesson["id"], "row": row}
    client.delete(f"/api/v1/units/{unit['id']}", headers=admin_headers)


def register_learner(client, lesson: dict, prefix: str) -> str:
    email = f"{prefix}-{lesson['id'][:8]}@example.com"
    client.post("/api/v1/auth/register",
                json={"email": email, "password": "secret1", "passwordConfirmation": "secret1"}).raise_for_status()
    return email


def log_in(page, email: str) -> None:
    page.goto(f"{APP_URL}/login")
    page.get_by_label("Email").fill(email)
    page.get_by_label("Password", exact=True).fill("secret1")
    page.locator("form button[type=submit]").click()
    page.wait_for_url(lambda url: "/login" not in url)


@needs_recordings(ISOLATED)
def test_learner_signs_to_camera(client, lesson, tmp_path):
    camera = tmp_path / "camera.y4m"
    write_y4m(DATA / lesson["row"]["file"], camera)
    email = register_learner(client, lesson, "e2e")

    with sync_playwright() as p:
        browser = p.chromium.launch(args=[
            "--use-fake-ui-for-media-stream",
            "--use-fake-device-for-media-stream",
            f"--use-file-for-fake-video-capture={camera}",
        ])
        page = browser.new_page(ignore_https_errors=True, viewport={"width": 1280, "height": 800})
        try:
            log_in(page, email)
            page.goto(f"{APP_URL}/lessons/{lesson['id']}")
            # Ekran startowy: podsumowanie lekcji i podgląd kamery; film rusza dopiero po „Start lesson”.
            expect(page.get_by_role("heading", name="Powitania")).to_be_visible()
            expect(page.get_by_text("Keep your hands and upper body in view")).to_be_visible()
            page.get_by_role("button", name="Start lesson").click()
            # Krok 1: film wzorcowy z opisem gra raz; po jego końcu odliczanie i próba startuje sama,
            # bez klikania „My turn” ani nagrywania.
            expect(page.get_by_text(INSTRUCTIONS)).to_be_visible()
            expect(page.get_by_text("Your turn in")).to_be_visible(timeout=15_000)
            expect(page.get_by_text("Now it's your turn")).to_be_visible(timeout=15_000)
            expect(page.get_by_text("Correct sign!").or_(page.get_by_text("Congratulations!"))).to_be_visible(
                timeout=60_000)
        except Exception:
            page.screenshot(path=str(Path(__file__).parent / "data" / "e2e-failure.png"))
            raise
        finally:
            browser.close()


@needs_recordings(ISOLATED)
def test_lesson_waits_for_camera_permission(client, lesson):
    """Odmowa dostępu do kamery: lekcji nie da się zacząć, a strona mówi, jak to naprawić. Zgoda nadana
    później (jak ikoną w pasku adresu) włącza kamerę bez przeładowania strony."""
    email = register_learner(client, lesson, "e2e-camera")
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"])
        context = browser.new_context(ignore_https_errors=True, viewport={"width": 1280, "height": 800})
        # Chromium bez okna nie umie odmówić jak po kliknięciu „Block”, więc do czasu zgody (stan
        # uprawnienia „granted”) getUserMedia odrzuca prośbę tym samym błędem co przeglądarka.
        context.add_init_script("""
            const original = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
            navigator.mediaDevices.getUserMedia = async (constraints) => {
                const { state } = await navigator.permissions.query({ name: 'camera' });
                if (state !== 'granted') throw new DOMException('Permission denied', 'NotAllowedError');
                return original(constraints);
            };
        """)
        page = context.new_page()
        try:
            log_in(page, email)
            page.goto(f"{APP_URL}/lessons/{lesson['id']}")
            expect(page.get_by_text("Camera access is blocked")).to_be_visible()
            expect(page.get_by_role("button", name="Start lesson")).to_be_disabled()

            context.grant_permissions(["camera"], origin=APP_URL)
            expect(page.get_by_text("Keep your hands and upper body in view")).to_be_visible(timeout=10_000)
            expect(page.get_by_role("button", name="Start lesson")).to_be_enabled()
        except Exception:
            page.screenshot(path=str(Path(__file__).parent / "data" / "e2e-camera-failure.png"))
            raise
        finally:
            browser.close()
