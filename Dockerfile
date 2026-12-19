FROM python:3.11-slim

# The id the app runs as. It should match the user that owns ./data on the host (1000 is the first user on Ubuntu and Amazon Linux).
ARG APP_UID=1000

WORKDIR /app

# the code editor compiles and runs Java, JavaScript, C and C++ (Python is the app's own)
RUN apt-get update \
    && apt-get install -y --no-install-recommends default-jdk-headless nodejs build-essential \
    && rm -rf /var/lib/apt/lists/*

# dependencies first, so a code-only change reuses this layer
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# run as a normal user: the app executes candidates' code, so it should not be root inside the container
RUN useradd --create-home --uid ${APP_UID} app \
    && mkdir -p /app/data /app/sessions /app/resume /app/logs \
    && chown -R app /app
COPY --chown=app . .
USER app

ENV GRADIO_SERVER_NAME=0.0.0.0 GRADIO_ANALYTICS_ENABLED=False PYTHONUNBUFFERED=1
EXPOSE 7860

# the sign-in page needs no account, so it answers whenever the server is up
HEALTHCHECK --interval=30s --timeout=5s --start-period=90s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:7860/login', timeout=4)"

CMD ["python", "app.py"]
