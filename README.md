# Lantern

A simulation of the rover workflow in the team's RASC-AL 2027 PROSPECT
paper. One dock at the edge of a permanently shadowed crater sends out 1 to
5 Scouts. Each navigates by its own lamp-lit camera, maps craters, logs ice
finds, and has a second Scout confirm each find before it is drilled.

What it does: `docs/spec.md`. Constants and their sources: `sim/settings.py`.

## Mission Control

```
python app.py
```

Builds any missing terrain and web assets, then serves Mission Control at
http://localhost:8000. Set `LANTERN_DATA=lantern_data` to use the committed
terrain without building it.

## Layout

- `sim/`: terrain and settings. The workflow itself is to be built.
- `web/`: Mission Control.
- `bench/terrain/`: the checks behind the approved terrain.
- `docs/`: the spec, the terrain position, the paper draft and the sources.
- `lantern_data/`: committed terrain, so nothing needs downloading.
