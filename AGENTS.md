# PythonASCIILighthouseStormTerminal Repository Instructions

## Scope

PythonASCIILighthouseStormTerminal is a single Python 3 script, `lighthouse.py`, that draws a lighthouse in a storm in the terminal with 24-bit ANSI colour. It uses the standard library only and has no build step. Do not add third-party packages, a `requirements.txt`, a framework, a curses dependency, a backend or analytics unless the project owner explicitly asks.

## Behavior contracts

- Standard library only. `termios` and `tty` are optional: without them (non-POSIX) the scene plays without keyboard or mouse controls.
- The scene logic (from `TAU` down to `emit`) is a line-for-line port of the `SIM-START` ... `SIM-END` block in the three.js page (`ThreeJSASCIILighthouseStorm/index.html`): same constants, same mulberry32 `Rng`, same `hash2`, same time of day, weather table, beam angle, wave field, rain drops, lightning path generator, ship state machine, point emitter and status text, so the same seed gives the same numbers in both. Keep the two in step.
- The scene is 1 unit tall and as wide as the terminal's shape allows; a terminal cell counts as twice as tall as it is wide. The horizon is at `HORIZON` = 0.42, the island at `ISLAND_XF` = 0.62 of the width, the lamp at `LAMP_Y` = 0.7.
- Weather: `clear`, `rain`, `fog`, `storm`. Time: `day`, `night`, `auto` (a 60 s loop: day 0-20 s, sunset 20-30, night 30-50, sunrise 50-60). `W` and `D` change them without restarting the scene.
- The lamp turns once every `BEAM_PERIOD` = 5 s; the beam shows from dusk to dawn and leaves a reflection streak on the water.
- Lightning strikes on its own only in a storm, every 2.5-6.5 s. A strike near a sailing ship sets its sails on fire; it goes down after `BURN_TIME` and `SINK_TIME`, and a new ship sails in after `GONE_TIME`.
- A left click is `poke`: lightning at that spot in a storm, a signal lamp flashed at that spot in any other weather.
- The picture follows the page's scene shader (sky, sea, island, house, lighthouse, fog, beam, flash) with the same colours and shapes. Its value noise uses the integer `hash2` instead of the shader's float hash, so the cloud, fog and rock textures differ in detail. Everything that does not move is worked out once per terminal size in `Canvas`; `render()` only does the moving parts each frame. Do not move static work back into the frame loop. A frame must stay well under 100 ms at 120 × 40.
- Draw order: the painted scene, then the solid ship, then added light (rain, fire, lightning, signal lamp) scaled by `COVER` = 0.35 (the page's ASCII pass samples only the middle of each cell, so a small point shows about a third of the time), then soft glow.
- The glyph comes from the brightest channel over the 17-glyph ramp ` .,:-~=+*vxo%#&W@`, with the colour normalised the same way as the page's ASCII pass.
- Two status lines sit at the top: `lighthouse · beam 191° · swell 2.7 m · rain 1,151 drops · ship 0.90 nm off the rocks · strikes 0 · night · storm`, then the time and keys.
- `--at T` runs the scene from 0 to T seconds in 1/30 s steps and prints one plain-text frame (no escape codes) with the two status lines on top, sized to the terminal (`COLUMNS` and `LINES` win), and exits 0. It never touches terminal modes.
- The live view needs at least 40 × 16; below that it shows "Make the terminal at least 40x16." instead of drawing. A resize starts the scene again at the new size, and building the static layers does not count as scene time.
- On every exit (`Q`, `Esc`, Ctrl+C or an error) the terminal is restored: input mode, mouse reporting off, cursor shown, alternate screen left.
- Change the look only when the project owner asks, one part at a time.

## Verification

Byte-compile the script and print snapshots before committing:

```sh
python3 -m py_compile lighthouse.py
COLUMNS=100 LINES=34 python3 lighthouse.py --at 4                                  # exit 0: 2 status lines, then 32 rows of 100 characters; storm at night
COLUMNS=100 LINES=34 python3 lighthouse.py --weather clear --time day --at 9       # exit 0: clear day, no rain
COLUMNS=30 LINES=10 python3 lighthouse.py --at 1                                   # exit 0: "Make the terminal at least 40x16."
```

`py_compile` writes `__pycache__/`, which Git ignores. If the scene logic changes, make the same change in the three.js page and compare the two: build `make_sim(weather, time, 1.5, 1)` here and `makeSim(weather, time, 1.5, 1)` there, step both 2,700 times at 1/30 s with a `poke` at steps 100 and 400, and the clock, beam, waves, drops, bolt paths, ship state, status text and emitted points must agree to about 1e-12.

The live view, colours, keys and mouse only show in a real terminal, so ask the owner to run `python3 lighthouse.py` and confirm. Do not use screenshots or recordings unless the project owner explicitly authorizes that exact action in the current request.

## Repository safety

- Use `SUDARSHANCHAUDHARI <sunny.sudarshan@gmail.com>` for Git operations.
- Stage files explicitly; do not use `git add .`.
- Never commit `.env*`, credentials, private keys, host-local state, or generated caches.
- This repository is **public**: the project owner approved public visibility on 2026-12-05. Everything committed here is world-readable, so never add anything that should not be.
- Do not add GitHub Actions workflows.
