# Campus AI backend: FastAPI with ALL existing services in one process (service-based, not microservices).
# Multi-arch base image: runs natively as linux/arm64 on Apple Silicon (Docker Desktop) and as amd64 elsewhere.
#
# Built to survive slow or unstable internet:
#  * no apt-get step (headless OpenCV needs no system graphics libraries);
#  * big downloads are split into separate steps, so a failed build resumes after the last finished step;
#  * a pip download cache is kept between builds (--mount=type=cache), so finished wheels are not downloaded again;
#  * long timeouts, retries and resumable downloads for pip.
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_DEFAULT_TIMEOUT=120 \
    PIP_RETRIES=10 \
    DEEPFACE_HOME=/models \
    YOLO_CONFIG_DIR=/tmp/ultralytics \
    TF_CPP_MIN_LOG_LEVEL=2

WORKDIR /app

# pip >= 25.1 can resume interrupted downloads.
RUN --mount=type=cache,target=/root/.cache/pip pip install "pip>=25.1"
ENV PIP_RESUME_RETRIES=10

# 1) numpy first (TensorFlow, PyTorch and OpenCV share it; <2 as in requirements.txt).
RUN --mount=type=cache,target=/root/.cache/pip pip install "numpy<2"

# 2) CPU-only PyTorch: Docker on macOS cannot use the Apple GPU, and this avoids multi-GB CUDA wheels.
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --index-url https://download.pytorch.org/whl/cpu torch==2.5.1 torchvision==0.20.1

# 3) TensorFlow for DeepFace (RetinaFace + ArcFace).
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install "numpy<2" "tensorflow>=2.16,<2.19" "tf-keras>=2.16,<2.19"

# 4) Everything else, then swap OpenCV for the headless build (same cv2 API, no libGL needed).
COPY requirements.txt .
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -r requirements.txt \
 && pip uninstall -y opencv-python \
 && pip install --no-deps --force-reinstall "opencv-python-headless>=4.9,<5" \
 && python -c "import cv2, numpy; print('OpenCV', cv2.__version__, 'numpy', numpy.__version__)"

# Application code only. Datasets, photos, model weights, outputs and the database are mounted
# as volumes by docker-compose.yml, so they are never baked into the image.
COPY server ./server
COPY scripts ./scripts
COPY training ./training
COPY tests ./tests
RUN mkdir -p datasets weights outputs uploads storage /models/.deepface

EXPOSE 8001
CMD ["python", "-m", "uvicorn", "server.main:app", "--host", "0.0.0.0", "--port", "8001"]
