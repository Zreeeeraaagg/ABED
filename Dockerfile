FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 ABED_RUNTIME=/srv/data
WORKDIR /srv
COPY requirements-linux.lock .
RUN python -m pip install --no-cache-dir --require-hashes --only-binary=:all: -r requirements-linux.lock && python -m pip check && useradd -u 10001 -m abed && mkdir data && chown abed data
COPY abed/ abed/
COPY static/ static/
COPY assets/timetable.pdf assets/timetable.pdf
COPY bench/__init__.py bench/fixtures.py bench/
COPY ops/__init__.py ops/gateway.py ops/
COPY server.py .
USER abed
CMD ["python","-m","uvicorn","server:app","--host","0.0.0.0","--port","8000","--ws-max-size","32768","--proxy-headers","--forwarded-allow-ips","*","--no-access-log"]
