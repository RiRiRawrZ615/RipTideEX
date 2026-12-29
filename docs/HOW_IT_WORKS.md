# RipTideEX — how it works

```
            +-------------------------- running game --------------------------+
            |                                                                   |
  OpenGL ---->  gltide  (LD_PRELOAD hook shim)  ----+                          |
  Vulkan   ---->  vkcap  (implicit Vulkan layer) --+--> capture.jsonl +        |
  Wine/DXVK  -->  vkcap via the game's own DXVK --+     vkcap_buf_*.bin        |
            |                                    |     gltide_tex_*.rgba       |
            +------------------------------------|------------------------------+
                                                 v
                                  vkrip.py  (converter)
                                 - parse draw/drawIndexed + counts events
                                 - materialize .rgba uploads -> PNG (PIL)
                                 - content-hash dedup + transform collapse
                                 - exporters: .nr v3 | OBJ+MTL | glTF 2.0 | FBX
                                 - --verify: official-parser byte-compare
                                                 v
                    ripped.nr | ripped.obj+.mtl | ripped.gltf+.bin | ripped.fbx
```

## Capture layer

`gltide/` is a C shared library loaded with `LD_PRELOAD`. It hooks the GL
entry points a renderer actually uses: buffer lifecycle and mapping
(`glGenBuffers`, `glBindBuffer`, `glBufferData`, `glBufferSubData`,
`glMapBuffer*`), vertex attribute state (`glVertexAttribPointer`,
`glEnable/DisableVertexAttribArray`, `glBindVertexArray`), every draw variant
(`glDrawArrays/Elements/RangeElements/Instanced*/BaseVertex`), texture
binds and uploads (`glBindTexture`, `glActiveTexture`, `glBindTextureUnit`,
`glTexImage2D`), and the immediate-mode family (`glBegin`/`glVertex*`/
`glNormal3f`/`glTexCoord2f`/`glColor3f`/`glEnd`) for legacy apps.

Two hard-won details make it work on real games:

1. **Symbol resolution.** Games (and SDL-style loaders) may resolve GL
   functions through cached `dlsym` pointers, so PLT interposition alone
   misses some calls. State that matters is therefore also *queried* at draw
   time with read-only calls: `glGetIntegerv(GL_TEXTURE_BINDING_2D)` for the
   current texture unit (plus 3D/cube pnames; `GLTIDE_TEXSCAN=1` enables a
   save/restore scan of units 0..3), and `glGetFloatv(GL_MODELVIEW_MATRIX)`
   for per-draw instancing. Queries mutate nothing.
2. **Binding enums.** `GL_ARRAY_BUFFER` is `0x8892` and
   `GL_ELEMENT_ARRAY_BUFFER` `0x8893` — an off-by-one there silently kills
   every capture (it cost this project an afternoon). Indexed bindings via
   `glBindBufferBase` are tracked separately.

`vkcap/` is a Vulkan loader layer (implicit, enable-gated by `VKCAP_ENABLE`
or `VKCAP_LOG`), installed into
`~/.local/share/vulkan/implicit_layer.d/` by `install_implicit.sh` with an
`enable_environment` gate, lsfg-style: the loader discovers it for every
Vulkan app — native and Wine/DXVK — while it stays a silent passthrough
otherwise. It logs the same capture schema as gltide.

## Capture schema (jsonl, one event per line)

```jsonc
{"ev":"drawIndexed","cb":0,"vb":[{"buf":"0x1","off":0,"range":0,"stride":56,"set":0}],
 "ib":{"buf":"0x2","off":0,"type":1},"tex":["0x7"],"mv":[16 floats col-major]}
{"ev":"drawIndexed_counts","indexCount":3,"instanceCount":1,"firstIndex":0,
 "vertexOffset":0,"firstInstance":0}
{"ev":"texture","tex":"0x7","w":2048,"h":1024,"file":".../gltide_tex_7.rgba"}
{"ev":"dumped","buf":"0x1","what":"buf","file":".../vkcap_buf_1.bin","bytes":336}
```

Vertex buffers are interleaved blobs described by an optional layout JSON
(`--layout`): `{"0x1": {"stride": 32, "attribs": [{"semantic":"POSITION",
"type":"float","comp":3,"offset":0}, ...]}}`. Without one, POSITION float3
stride 12 is assumed.

## Converter

`vkrip.py` pairs each draw with its counts event, reads the buffer dumps,
materializes texture uploads to PNG, then **dedups by content hash** (the
same mesh redrawn per frame collapses to one) and **collapses identical
modelview transforms** (a static scene becomes one instance per mesh).
Exporters:

- `.nr` v3 via `nrpy/` (container derived from the vendor's importer
  sources; `--verify` re-parses with their own `nrfile.py` and
  `nrripdesc.py` and byte-compares geometry)
- OBJ + MTL (instances written as transformed copies; materials carry
  `map_Kd` to the materialized PNGs)
- glTF 2.0 (unique meshes + one node per instance carrying its matrix;
  images/textures/samplers/PBR materials)
- FBX (binary through headless Blender importing the glTF and exporting with
  its own FBX exporter — compatible by construction, since Blender 5.2
  rejects ASCII FBX; ASCII writer is the no-Blender last resort)

## GUI and CLI

`ripperGui/ripper_gui.py` (PySide6): process list with filter, command box,
driver selector, format checkboxes, optional layout field, capture start/
stop, live stats, rip-with-verify, results panel, implicit-layer installer.
`ripper` (shell CLI): `install`, `capture -- cmd`, `rip -- cmd`,
`convert dir`. `run_gui.sh` launches the GUI inside a Wayland or X session.

## Design boundaries (documented, not open bugs)

- Texture state beyond fixed-function 2D/3D/cube unit queries (DSA sampler
  objects, bindless/image-texture paths) is not attributed per draw.
- The hand-rolled binary FBX encoder in `vkrip.py` is experimental and
  unrouted: its node skeleton is rejected by Blender's importer
  ('No GlobalSettings'); route 1 covers binary FBX whenever headless
  Blender exists.
- No native Direct3D path: DX games are covered through Wine/DXVK riding the
  Vulkan layer.
