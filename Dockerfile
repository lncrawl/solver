FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS builder
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
WORKDIR /app

# Until lncrawl-scraper 1.18 is on PyPI: the checkout beside this one, which the build is
# given as the context `scraper`. Delete these two lines with [tool.uv.sources] in
# pyproject.toml. Only what a wheel is built from, and nothing else of that folder.
COPY --from=scraper pyproject.toml README.md LICENSE /scraper/
COPY --from=scraper src /scraper/src

# Dependency layer: cached until pyproject/lock change.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-project --no-dev --no-editable

COPY README.md ./
COPY solver ./solver
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable

FROM python:3.12-slim-bookworm

# The browser a visitor would run. Debian's own Chromium leaves the Google Chrome brand out
# of what it tells a site about itself, and passed fewer checks for it. Google publishes no
# Chrome for arm64 Linux, so that image alone gets Debian's.
#
# The fonts are not for looks. A page can list the ones a browser has, and a browser with
# three of them is not somebody's computer.
#
# Mesa is not for looks either. A container has no graphics card, and Chrome without one has
# no WebGL. Measured: a site sent such a browser back to the box of its check after every
# press, and let it in once Mesa drew its WebGL. Named here and not left to come with Xvfb,
# which brings the renderer and not the two libraries Chrome reaches it through.
#
# Xvfb, x11vnc, noVNC and openbox are the window a person can be shown. They run only
# with SOLVER_WINDOW=1.
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends \
        ca-certificates curl gnupg tini tzdata \
        fonts-liberation fonts-noto-cjk fonts-noto-color-emoji \
        libgl1-mesa-dri libegl1 libgles2 \
        xvfb x11vnc novnc websockify openbox; \
    if [ "$(dpkg --print-architecture)" = "amd64" ]; then \
        curl -fsSL https://dl.google.com/linux/linux_signing_key.pub \
            | gpg --dearmor -o /usr/share/keyrings/google-chrome.gpg; \
        echo "deb [arch=amd64 signed-by=/usr/share/keyrings/google-chrome.gpg] https://dl.google.com/linux/chrome/deb/ stable main" \
            > /etc/apt/sources.list.d/google-chrome.list; \
        apt-get update; \
        apt-get install -y --no-install-recommends google-chrome-stable; \
    else \
        apt-get install -y --no-install-recommends chromium; \
    fi; \
    rm -rf /var/lib/apt/lists/*; \
    useradd --create-home app; \
    mkdir -p /data /tmp/.X11-unix; \
    chown app:app /data; \
    chmod 1777 /tmp/.X11-unix

COPY docker/chrome /usr/local/bin/solver-chrome
COPY docker/entrypoint /usr/local/bin/solver-entrypoint
COPY docker/viewer.html /usr/share/novnc/index.html
RUN chmod 755 /usr/local/bin/solver-chrome /usr/local/bin/solver-entrypoint

COPY --from=builder /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" \
    SOLVER_CHROME=/usr/local/bin/solver-chrome \
    SOLVER_DATA=/data \
    PORT=8191
WORKDIR /app
USER app
# 8191 is the API. 6080 is the window, and answers only with SOLVER_WINDOW=1.
EXPOSE 8191 6080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s CMD \
  python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/health' % os.environ.get('PORT', '8191'), timeout=3)"

# tini, because a browser leaves children behind and somebody has to collect them.
ENTRYPOINT ["tini", "--", "solver-entrypoint"]
