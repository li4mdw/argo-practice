# The base image is pinned by digest, so every build starts from the same Python.
FROM python:3.13-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f

WORKDIR /app

# Copied before app.py so Docker can reuse this layer when only the code changes.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py .

# Run as an ordinary user, not root.
USER 1000

# 0.0.0.0 accepts connections from outside the container. 127.0.0.1 would not.
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "app:error"]
