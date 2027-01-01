# AGENTS.md

An HTTP service in front of a browser, and its Docker image. A program asks it to open a page behind a check, such as
Cloudflare's, and gets the cookies and the User-Agent of the pass, or the page. Its user is
[lightnovel-crawler](https://github.com/lncrawl/lightnovel-crawler), through `scraper.FlareSolverrSolver`.

**The browser work is not here.** It is in `CdpSolver` of [lncrawl-scraper](https://github.com/lncrawl/scraper)
(`../scraper`), and a change to how a check is passed belongs there. Here are the interface, the queue for browsers, the
sessions and the image.

## Commands

```bash
uv sync
uv run poe check        # lint, types and tests. Run it before you finish
uv run poe start        # on 127.0.0.1:8191, with the Chrome of this machine
docker compose up -d --build
```

## Where things are

- `solver/service.py`: the commands, the queue, sessions, and which addresses may be opened. No HTTP in it.
- `solver/app.py`: the FastAPI front. `solver/schemas.py`: the fields of a request. `solver/config.py`: the settings.
- `docker/chrome`: the browser with the flags a container needs. `docker/entrypoint`: the display, its viewer, the service.
- `tests/helpers.py` has `FakeSolver`. No test starts a browser.

## Decided with the owner

- No paid solving service.
- The interface is FlareSolverr's (`POST /v1` with `cmd`), so its clients work unchanged. What is added is an extra field.
- It solves and renders through the proxy of the caller, and can show a window to a person. It has no exit of its own, no
  `request.post`, and no answer to a picture captcha.

## What must stay true

1. **A field of FlareSolverr keeps its meaning.** New behaviour gets a new field.
2. **A field that cannot be honoured is refused if leaving it out would give a wrong page** (`cookies`), and ignored if it
   only tunes (`disableMedia`).
3. **The proxy of a request is used exactly.** One that the browser cannot use is an error, never a direct visit.
4. **The name of a session never becomes a path.**
5. **An address that is not public is refused** before a browser starts, and so is a page that ended on one, unless
   `SOLVER_ALLOW_PRIVATE` is set.
6. **A failure tells the caller a sentence**, never a trace or the login of a proxy.
7. **The window is off unless asked for**, or every failed check waits minutes for a person.
8. **The image runs Google Chrome with fonts**, where Google publishes it. Do not swap it for a smaller Chromium.
9. **WebGL in the image needs all of these together**: the two flags in `docker/chrome`, and Mesa, `libegl1` and `libgles2` in
   the `Dockerfile`. Without one of them the image still starts, but does not use a card it was given.

## What was measured

- **The image passes with a graphics card, and not without one** (2026-12-31, Chrome 159, three sites, a VPN address). Pass
  the card with `--device /dev/dxg` and `/usr/lib/wsl`. Drawing on the processor (llvmpipe, SwiftShader) passed none, and a
  newer Mesa did not help. llvmpipe did pass on 2026-12-29, so suspect the site before the code.
- **The address decides how much is asked.** From a home address the same image got in within 12 seconds, even without Mesa.
  Say which address a measurement was made from.
- **A failure looks like this**: a press, "Verifying", then a new box. Or the check starts over every 14 seconds.
- **The name of a cookie is no pass.** The site stores `cf_clearance` while it still refuses. Believe `solution.passed`, the
  title of the page, or a picture.
- **Not the cause**, each tried: `ERR_NAME_NOT_RESOLVED` for `brunhild.challenges.cloudflare.com` (Chrome on Windows gets it
  too, and passes), the clock, the time zone, the protocol, a declared mouse, fonts, a window instead of a hidden browser, an
  attached debugger, the kind of click, and Docker Desktop making the connections.

To try a change, run the same site with and without it, and compare `passed`.

## Conventions

- Python 3.11 and later, `mypy --strict`, ruff with 88 columns. Comments say why.
- `README.md` lists every setting and field. Change it with the code. Text for people has no em-dashes.
- `CHANGELOG.md`: one line for each change under `## [Unreleased]`.
- Workflows name actions by version tag, not by commit hash.
- **Never commit or push.** Draft the message: an imperative subject without a type prefix, bullets for a change that is not
  trivial, no AI attribution.

## Releasing

With the changes under `## [Unreleased]` and pushed: `gh workflow run release.yml -f bump=patch` (or `minor`, `major`). It
works out the number, commits it, and publishes `X.Y.Z`, `X.Y` and `latest`. If it stops after its commit, push the tag for
that commit by hand. A push to `main` only publishes `edge`. `build-image.yml` says how the image is built, for both.
