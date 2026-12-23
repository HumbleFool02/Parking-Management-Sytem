# One image for both services. The detector pulls in PyTorch (CPU), so the
# first build takes a few minutes.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt requirements-detector.txt ./
# CPU-only PyTorch keeps the image a fraction of the CUDA size.
RUN pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu \
    && pip install -r requirements-detector.txt \
    && pip uninstall -y opencv-python && pip install opencv-python-headless

COPY . .
# Run as an unprivileged user that owns only the runtime folders.
RUN useradd --create-home --uid 1000 parkezy \
    && mkdir -p instance data weights \
    && chown -R parkezy:parkezy instance data weights
USER parkezy
EXPOSE 5000
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "2", "wsgi:app"]
