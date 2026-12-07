FROM python:3.13.5-slim-bookworm@sha256:4c2cf9917bd1cbacc5e9b07320025bdb7cdf2df7b0ceaccb55e9dd7e30987419 AS python
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DJANGO_SETTINGS_MODULE=lc_server.settings

FROM python AS build
WORKDIR /src
COPY README.md LICENSE pyproject.toml ./
COPY labconnect/ ./labconnect/
COPY lc_server/ ./lc_server/
COPY standalone/ ./standalone/
COPY profiles/ ./profiles/
RUN --mount=type=secret,id=build_ca if [ -f /run/secrets/build_ca ]; then export PIP_CERT=/run/secrets/build_ca; fi; python -m pip wheel --no-cache-dir --no-deps . --wheel-dir /wheels

FROM python
WORKDIR /opt/labconnect
COPY deploy/standalone/requirements.lock ./
RUN --mount=type=secret,id=build_ca if [ -f /run/secrets/build_ca ]; then export PIP_CERT=/run/secrets/build_ca; fi; python -m pip install --no-cache-dir --require-hashes -r requirements.lock
RUN --mount=from=build,source=/wheels,target=/wheels python -m pip install --no-index --no-deps /wheels/*.whl && groupadd --gid 10001 labconnect && useradd --uid 10001 --gid 10001 --no-create-home labconnect
USER 10001:10001
EXPOSE 8000
CMD ["gunicorn","lc_server.wsgi:application","--bind","0.0.0.0:8000","--workers","2","--threads","4","--timeout","45"]
