# AGENTS.md

Guidance for AI agents working in this repository.

## What this project is

A service in front of a browser, and a Docker image of it. Another program asks it over HTTP to open a page
that is behind a check, such as Cloudflare's, and gets back the cookies and the User-Agent
that the pass is bound to, or the page itself. It is consumed by
[lightnovel-crawler](https://github.com/lncrawl/lightnovel-crawler) through
`scraper.FlareSolverrSolver` (local checkouts: `../lncrawl`, `../scraper`).

The browser work is not here. It is in [lncrawl-scraper](https://github.com/lncrawl/scraper),
whose `CdpSolver` drives Chrome, waits out a check, presses its box and opens a window for a
person. This repository is the door in front of that: the HTTP interface, the queue for
the browsers, the sessions, and the image.

## Key decisions (agreed with the owner)

1. **Built in-house, no paid solving service.** Nothing here calls one.
2. **FlareSolverr's interface.** `POST /v1` with `cmd`, answered in its shape, so a
   client written for FlareSolverr or Byparr works unchanged. What this service adds is
   added as extra fields that such a client ignores: `waitFor`, `pending`, `wantsPerson`,
   `refusal`, `pageStatus`, `unavailable`, `solution.passed`, `solution.refusal`, and
   `interactive` and `tick` on the front page. The form of a `refusal` is the
   scraper's, `tell_refusal`, which has both ends.
3. **Scope: solve and render through the caller's proxy, and a window for a person.**
   No exit of its own, no forms (`request.post`), and no answer to a picture captcha: it is
   recognised and left to the person at the window.
4. **A new repository and image**, `ghcr.io/lncrawl/solver`.

## What is known to work, and what is not

Measured from a VPN address on 2026-12-31, with Chrome 159, against three sites:

- **The image passes with a graphics card and not without one.** With the card of the
  computer (`--device /dev/dxg` and `/usr/lib/wsl`) it passed on all three. With Mesa
  drawing on the processor (llvmpipe) it passed on none, in runs before and after that, and
  with SwiftShader on neither of two. Nothing else was changed between the runs.
- **A newer Mesa does not help.** The image built on Debian trixie, with Mesa 25.0 and LLVM
  19 for 22.3 and 15, passed on none of the three without a card.
- **llvmpipe did pass on 2026-12-29**, and 0.1.0, the image of that day, does not anymore. It
  has the same Chrome and Mesa, so look at the renderer and the site before the code.
- The failure looks like this: after a press the site shows "Verifying" and then a new box,
  or, where it shows no box, the check starts over every 14 seconds or so.
- **Not the cause, though it looks like one:** the check asks for
  `brunhild.challenges.cloudflare.com`, which has only IPv6 addresses, and gets
  `ERR_NAME_NOT_RESOLVED`. The Chrome on Windows gets the same and passes. The clock of the
  container and the protocol of its connections were right as well.

Measured on 2026-12-29:

- **Without any WebGL, which is how Chrome starts in a container, nothing passed**: not the
  hidden browser, not a driven window, and not a plain window clicked through the display as
  a person clicks. `docker/chrome` has two flags for it, and neither works without the
  other, nor without `libegl1` and `libgles2` in the image. A card needs them too.
- Ruled out as the cause, each by a run: the time zone, a declared mouse, more fonts,
  SwiftShader (`--enable-unsafe-swiftshader`), hidden against a window, an attached
  debugger, the kind of click, and the connection being made by Windows for a browser that
  says Linux, as Docker Desktop does it.
- **A cookie's name is not a pass.** While the site sends the box back it stores
  `cf_clearance` again each round, with `cf_chl_rc_ni` beside it, and answers the next
  request with `cf-mitigated: challenge`. An early conclusion in this repository was wrong
  for going by the name. Believe `solution.passed`, the title of a rendered page, or a
  picture.

- **The address decides how much of this is asked.** From a home address the same three
  sites let the image in within 10 to 12 seconds, only one of them showed the box, and a
  container without Mesa passed as well. Say which address a measurement was made from.

To try a change to the browser of the image, run the solve with the service's own judge and
read `passed`, on the same site with and without the change.

## Repo layout

- `solver/config.py`: `Settings`, read once from the environment.
- `solver/schemas.py`: what a request may say, in the interface's own field names.
- `solver/service.py`: the commands. The queue for browsers, sessions, which addresses
  may be opened, and how a result becomes an answer. No HTTP in it.
- `solver/app.py`: the FastAPI front. The token, the error shape, and the watch on a
  caller that went away.
- `solver/main.py`: `uvicorn solver.main:app`.
- `docker/chrome`: the browser as the service starts it, with the flags a container needs.
- `docker/entrypoint`: starts the display and its viewer when asked, then the service.
- `tests/helpers.py`: `FakeSolver`, a solver without a browser. `tests/test_client.py`
  runs the service on a socket and asks it with the scraper's own client.

## Commands

```bash
uv sync                 # install
uv run poe check        # lint, type check, tests
uv run poe start        # the service on 127.0.0.1:8191, with the Chrome of this machine
docker compose up -d --build
```

No test starts a browser. A change to how a check is passed belongs in `../scraper`, and
is tried there.

## Conventions

- Python 3.11 and later. Full type annotations, `mypy --strict`.
- Ruff, line length 88. Run `uv run poe check` before a change is done.
- Comments say why. A module's docstring says what the module decides.
- `CHANGELOG.md` gets one line for each change, under `## [Unreleased]`, with a bold
  first sentence for a change somebody would look for.
- `README.md` lists every setting and every field of the interface. Change it with the code.
- Text for people has no em-dashes.

## What must stay true

1. **A field of FlareSolverr keeps its meaning.** New behaviour gets a new field.
2. **A request field that cannot be honoured is refused, when leaving it out would give a
   wrong page** (`cookies`). One that only tunes (`disableMedia`) is ignored.
3. **The proxy of a request is used exactly.** A pass earned at another address is dead
   where it is replayed. A proxy the browser cannot use is an error, never a direct visit.
4. **The name of a session never becomes a path.**
5. **An address that is not public is refused** before a browser starts, and a page that
   ended on one is not handed back, unless `SOLVER_ALLOW_PRIVATE` is set.
6. **A failure tells the caller a sentence.** Never a trace, and never a proxy's login.
7. **The window is off unless asked for.** With it on, every check that the hidden browser
   fails waits minutes for a person.
8. **The image runs the browser a visitor would run**: Google Chrome where Google publishes
   one, with fonts. Do not swap it for a smaller Chromium to save space.
9. **Workflows name actions by version tag**, not by commit hash.
10. **Chrome in the image has WebGL from Mesa.** The two flags in `docker/chrome` and the
    three packages in the `Dockerfile` belong together. Without any one of them the image
    still starts and answers, and a card that it was given is not used.

## Workflows and releasing

- `ci.yml`: the checks and unit tests on every Python, and the image as it is built: that
  Chrome in it draws WebGL, and that the service starts and answers.
- `build-image.yml`: how the image is built, called by the two below. One job for each
  architecture on a runner of that architecture, since the arm64 half took most of seven
  minutes under emulation, then one manifest over both.
- `publish-edge.yml`: a push to main that changes the image publishes `edge` and `sha-...`.
  `latest` does not move.
- `release.yml`: asked for as `patch`, `minor` or `major`. It works out the number, runs CI,
  commits the version and the dated changelog to main, publishes `X.Y.Z`, `X.Y` and
  `latest`, and makes the GitHub release and its tag from the section of `CHANGELOG.md`.

A release: with the changes written under `## [Unreleased]` and pushed, run
`gh workflow run release.yml -f bump=patch`, or pick the part in the Actions tab. Nobody
types a version. If a run stops after its commit, push the tag for that commit by hand and
the same workflow releases it as it is.

## Git

Never run `git commit` or `git push`. When the work is done, stop and draft a commit
message: a plain imperative subject without a type prefix, and body bullets for a change
that is not trivial. No `Co-Authored-By` line.
