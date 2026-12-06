# Must stay on Python 3.12: Pillow 13.0.0 (no known advisories) needs 3.11+; 3.10 would resolve
# Pillow 11.3.0. See docs/SECURITY.md s12.
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY requirements/base.txt requirements/base.txt
RUN pip install --require-hashes -r requirements/base.txt
COPY . .
RUN useradd --system --uid 10001 app && chown -R app /app
USER app
EXPOSE 8000
# Workers are settable because a 0.5 GB instance (a free PaaS plan) cannot hold the default three.
# Unset means 3, exactly as before.
ENV GUNICORN_WORKERS=3
# Migrate and create the cache table, then serve. Reference data and demo users are explicit
# commands (make seed / make seed-demo), never run on start-up.
# Server settings (bind, workers, the access-log format that keeps patient data out of the log)
# live in gunicorn.conf.py next to this file.
CMD ["sh", "-c", "python manage.py migrate --noinput && python manage.py createcachetable && exec gunicorn -c gunicorn.conf.py config.wsgi:application"]
