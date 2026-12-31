# Changelog

All notable changes to this project are documented here. The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.4.1] - 2026-12-31

### Added

- **The image can use the graphics card of a Windows computer.** With `--device /dev/dxg -v /usr/lib/wsl:/usr/lib/wsl:ro`, or the same lines in `compose.yml`, Chrome draws WebGL on it. From a VPN address three sites sent the image back to the box without a card and let it in with one. Without a card the image works as before.

## [0.4.0] - 2026-12-31

### Added

- **A failure says when no browser was sent.** `unavailable` is `true` when there is none, when it does not start and when none was free in time, so that a caller does not take it for the site's answer.
- `pageStatus` on a failure is the status of a page that never showed the `waitFor`, such as `404`.

### Changed

- **`GET /health` answers 503 with a `message` when no browser can be started**, and Docker marks the container as unhealthy. It said `ok` as long as the service ran.
- **Needs `lncrawl-scraper` 1.22.1.** A page that never answers is told from a browser that broke.

### Fixed

- **A browser that is missing or does not start is said in a sentence.** The answer was "The solver failed. Its log has the reason."

## [0.3.0] - 2026-12-30

### Added

- **An answer says how the site turned the browser away.** `refusal` is in the solution of a request for the cookies alone, which stays `ok` with status 200 as in FlareSolverr, and beside the message of a failure. It has what helps (`action`), what refused (`layer`) and a few words (`detail`), so that a caller waits after "too many requests" and does not ask again from another address.

### Changed

- **With `SOLVER_WINDOW=1` no window opens where nobody has anything to answer**: too many requests, a blocked address, or a site that is down.
- `pending` on a page goes by what the scraper says, and no longer by the words of its error.
- **Built on `lncrawl-scraper` 1.21.0.** It tells a refusal from a check in the browser, and knows Cloudflare's block page there. When a `waitFor` never appears on a page that came with an error, the message has its status.

## [0.2.0] - 2026-12-30

### Added

- **A failure says when only a person can answer the check.** `wantsPerson` beside `pending` names the product whose page asked for a picture, a puzzle or a button to hold, and is empty for a check that waits for a click.

### Changed

- **With `SOLVER_WINDOW=1` the window opens after ten seconds at such a check**, not 45. It closes by itself after the check of any product, not only Cloudflare's and that of Anubis.
- **Built on `lncrawl-scraper` 1.20.0.** It knows the check of Visit Blocker, and reads a `503` that carries the check of another product as a check. When a `waitFor` never appears, the message says what the page did hold.

## [0.1.1] - 2026-12-29

### Added

- **An `edge` image follows main.** `ghcr.io/lncrawl/solver:edge` is built on every push that changes the image, and `latest` moves only with a release.
- A release has a page on GitHub with what changed in it.

## [0.1.0] - 2026-12-29

### Added

- **A service that passes the check of a site for another program.** It is asked over HTTP in FlareSolverr's interface, `POST /v1` with `request.get`, and answers with the cookies and the User-Agent the pass is bound to, or with the page.
- **The box of a check that waits for a click is pressed.** `SOLVER_TICK=0` leaves it alone.
- **A window for a person, in the image.** With `SOLVER_WINDOW=1` a check that the hidden browser did not pass is opened in a window, shown as a web page on port 6080, and whoever clicks through it there finishes the request.
- **Chrome in the image draws WebGL with Mesa.** A container has no graphics card, and without WebGL three sites sent the browser back to the box after every press. With Mesa's renderer the same image passed all three.
- **The proxy of a request is the address the browser leaves by**, so a pass is earned at the address that will use it.
- **Sessions keep a browser profile between calls**, with `sessions.create`, `sessions.list` and `sessions.destroy`.
- `waitFor` in a request names a CSS selector that has to be on the page before it is returned.
- A failure says `pending` when the check was still up at the end, and `solution.passed` says that the browser had the site's own page open.
- An address on the service's own machine or network is refused, unless `SOLVER_ALLOW_PRIVATE=1`.
- `SOLVER_API_TOKEN` asks every command for a bearer token.
