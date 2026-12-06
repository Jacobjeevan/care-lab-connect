FROM node:24.22.3-bookworm-slim@sha256:873f586f3794f52281bd039bf02c048a0be08fde619338f9941bad1eb6b34530 AS console
WORKDIR /ui
COPY frontend/package*.json ./
RUN --mount=type=secret,id=build_ca if [ -f /run/secrets/build_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/build_ca; fi; npm install -g npm@11.19.1 --no-audit --no-fund && npm ci --no-audit --no-fund
COPY frontend/ ./
COPY profiles/ /profiles/
RUN npm run build:standalone

FROM python:3.13.5-slim-bookworm@sha256:4c2cf9917bd1cbacc5e9b07320025bdb7cdf2df7b0ceaccb55e9dd7e30987419
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DJANGO_SETTINGS_MODULE=lc_server.settings LABCONNECT_UI_DIR=/opt/labconnect/ui
WORKDIR /opt/labconnect
COPY deploy/standalone/requirements.lock ./
RUN --mount=type=secret,id=build_ca if [ -f /run/secrets/build_ca ]; then export PIP_CERT=/run/secrets/build_ca; fi; python -m pip install --no-cache-dir --require-hashes -r requirements.lock
COPY README.md LICENSE pyproject.toml ./
COPY labconnect/ ./labconnect/
COPY lc_server/ ./lc_server/
COPY standalone/ ./standalone/
COPY profiles/ ./profiles/
RUN --mount=type=secret,id=build_ca if [ -f /run/secrets/build_ca ]; then export PIP_CERT=/run/secrets/build_ca; fi; python -m pip install --no-cache-dir --no-deps . && groupadd --gid 10001 labconnect && useradd --uid 10001 --gid 10001 --no-create-home labconnect
COPY --from=console /ui/dist-standalone/ ./ui/
RUN chmod -R a+rX /opt/labconnect
USER 10001:10001
EXPOSE 8000
CMD ["gunicorn","lc_server.wsgi:application","--bind","0.0.0.0:8000","--workers","2","--threads","4","--timeout","45"]
