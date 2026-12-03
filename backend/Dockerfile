FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/root/.cache/huggingface

# OpenCV / PaddleOCR / Docling system libraries
RUN apt-get update && apt-get install -y --no-install-recommends \
        libgl1 libglib2.0-0 libgomp1 libsm6 libxext6 libxrender1 curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Dependencies are fully pinned in requirements.lock.txt (resolved with uv for linux/py3.11,
# CPU-only torch). Installing from the lock skips dependency resolution entirely.
COPY requirements.txt requirements.lock.txt ./
RUN pip install uv==0.13.12 \
    && uv pip install --system --no-cache \
        --extra-index-url https://download.pytorch.org/whl/cpu --index-strategy unsafe-best-match \
        -r requirements.lock.txt \
    # PaddleX pins opencv-contrib-python while Docling's rapidocr pulls opencv-python-headless;
    # both write the same cv2 package. Replace them with one build that serves both.
    && uv pip uninstall --system opencv-python-headless opencv-contrib-python \
    && uv pip install --system --no-cache --no-deps opencv-contrib-python-headless==4.10.0.84 \
    && python -c "import cv2; print('cv2', cv2.__version__)" \
    && python -m spacy download en_core_web_sm

# PaddleX refuses to build OCR pipelines unless a distribution literally named
# "opencv-contrib-python" is installed. Register the headless build above (same cv2 module)
# under that name, then fail the build if PaddleX still reports missing OCR dependencies.
RUN SP="$(python -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')" \
    && CV="$(python -c 'import importlib.metadata as m; print(m.version("opencv-contrib-python-headless"))')" \
    && D="$SP/opencv_contrib_python-$CV.dist-info" && mkdir -p "$D" \
    && printf 'Metadata-Version: 2.1\nName: opencv-contrib-python\nVersion: %s\nSummary: Alias of opencv-contrib-python-headless (same cv2 module)\n' "$CV" > "$D/METADATA" \
    && printf 'docintel-alias\n' > "$D/INSTALLER" && : > "$D/RECORD" \
    && PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True python -c "from paddlex.utils.deps import is_extra_available as ok; assert ok('ocr-core'), 'PaddleX OCR deps missing'; print('paddlex ocr-core: OK')"

# MySQL/MariaDB and SQL Server drivers for live SQL datasets (own layer: the big layer above stays cached)
COPY requirements.drivers.txt ./
RUN uv pip install --system --no-cache -r requirements.drivers.txt \
    && python -c "import pymysql, pymssql; print('sql drivers: OK')"

COPY . .

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
