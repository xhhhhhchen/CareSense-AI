FROM nvidia/cuda:12.0.0-cudnn8-runtime-ubuntu22.04

WORKDIR /app

# Install system dependencies, python3, pip, python3-dev
RUN apt-get update && apt-get install -y \
    python3 \
    python3-pip \
    python3-dev \
    build-essential \
    libpq-dev \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy backend requirements and install
COPY ./backend/requirements.txt /app/requirements.txt
RUN python3 -m pip install --no-cache-dir -r /app/requirements.txt

# Set PYTHONPATH so python can resolve modules correctly
ENV PYTHONPATH="/app/backend:/app/interview-analysis-agent"

# Copy code
COPY ./backend /app/backend
COPY ./interview-analysis-agent /app/interview-analysis-agent

WORKDIR /app/backend

EXPOSE 8000

CMD ["python3", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
