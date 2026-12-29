# Testy integracyjne: pytest, klient HTTP i WebSocket, OpenCV do odczytu nagrań i Chromium (Playwright).
FROM mcr.microsoft.com/playwright:v1.65.1-noble

RUN apt-get update && apt-get install -y --no-install-recommends python3-pip \
    && rm -rf /var/lib/apt/lists/* \
    && pip3 install --no-cache-dir --break-system-packages \
        playwright==1.65.1 pytest==8.4.2 httpx==0.28.1 websockets==15.0.1 \
        opencv-python-headless==4.12.0.88 numpy==2.2.6 \
    && python3 -m playwright install chromium

ENV PYTHONDONTWRITEBYTECODE=1
