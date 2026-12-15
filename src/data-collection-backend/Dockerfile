FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

# 1. Install system libs AND curl
RUN apt-get update && apt-get install -y \
    curl \
    libgl1 \
    libglib2.0-0 \
    libxcb1 \
    libxext6 \
    libxrender1 \
    libgles2 \
    libegl1 \
    libdbus-1-3 \
    && rm -rf /var/lib/apt/lists/*

# 2. Setup user and directories
RUN groupadd --system --gid 999 nonroot \
    && useradd --system --gid 999 --uid 999 --create-home nonroot
RUN mkdir -p /app/models && chown -R nonroot:nonroot /app/models
# Worker scratch space for videos, landmark files and export zips. It lives in the container
# (no volume), so leftovers of failed tasks disappear when the container is recreated.
RUN mkdir -p /tmp-dir && chown nonroot:nonroot /tmp-dir

# 3. Download the models as ROOT (so curl works) but save to the owned folder. The same hand and
#    pose models as research/test_version/MediapipeModels and the model service.
RUN curl -fL https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task \
    -o /app/models/hand_landmarker.task \
    && curl -fL https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/latest/pose_landmarker_full.task \
    -o /app/models/pose_landmarker_full.task \
    && chown nonroot:nonroot /app/models/*.task

WORKDIR /app

# UV Settings
ENV UV_COMPILE_BYTECODE=1
ENV UV_LINK_MODE=copy
ENV UV_NO_DEV=1
ENV TMP_DIR=/tmp-dir

# 4. Install dependencies
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project

# 5. Copy source code
COPY --chown=nonroot:nonroot . /app

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked

ENV PATH="/app/.venv/bin:$PATH"

ENTRYPOINT []

# 6. Final switch to non-root
USER nonroot