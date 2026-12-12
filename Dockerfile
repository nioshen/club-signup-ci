# 把網站包成 Docker 映像檔：任何裝了 Docker 的電腦或雲端都能用同樣的方式執行
# 建立：docker build -t club-signup:13 .
# 執行：docker run --rm -p 8000:8000 club-signup:13   → 開 http://127.0.0.1:8000
FROM python:3.13-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8000

# 先複製 requirements.txt 再安裝：程式改了但套件沒變時，這一層可以直接用快取
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

# 不用 root 執行，比較安全
RUN useradd --create-home appuser && chown -R appuser /app
USER appuser

EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request,os; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/health')"
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
