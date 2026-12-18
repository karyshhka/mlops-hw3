FROM python:3.12.11-slim-bookworm
WORKDIR /app
ARG TARGETARCH
COPY wheels/${TARGETARCH}/ /wheels/
RUN pip install --no-index /wheels/*.whl && python -c "import llama_cpp"
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1
