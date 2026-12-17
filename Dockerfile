FROM python:3.11-slim
WORKDIR /app
# the code editor compiles and runs Java, JavaScript, C and C++ (Python is the app's own)
RUN apt-get update && apt-get install -y --no-install-recommends default-jdk-headless nodejs build-essential && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV GRADIO_SERVER_NAME=0.0.0.0 GRADIO_ANALYTICS_ENABLED=False PYTHONUNBUFFERED=1
EXPOSE 7860
CMD ["python", "app.py"]
