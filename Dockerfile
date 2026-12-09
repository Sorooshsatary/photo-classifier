FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --upgrade pip \
    && pip install torch==2.7.0+cpu torchvision==0.22.0+cpu \
        --extra-index-url https://download.pytorch.org/whl/cpu \
    && pip install -r requirements.txt

COPY server.py model_engine.py competition.py accounts.py passwords.xlsx ./
COPY static ./static

RUN mkdir -p dataset dataset_groups models userdata data all-photo test \
    && mkdir -p dataset/class_0 dataset/class_1 dataset/class_2

EXPOSE 7860

CMD ["python", "-m", "uvicorn", "server:app", "--host", "0.0.0.0", "--port", "7860"]
