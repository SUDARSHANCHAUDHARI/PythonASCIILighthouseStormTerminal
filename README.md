# PythonASCIILighthouseStormTerminal

**Web version:** https://lighthouse.three.sudarshantechlabs.com

![License: MIT](https://img.shields.io/badge/license-MIT-green) ![Python 3](https://img.shields.io/badge/python-3-blue) ![Terminal](https://img.shields.io/badge/platform-terminal-lightgrey)

> A red-and-white lighthouse on a rocky island, drawn in coloured ASCII letters in your terminal, its beam sweeping over a swelling sea through clear skies, rain, fog and storms, by day and by night.

PythonASCIILighthouseStormTerminal is the terminal version of the ASCII lighthouse. A striped lighthouse stands on a dark island right of centre with lit windows in the keeper's house at its foot, and its lamp turns once every five seconds. A sailing ship drifts past the rocks; in a storm, lightning can set its sails on fire and send it down. It is a single Python file with no dependencies, for anyone who wants a moody, living sea picture in a terminal window.

## Screenshots

![PythonASCIILighthouseStormTerminal screenshot 1](screenshots/screenshot-1.jpg)
![PythonASCIILighthouseStormTerminal screenshot 2](screenshots/screenshot-2.jpg)
![PythonASCIILighthouseStormTerminal screenshot 3](screenshots/screenshot-3.jpg)
![PythonASCIILighthouseStormTerminal screenshot 4](screenshots/screenshot-4.jpg)
![PythonASCIILighthouseStormTerminal screenshot 5](screenshots/screenshot-5.jpg)

## Overview

`lighthouse.py` paints the same scene as the three.js page with the same scene logic, ported line for line from its twin, [ThreeJSASCIILighthouseStorm](https://github.com/SUDARSHANCHAUDHARI/ThreeJSASCIILighthouseStorm): the time of day, the weather, the beam, the three wave trains, the rain, the lightning path and the ship give the same numbers from the same seed. Each terminal cell shows a letter from the ramp ` .,:-~=+*vxo%#&W@`, picked by the brightest channel of its colour, in 24-bit colour. Everything that does not move is worked out once per terminal size; each frame only adds the sea, the light, the fog, the beam and the moving things.

## Features

- A red-and-white striped lighthouse with a gallery, lantern room, roof and lightning rod, on a rocky island with surf at the waterline, and a keeper's house with lit windows.
- Four weathers: clear, rain (1,250 slanted drops that die on the water), fog (the beam scatters wider) and storm (1,800 drops, a bigger swell and branching lightning that lights the whole scene).
- Day, night, or auto: a 60-second loop of day, sunset, night and sunrise, with the sun and clouds by day, the moon at night and stars when it is clear.
- The lamp turns once every five seconds; the beam shows from dusk to dawn, flares when it faces you and leaves a reflection streak on the water.
- A sailing ship that drifts past the rocks. In a storm, lightning can strike it: its sails catch fire, it goes down, and a new ship appears a few seconds later.
- Click the scene: lightning strikes there in a storm, or the keeper flashes a signal lamp there in other weather.
- Two status lines at the top: beam angle, swell, rain drops, the ship's distance off the rocks or its fate, strikes, time of day and weather.
- Follows the terminal size and rebuilds the static layers on resize, down to a 40 × 16 minimum.
- A snapshot mode (`--at`) that prints one plain-text frame and exits, with the size settable through `COLUMNS` and `LINES`.

## Usage

```sh
git clone https://github.com/SUDARSHANCHAUDHARI/PythonASCIILighthouseStormTerminal.git
cd PythonASCIILighthouseStormTerminal
python3 lighthouse.py
```

The picture fills the terminal and follows it when you resize the window. Quit with `Q`, `Esc` or `Ctrl-C`; the terminal is restored on the way out. Tip: shrink the terminal font (`Cmd -`) for more detail.

## Keys

- Mouse click: lightning there in a storm, a signal lamp there otherwise
- `W` next weather (clear, rain, fog, storm)
- `D` next time (day, night, auto)
- `Space` pause and resume
- `R` restart
- `Q` or `Esc` quit

## Options

- `--weather {clear,rain,fog,storm}`: start weather (default `storm`)
- `--time {day,night,auto}`: start time (default `night`)
- `--at T` prints one plain-text frame (no colour codes) at `T` seconds and exits. Handy for a quick look or a test:

  ```sh
  python3 lighthouse.py --weather fog --time night --at 9
  ```

- The frame size follows the terminal. Set `COLUMNS` and `LINES` to pick a size, for example `COLUMNS=100 LINES=34 python3 lighthouse.py --at 4`. The smallest size is 40 × 16.

## Requirements

- Python 3, standard library only. Nothing to install.
- A terminal with truecolor (24-bit) support, such as iTerm2, Kitty, WezTerm or Windows Terminal.
- The keys and mouse need a POSIX terminal (macOS or Linux). Elsewhere the scene runs without them.

## How It Works

- **Scene logic.** `sky_clock` turns the clock into daylight, a dusk glow and the sun's height (auto: day 0-20 s, sunset 20-30 s, night 30-50 s, sunrise 50-60 s). The lamp turns 72° a second. The sea is three wave trains (wave numbers 11, 6.5 and 3.8) laid out by distance `1 / (z + 0.08)` into the sea, so the crests spread out and grow toward you. All of it matches the three.js page's SIM block.
- **Rain and lightning.** Each rain drop is worked out from its index and the time, falling at 1.1 to 1.7 scene heights a second and splashing for 0.12 s where it lands. In a storm, lightning strikes every 2.5 to 6.5 s; its path is a seeded random walk from the cloud base with forks at most two deep, and a strike near the ship sets it burning for 5 s, sinking for 7 s, and 4 s later a new ship sails in.
- **Static layers.** For each terminal size, `Canvas` works out once which part every cell belongs to (sky, sea, rock, house, tower, lantern), the wave phases at each sea cell, the star cells, and scrolling cloud and fog noise tables that repeat without a seam. Terminal cells are about twice as tall as they are wide, and the scene is measured with that in mind, so it keeps its shape.
- **Each frame.** `render()` mixes the day and night colours, moves the waves, adds the glitter, the beam and its reflection, the fog and the lightning flash, then drops in the ship, rain, fire and lightning as points. A frame takes about 7 to 16 ms at 120 × 40.

## Tech Stack

- **Language**: Python 3, standard library only — no `pip install`, no `requirements.txt`
- **Rendering**: 24-bit ANSI escape codes, one character per terminal cell, chosen by brightness from ` .,:-~=+*vxo%#&W@`
- **Input**: `termios` and `tty` for cbreak-mode keys and SGR mouse reports, both optional — without them (Windows) the scene runs without keys
- **Maths**: mulberry32, an integer hash, value noise and the scene logic ported from the three.js twin
- **Build**: none

## License

MIT © 2026 Sudarshan Kishor Chaudhari (SudarshanTechLabs) — see [LICENSE](LICENSE).

---

## About

I'm Sudarshan Kishor Chaudhari, a Senior Quality Engineer, Test Automation specialist, and AI systems builder based in Bangkok, Thailand.

I have 13+ years of experience in software quality engineering, working across SaaS, fintech, gaming, web, mobile, cloud, and digital signage platforms. My background combines hands-on test automation with QA leadership, test strategy, CI/CD, release quality, production investigation, and cross-platform validation.

Alongside my professional QA career, I run [SudarshanTechLabs](https://sudarshantechlabs.com/), my independent engineering and product lab where I design, build, test, and ship software across Android, web, AI, cybersecurity, developer tooling, and cross-platform applications.

### What I work on

- ⚙️ **Quality Engineering & Test Automation** — Playwright, Selenium, Cypress, Appium, API testing, automation frameworks, end-to-end testing, CI/CD, release gates, GitHub Actions, risk-based testing, and production validation
- 🤖 **AI Systems & Automation** — AI agents, multi-agent orchestration, MCP servers, AI-assisted QA, prompt tooling, developer workflows, automation systems, and Claude Code plugins
- 📱 **Mobile & Cross-Platform Applications** — Android applications built with Kotlin and Jetpack Compose, Google Play releases, automated build and publishing pipelines, and cross-platform development spanning iOS, web, Windows, and macOS
- 🌐 **Web Applications & Platforms** — Full-stack applications using Next.js, TypeScript, Firebase, Cloudflare, REST APIs, and modern web infrastructure
- 🛠️ **Developer Tooling & CLI Engineering** — Rust, Python, TypeScript, CLI utilities, multi-repository tooling, build automation, release tooling, and engineering productivity systems
- 🛡️ **Cybersecurity & Observability** — Threat detection, log analysis, security auditing, vulnerability assessment, monitoring, and security-focused developer tools
- 📺 **Digital Signage & Device Platforms** — Content validation, playback testing, device compatibility, production investigation, monitoring, and QA across diverse hardware and operating-system environments

My work sits at the intersection of quality engineering, automation, AI, and software development. I approach products with a QA mindset from the beginning: understanding failure modes, designing for testability, automating repetitive work, and building release confidence into the engineering process.

Through SudarshanTechLabs, I also build products and tools from idea to production, covering architecture, development, testing, CI/CD, release automation, monitoring, and ongoing maintenance.

🌐 [sudarshantechlabs.com](https://sudarshantechlabs.com/) · 💼 [LinkedIn](https://linkedin.com/in/sudarshan-chaudhari) · 🐙 [GitHub](https://github.com/SUDARSHANCHAUDHARI) · ✉️ [sunny.sudarshan@gmail.com](mailto:sunny.sudarshan@gmail.com)
