FROM python:3.14-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -m reader && mkdir /data && chown reader /data
COPY app.py insights.py locations.py .
COPY templates templates
COPY static static
ENV NEWS_DB=/data/news.db PORT=5000 PYTHONDONTWRITEBYTECODE=1
USER reader
EXPOSE 5000
CMD ["python","app.py"]
