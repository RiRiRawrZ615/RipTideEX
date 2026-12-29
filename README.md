# RipTideEX

A free, Linux-native mesh & material ripper for OpenGL and Vulkan games —
the open equivalent of the proprietary "NinjaRipper/VulkanRipper" family,
with no activation codes, no proxy-DLL shuffling, and verified exports.

![RipTideEX GUI](docs/screenshots/gui.png)

## What it does

- **Captures** draw calls, vertex buffers, index buffers, texture uploads and
  per-draw texture/modelview state from a running game:
  - native **OpenGL** apps: an LD_PRELOAD hook shim (`gltide/`)
  - **Vulkan** apps natively, and **Wine/DXVK** games via an implicit Vulkan
    layer (`vkcap/`), installed lsfg-style with `ripper install`
- **Converts** the capture (`vkrip.py`) into:
  - `.nr` v3 (NinjaRipper container; opens in the vendor's own Blender /
    Noesis / Maya importers — verified byte-identical against their parser)
  - **OBJ + MTL** (materials with `map_Kd`)
  - **glTF 2.0** (images / textures / samplers / PBR materials, instanced
    nodes with per-instance matrices)
  - **FBX** (binary via headless Blender's own exporter; ASCII last resort)
- **Dedups and instances**: content-hash dedup collapses thousands of
  per-frame redraws of the same mesh into one mesh plus instances; identical
  transforms collapse further. A 12-second capture of Super Mario 64 Coop DX:
  110,271 draw events → 10 unique meshes → 10 instances, 5.4 KB `.nr`,
  official-parser verify PASS.
- **GUI** (`ripperGui/`, PySide6) and **CLI** (`ripper`) drive the same
  pipeline: process list, capture under env-gated layers, format checkboxes,
  live stats, rip-with-verify button, implicit-layer installer.

## Quickstart

```sh
cd RipTideEX
sh ripper install                 # register the implicit Vulkan capture layer
sh ripper rip -- /path/to/game    # capture the game, then convert everything
# or interactively:
python3 ripperGui/ripper_gui.py
```

OpenGL games are captured through `gltide` (the `ripper` CLI sets it up);
Vulkan/DXVK/Wine games through the installed implicit layer once
`VKCAP_ENABLE=1` is in the environment.

## How it works

See [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md) for the architecture, the
capture schema, and the verification story. Internal engineering notes (the
RE session that derived the `.nr` container format, bug post-mortems) live in
[docs/POC_NOTES.md](docs/POC_NOTES.md).

## Verification

`vkrip.py --verify` re-parses every produced `.nr` with the vendor's own
Python importers (shipped in `official_importers/`, used strictly as a format
reference) and asserts vertex/index bytes are identical. FBX/glTF outputs are
import-verified against Blender 5.2 headless.

## Provenance & license

Clean-room reimplementation: the `.nr` container layout was derived by
reading the vendor's own Python importer sources (used as a specification);
no vendor code is copied into this repo. POC code: MIT. Format compatibility
claims are stated as verified above, not assumed.
