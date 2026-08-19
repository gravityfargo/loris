# syntax=docker/dockerfile:1

FROM ghcr.io/astral-sh/uv:python3.10-trixie-slim

ARG UID=1000
ARG GID=1000

RUN apt-get update \
    && apt-get install --yes --no-install-recommends libopenjp2-tools \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --gid ${GID} app \
    && useradd --uid ${UID} --gid ${GID} --create-home --shell /usr/sbin/nologin app

RUN mkdir /app && chown app:app /app
WORKDIR /app

RUN mkdir --parents /etc/loris /var/cache/loris /var/log/loris /var/www/loris /tmp/loris/tmp/jp2 /usr/local/share/images \
    && chown --recursive app:app /etc/loris /var/cache/loris /var/log/loris /var/www/loris /tmp/loris /usr/local/share/images


USER ${UID}:${GID}

COPY --chown=app:app . /app

ENV PATH=/home/app/.local/bin:$PATH

RUN uv sync --locked

CMD ["bash"]
