# lncrawl-solver

A browser behind an HTTP interface that passes the check of a site for another program.

Some sites put a check in front of their pages, such as Cloudflare's "Verify you are human".
An HTTP client cannot pass it, and a browser can. This service runs a real Chrome, opens the
page, waits until the check is gone, and hands back the cookies and the User-Agent that the
pass is bound to, so that the client can go on by itself. It can also hand back the page.

It is asked in the interface that [FlareSolverr](https://github.com/FlareSolverr/FlareSolverr)
made common, so a program that can use FlareSolverr can use this without a change. It was
built for [Lightnovel Crawler](https://github.com/lncrawl/lightnovel-crawler), and the browser
work is that of [lncrawl-scraper](https://github.com/lncrawl/scraper).

What it does that FlareSolverr does not:

- **It presses the box of a check that waits for a click.** Sites show that box to visitors
  from a server, a VPN or a proxy.
- **It can show the browser to a person.** When the hidden browser does not get through, the
  check is opened in a window that you reach as a web page, for a person to click through.
- **It says whether a page was a pass, and what the site said instead.** FlareSolverr answers
  `ok` for a refusal too, such as "too many requests".
- **It refuses addresses on its own network**, so it cannot be used to read the machine it runs on.

Nothing is solved by a computation and no solving service is called. The browser runs the
site's check as it does for any visitor.

## What was measured

**From an address that a site doubts, it goes by what draws the browser's WebGL.** Three sites
were tried from one VPN address on 2026-12-31, with this image and Chrome 159. Only the renderer
was changed.

| What drew WebGL in the container              | Result                                                                       |
| --------------------------------------------- | ---------------------------------------------------------------------------- |
| The graphics card of the computer             | Passed on all three, in 15 to 26 seconds.                                    |
| Mesa on the processor, which is the default   | Passed on none. The box came back after every press, or the check began again. |
| The same with a newer Mesa, 25.0 for 22.3     | Passed on none.                                                              |
| SwiftShader, Chrome's own software renderer   | Passed on neither of the two it was tried on.                                |

In the same hour the hidden Chrome of a Windows computer passed on all three from that address.
So give the container [a graphics card](#give-it-a-graphics-card) where the computer has one.
Where it has none, use an address that sites do not doubt, or run the service
[without Docker](#run-it) on a computer that has one.

**Mesa on the processor did pass two days earlier.** On 2026-12-29 the image passed that way on
three sites from a VPN address, and a container with no WebGL at all did not. The image of that
day, 0.1.0, has the same Chrome and the same Mesa, and it no longer passes either. So it was not
the image that changed. A site can ask more tomorrow, too.

**From a home address the sites asked less.** Also on 2026-12-29, the image passed there on all
three in 10 to 12 seconds, only one of them showed the box, and a container without WebGL passed
as well. That was not tried again since.

The click in the window was tried on 2026-12-29 only, with Mesa on the processor, on one site. It
was made at the display of the container, not through the viewer page. The stock FlareSolverr
image did not pass on the one site it was tried on that day.

## Run it

```bash
docker run -d --name solver -p 127.0.0.1:8191:8191 -e TZ=Europe/Berlin ghcr.io/lncrawl/solver
```

Or with `compose.yml` from this repository:

```bash
docker compose up -d
```

Set `TZ` to the time zone of the address the container leaves by.

### Give it a graphics card

A container has no graphics card unless it is given one. The image then draws WebGL on the
processor, which some sites send back to the box of their check:
see [what was measured](#what-was-measured).

With Docker Desktop on Windows, for a card whose Windows driver supports WSL:

```bash
docker run -d --name solver -p 127.0.0.1:8191:8191 \
  --device /dev/dxg -v /usr/lib/wsl:/usr/lib/wsl:ro ghcr.io/lncrawl/solver
```

Both are needed, and the image finds the card by itself. `compose.yml` has the same lines, to be
uncommented. `--gpus all` is not needed, and by itself it is not enough. Tried with an NVIDIA card.

On Linux with an Intel or AMD card the same should come of `--device /dev/dri` and `--group-add`
with the group number of `/dev/dri/renderD128`. This was not tried.

The image is tagged `latest` and `X.Y.Z` for a release, and `edge` for main as it is now.

Without Docker, on a computer with Chrome, from a checkout:

```bash
uv sync
uv run poe start     # on 127.0.0.1:8191
```

A program in a container on the same computer reaches that at
`http://host.docker.internal:8191`. Where the container cannot reach the loopback address of
its host, as with Docker on Linux, let the service listen on more than that:
`uv run uvicorn solver.main:app --host 0.0.0.0 --port 8191`, with `SOLVER_API_TOKEN` set.

## Ask it

```bash
curl -s http://127.0.0.1:8191/v1 -H 'Content-Type: application/json' -d '{
  "cmd": "request.get",
  "url": "https://example.com/",
  "maxTimeout": 60000,
  "returnOnlyCookies": true
}'
```

```json
{
  "status": "ok",
  "message": "Challenge solved!",
  "solution": {
    "url": "https://example.com/",
    "status": 200,
    "headers": {},
    "response": "",
    "cookies": [
      { "name": "cf_clearance", "value": "...", "domain": "example.com", "path": "/", "expires": 1767225600 }
    ],
    "userAgent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36",
    "passed": true
  },
  "startTimestamp": 1767139200000,
  "endTimestamp": 1767139212000,
  "version": "0.1.0"
}
```

Send the cookies **and** the User-Agent with every later request, and send them from the
same address. A site takes back a pass that arrives under another User-Agent or from
another address.

From Python, with `lncrawl-scraper`:

```python
from scraper import FlareSolverrSolver, Scraper, ScraperConfig

config = ScraperConfig(browser=FlareSolverrSolver("http://127.0.0.1:8191"))
with Scraper(config=config) as scraper:
    page = scraper.get_soup("https://example.com/")
```

### Fields of a request

| Field                 | Meaning                                                                                               |
| --------------------- | ----------------------------------------------------------------------------------------------------- |
| `cmd`                 | `request.get`, `sessions.create`, `sessions.list` or `sessions.destroy`.                              |
| `url`                 | The page to open. `http` or `https`.                                                                  |
| `maxTimeout`          | Milliseconds the request may take. 60000 when left out, and never more than `SOLVER_MAX_TIMEOUT`.     |
| `returnOnlyCookies`   | `true` for the pass alone. Otherwise the page comes back in `solution.response`.                      |
| `proxy`               | `{"url": "socks5://host:1080"}`. The browser leaves by it. See [the address](#the-address-of-a-pass). |
| `session`             | The name of a session, which keeps the cookies of a visit for the next one.                           |
| `session_ttl_minutes` | A session older than this is started over.                                                            |
| `waitFor`             | A CSS selector that has to be on the page before it is returned. Not in FlareSolverr.                 |

### Fields of an answer

`status` is `ok` or `error`. An error comes with HTTP status 500 and a `message` that starts
with `Error: `, as in FlareSolverr.

These fields are added to FlareSolverr's:

- **`solution.passed`** is `true` when the browser had the site's own page open. `false` does
  not mean a refusal: it means that only the names of the cookies can say.
- **`refusal`** says how the site turned the browser away, where it showed neither its page nor a
  check. It is in the solution of a request for the cookies alone, which is `ok` all the same, and
  beside the message of an error. It is `null` where there was none. A page that is handed back
  has its `solution.status` for this.
- **`pending`** on an error is `true` when the check was still on the page when the time ran
  out. More time does not help. The window may, and so may another address.
- **`wantsPerson`** on an error names the product whose check was on the page, when it asked for
  something only a person can do, such as picking a picture: `hCaptcha` or `Visit Blocker`, for
  example. It is empty for a check that waits for a click, which is Cloudflare's.
- **`pageStatus`** on an error is the status of a page that opened and never showed the `waitFor`,
  such as `404`. It is `0` where that is not the reason.
- **`unavailable`** on an error is `true` when no browser was sent: there is none, it does not
  start, or none was free in time. It says nothing of the site, and the next request may end the
  same way.

A `refusal` looks like this:

```json
{ "action": "backoff", "layer": 8, "detail": "rate limited", "wantsPerson": "" }
```

| `action`   | What helps                                                      |
| ---------- | --------------------------------------------------------------- |
| `backoff`  | Asking less often, from the same address.                       |
| `retry`    | Asking again later. The site is down or busy.                   |
| `rotate`   | Another address.                                                |
| `escalate` | A browser that is more like a visitor's. The window may do.     |
| `refuse`   | Nothing this service has, such as a page that needs an account. |

`layer` is the number of what refused, in the
[list of lncrawl-scraper](https://github.com/lncrawl/scraper/blob/main/docs/layers.md), or `null`.
`detail` is a few words for a person, and `wantsPerson` names a product as above, where the page
of the refusal has a check of it.

### What differs from FlareSolverr

| FlareSolverr                                                            | Here                                                                                                                         |
| ----------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| `request.post`                                                          | Refused. This service opens pages and does not send forms.                                                                   |
| `cookies` in a request                                                  | Refused, so that a page is never returned as a stranger sees it without a word.                                              |
| `returnScreenshot`, `waitInSeconds`, `disableMedia`, `tabs_till_verify` | Ignored.                                                                                                                     |
| A session keeps a browser running                                       | A session keeps a browser profile on disk. Nothing runs between two calls.                                                   |
| With a session, the proxy of a request is ignored                       | The proxy the session was created with is used. If it has none, that of the request is.                                      |
| Each cookie has its own domain, flags and end                           | Each has `name`, `value`, `domain`, `path` and `expires`. The domain is the host asked for, and the end is that of the pass. |
| `solution.status` is always 200                                         | The status the site answered with, where the browser knows it. With `returnOnlyCookies` it is 200, and `refusal` says more.  |
| A proxy with a login                                                    | Refused. Chrome cannot send one, and leaving without it would use another address.                                           |

## The window for a person

With `SOLVER_WINDOW=1` the service tries the hidden browser first, for up to 45 seconds, or 10
where the check asks for a picture or another thing that only a person can do. If the check is
still there, it opens the page in a browser window on a display inside the container, and that
display is a web page:

```bash
docker run -d --name solver -e SOLVER_WINDOW=1 \
  -p 127.0.0.1:8191:8191 -p 127.0.0.1:6080:6080 ghcr.io/lncrawl/solver
```

Open `http://127.0.0.1:6080` and answer the check. The window closes by itself once the
site has let the browser in, and the request that was waiting is answered with the pass.

The window is closed on how the site answers, not on a cookie. A site that is not satisfied
stores the cookie of a pass too, and then shows its check again. The window stays open for
that, and if the time runs out there the request fails with `pending`.

No window opens where nobody has anything to answer: too many requests, a blocked address, or a
site that is down. The answer has a [`refusal`](#fields-of-an-answer) then.

Chrome shows a line about an unsupported flag at the top of the window. That is the log the
service reads the site's answer from, and it can be closed.

It is off by default because it changes what a failure costs. With the window on, a caller
that knows about it gives each check five minutes in place of ninety seconds, and every
check the hidden browser fails waits that long for somebody. Turn it on when somebody is
going to look. The log of the container says when a window has opened, and for which site.

On a server, reach the window through an SSH tunnel (`ssh -L 6080:127.0.0.1:6080 server`), or
publish the port and set `SOLVER_VNC_PASSWORD`. Whoever can open that page can use the browser.

## The address of a pass

A site gives its pass to an address, and takes it back from any other. So the browser has to
leave by the address that the later requests come from.

- **Without a proxy** the browser leaves by the address of the container's host. That is right
  when the program that asks runs on the same machine or behind the same router.
- **With a proxy**, name it in the request. The service must be able to reach it under the same
  name, which holds for two containers on one Docker network. `socks5h://` is read as `socks5://`.

A proxy that the browser cannot use is an error. The browser never leaves without it.

## Settings

All of them are environment variables.

| Variable               | Default           | Meaning                                                                                                     |
| ---------------------- | ----------------- | ----------------------------------------------------------------------------------------------------------- |
| `SOLVER_API_TOKEN`     | none              | When set, `POST /v1` needs `Authorization: Bearer <token>`.                                                 |
| `SOLVER_WINDOW`        | `0`               | In the image: `1` starts the display and its page on port 6080, and opens a window for a check the hidden browser failed. |
| `SOLVER_VNC_PASSWORD`  | none              | Asked for at the window. VNC reads the first 8 characters only.                                             |
| `SOLVER_SCREEN`        | `1366x768x24`     | The size of the display.                                                                                    |
| `SOLVER_TICK`          | `1`               | Press the box of a check that waits for a click. `0` leaves it for a person.                                |
| `SOLVER_BROWSERS`      | `1`               | How many browsers run at once. A request waits for a free one. Each takes about half a gigabyte.            |
| `SOLVER_MAX_TIMEOUT`   | `300`             | The longest a request may take, in seconds, whatever it asks for.                                           |
| `SOLVER_ALLOW_PRIVATE` | `0`               | `1` also opens addresses on the service's own machine and network.                                          |
| `SOLVER_BROWSER`       | `headless`        | `headless`, `auto` or `headed`. `SOLVER_WINDOW=1` sets `auto`. Outside the image, `auto` uses your screen.  |
| `SOLVER_CHROME`        | found             | Path to the browser, outside the image.                                                                     |
| `TZ`                   | `UTC`             | The time zone of the address the container leaves by.                                                       |
| `PORT`, `HOST`         | `8191`, `0.0.0.0` | Where the API listens.                                                                                      |
| `LOG_LEVEL`            | `INFO`            |                                                                                                             |

`GET /` says what the service is: its version, the browser's User-Agent once a browser has
answered, and whether it has a window (`interactive`) and presses the box (`tick`).
`GET /health` answers `{"status": "ok"}`, or status 503 and a `message` when there is no browser to
start or the last one did not, for five minutes after that. No browser is started to find out.
Docker marks the container of the image as `unhealthy` then.

## Who may reach it

The API opens any public page for whoever can reach it, and answers with what the browser saw.
Keep port 8191 on the machine or on a private Docker network, or set `SOLVER_API_TOKEN`.

An address on the service's own machine or network is refused before a browser starts, and a
page that ended on one is not handed back. A page can still make the browser ask for such an
address while it is open. Do not run the service on a network that has something to hide from
the pages it opens.

The browser runs without Chrome's sandbox, as every browser in an ordinary container does,
and as a user that is not root.

## What it cannot do

- **Picture and puzzle captchas.** Nothing here answers a question. A person at the window can.
- **A site that refuses the address.** A check is passed, a block is not. Use another address.
- **Forms.** There is no `request.post`.
- **A proxy with a login.**
- **A warm browser.** Each request starts a browser and closes it, which costs a few seconds.
- **Google Chrome on arm64.** Google publishes none for Linux, so that image has Debian's
  Chromium, which passes fewer checks.

## Development

```bash
uv sync
uv run poe check     # lint, type check, tests
uv run poe start     # on 127.0.0.1:8191, with the Chrome of this machine
```

## License

Apache-2.0
