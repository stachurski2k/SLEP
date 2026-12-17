# Nagrywanie (Playwright w Xvfb, ffmpeg x11grab), lektor (edge-tts) i montaż (Remotion) w jednym obrazie.
FROM mcr.microsoft.com/playwright:v1.65.1-noble

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg xvfb python3-pip fonts-inter \
    && rm -rf /var/lib/apt/lists/* \
    && pip3 install --no-cache-dir --break-system-packages edge-tts==7.4.2 pyyaml==6.0.2
