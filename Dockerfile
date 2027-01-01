FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -U -r requirements.txt
COPY server.py index.html ./
ENV PYTHONUNBUFFERED=1
# Không đặt PASSWORD thì server chỉ nghe nội bộ, không ai vào được từ ngoài
CMD ["python", "server.py"]
