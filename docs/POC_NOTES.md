# RipTideEX - FOSS Linux ripper POCs (2026-12-28)

Named **RipTideEX** by RiRi 2026-12-28. Scope decisions from the same day:
universal ripper targeting **Vulkan and OpenGL** first (DirectX planned
later), output **OBJ and FBX as primary** with `.nr` as secondary,
robust all-onscreen-meshes-and-textures capture, and a requirement to
**attach to already-running processes** (see the tier ladder in the chat
log of 2026-12-28: implicit-layer drop-in, then ptrace shim injection).
The motivation: years of game-library porting to VRChat/Unity walled off
behind proprietary ripper DRM.

Three proof-of-concept apps toward a free/Libre NinjaRipper-class tool for
Linux. Built from static RE of the official NinjaRipper 2.2.1 installer
(pulled from the pawchive CDN, unpacked with 7z; payload kept at
`/tmp/re/nr/x/files` during the session, official Python importers copied
to `official_importers/` here).

Author of the original: "blackninja" (NinjaRipper / VulkanRipper, Patreon).
These POCs are clean-room reimplementations of the *container format* and a
new capture layer; no blackninja code was copied (the importers were used
purely as the format specification, and are themselves shipped as Python
source by the vendor).

## POC A: `nrpy/` - .nr v3 writer + reader (Python, stdlib only)

* `nrpy.py` - library. Writes valid Ninja Ripper `.nr` v3 files and reads
  them back. Format derived 100% from the vendor's own `nrfile.py` /
  `nrripdesc.py` parsers (the de-facto spec).
* `make_demo.py` - generates `demo.nr` (cube + quad, textures/shaders/
  material PROP, Vulkan rip-description PROP) and verifies it THREE ways:
  1. parsed by the OFFICIAL `nrfile.py` from the installer (every field)
  2. `RipDescription.load()` from the official `nrripdesc.py` (gapi=Vulkan etc.)
  3. nrpy's own independent reader (cross-compare)
* Run: `python3 make_demo.py` -> expect `ALL CHECKS PASSED`.

Format summary (little-endian):
```
header: u32 magic 0x5049524E ("NRIP"), u32 version=3, u32 r0, u32 r1
chunk:  u32 rawSize(incl. this header), u32 tag fourcc, u32 per-tag idx
GEOM: flags(topo|stage<<2), entryCount, drawCallId, instanceCount, ripId,
      group0Id, group1Id, frameId, then (tag,idx) refs
VERT: vertexCount, vertexSize, interleaved bytes
INDX: indexCount, topology, u32 indices
VATR: attribCount, then per attrib: zstr semantic, u32 semIdx(0), u32 vaType,
      u32 offs, u32 compCount
TXTR: count, then per tex: u32 r0, u32 r1, zstr fileName (pixels are EXTERNAL files)
SHD1: count, then per shader: zstr hash
PROP: innerTag, count, then TLVs: zstr name, u16 type(1=dword,2=string), u16 len, data
```
Gotchas proven the hard way: per-tag chunk idx must equal order of
appearance; the rip-description PROP must be the FIRST prop a GEOM
references (importers match on inner tag, first-match wins); strings are
NUL-terminated and the NUL is not counted in any size field.

## POC B: `nrpy/nr_to_obj.py` - .nr to OBJ exporter

`python3 nr_to_obj.py demo.nr demo.obj` - reads via nrpy's own reader and
writes Wavefront OBJ (v/vt/vn/f, per-mesh objects). Verified: demo.obj
round-trips with correct geometry (cube 24v/12f in unit box, quad 4v/2f).

## POC C: `vkcap/` - Vulkan capture layer (C, the future ripper core)

A Vulkan loader layer that wraps draw calls + buffer binds, logs JSONL, and
dumps host-visible vertex/index buffer contents at record time.

Build: `sh build.sh` (gcc; regenerates the manifest with absolute
library_path). Run:
```
VK_LAYER_PATH=$PWD VK_INSTANCE_LAYERS=VK_LAYER_FOSS_vkcap \
VKCAP_LOG=/tmp/cap.jsonl VKCAP_DUMP_BUFFERS=1 VKCAP_DUMP_DIR=/tmp \
./vkcap_rec_test
```
* `vkcap_rec_test.c` - record-only harness (no submit): proves the full
  capture path. VERIFIED on llvmpipe AND on the NVIDIA RTX 4070: 14 JSONL
  events, dumped VB/IB bytes match the source data exactly.
* `vkcap_test.c` - fuller app (renderpass+submit). Currently segfaults at
  submit on llvmpipe / device-lost on the busy nvidia GPU because it records
  a draw with NO graphics pipeline bound (skipped shaders). Needs a real
  pipeline before submit; `spirv-as` (spirv-tools) is available on this
  machine for hand-assembled SPIR-V if no glslc exists.
* `probe.c` - minimal bind-path probe (used to isolate ABI questions).
* Env: `VKCAP_LOG`, `VKCAP_DUMP_BUFFERS=1`, `VKCAP_DUMP_DIR`, `VKCAP_DEBUG=1`.

### Loader/header gotchas discovered on this fleet (vulkan 1.4.341 headers)

These cost an afternoon; all verified by experiment:
1. **Device-first bind signatures**: `vkBindBufferMemory(VkDevice, VkBuffer,
   VkDeviceMemory, VkDeviceSize)` and friends take the device as first arg
   in these headers (older docs show 3-arg versions).
2. **Void-returning queries**: `vkGetBufferMemoryRequirements2`,
   `vkGetImageMemoryRequirements2`, `vkGetPhysicalDeviceMemoryProperties`,
   `vkGetBufferMemoryRequirements` return void in these headers.
3. **`vkResetCommandBuffer`** (not `vkCmdResetCommandBuffer`) is the real
   function/typedef name (`PFN_vkResetCommandBuffer`).
4. **Loader pNext chains carry multiple sType=47/48 nodes**: the first node
   can be `function=VK_LOADER_FEATURES` with `pLayerInfo=NULL`; you must
   keep scanning for the `VK_LAYER_LINK_INFO` node instead of breaking on
   the first loader-typed node.
5. **Manifest `library_path` is passed straight to dlopen** by this loader
   (no manifest-relative resolution observed): use an absolute path.
6. **GIPA quirk**: `pfnNextGetInstanceProcAddr(NULL,
   "vkGetPhysicalDeviceMemoryProperties")` returned NULL here; passing a
   real instance (or dlsym RTLD_DEFAULT fallback) works.
7. **Negotiate protocol**: the loader calls
   `vkNegotiateLoaderLayerInterfaceVersion` with
   `sType=LAYER_NEGOTIATE_UNINTIALIZED`; the layer fills the struct, sets
   sType to `LAYER_NEGOTIATE_INTERFACE_STRUCT`, version 2, and returns.
8. **nvidia ICD on this box device-lost on submit** while inference holds
   the GPU; llvmpipe (`VK_DRIVER_FILES=/usr/share/vulkan/icd.d/lvp_icd.x86_64.json`)
   is the reliable test target. Record-only capture is GPU-load-immune.

## POC D: `vkrip.py` - THE MESH RIPPER (capture -> .nr + OBJ)

Turns a vkcap capture directory into rippable meshes:
```sh
python3 vkrip.py CAPTURE_DIR -o out.nr --obj out.obj --verify
```
Pairs each draw event with its `*_counts` event, reads the per-handle buffer
dumps, decodes indices (u32/u16, honoring firstIndex/vertexOffset, clamping
out-of-range), extracts vertices per layout, and emits a `.nr` v3 via nrpy
plus an OBJ. `--verify` re-parses the output with the OFFICIAL nrfile.py.

VERIFIED end-to-end 2026-12-28: vkcap_rec_test capture on llvmpipe ->
3 meshes -> `ripped.nr` accepted by the official parser, geometry
byte-identical, RipDescription gapi=Vulkan; OBJ faces match the recorded
draws including the firstIndex=3 instanced draw (reads idx {1,2,0}).

Layout: default = POSITION float3 stride 12. Real games need the pipeline's
vertex-input state: pass `--layout layout.json` mapping buffer handle ->
{stride, attribs:[{semantic,type,comp,offset}]}. Automatic layout capture
(wrapping vkCreateGraphicsPipelines to record VkPipelineVertexInputStateCreateInfo)
is the documented next step.

Also fixed while building D: vkcap now dumps each buffer ONCE, keyed by
handle (`vkcap_buf_<handle>.bin`, `dumped` events carry the handle), and
all handle fields are JSON strings (bare `0x` hex numbers were invalid
JSON and broke json.loads).

## POC E: `ripperGui/` - GUI frontend (lsfg-style process selector)

PySide6 dark-theme app (`ripper_gui.py`):
- process list scanned from /proc with live filter + Refresh; selecting a
  process fills the command box so you can relaunch it under capture
- Start Capture launches the command under the vkcap layer (VK_LAYER_PATH +
  VK_INSTANCE_LAYERS + VKCAP_* env), driver combo (auto / llvmpipe),
  optional VKCAP_DEBUG verbose layer log
- live capture stats (draw events / dumps / bytes) + streaming log pane
- Rip Capture runs vkrip.py --verify into the session dir; results panel
  shows the official-parser verification line
- sessions land in `poc/captures/cap_<timestamp>/`
- `vkrun` shell wrapper for Steam launch options:
  `vkrun -- /usr/bin/mygame %command%` (add `--soft` for llvmpipe)

Verified headless (`QT_QPA_PLATFORM=offscreen`, `test_gui.py`): launch-under-
capture -> 6 draw events -> rip -> official-parser verify -> `GUI E2E: PASS`,
screenshot at `gui_preview.png`. Live launches go through `run_gui.sh`,
which auto-detects the session: KDE Plasma WAYLAND on this box means
QT_QPA_PLATFORM=wayland + XDG_RUNTIME_DIR + DBUS_SESSION_BUS_ADDRESS
(the X11/XWayland route dies with 'could not connect to display :0'
because XWayland auth doesn't cross from a non-session shell).

Honest note baked into the UI: Vulkan layers apply at LAUNCH, so the
selector's job is copying a running process's command line for relaunch
(lsfg-style UIs carry the same practical constraint).

## Runtime attach status (2026-12-28, WIP)

`gltide/inject.c` is a ptrace dlopen injector (same-user, yama scope 0):
attach, nudge out of syscall-stop via bounded PTRACE_SYSCALL rounds with an
INTERRUPT escape (blocking syscalls never hit a boundary on their own),
NX-safe two-stage stub (one-gadget mprotect of a 256KB scratch below rsp,
whose `ret` lands in stage-2 shellcode that calls dlopen), progress markers
at scratch+0x800/+0x900 read back through /proc/pid/mem, full-file maps
polling (the lib line lives far past 4K), register restore + detach so the
target resumes.

PROVEN on the live sm64coopdx session (2026-12-28 ~22:2x): attach, nudge,
mprotect, stage-2 execution, and dlopen ENTRY all happen inside the running
game (marker1=0xADDE0001 observed; game survives every attempt, no cores).
NOT YET PROVEN: dlopen completing in-process. With RTLD_NOW and RTLD_LAZY,
and on main-thread vs any-thread, the call never returns: no lib mapping,
no ctor side effects, no core dump (silent hang or handler-swallowed death).
Levers left to try: attach to a quiescent frame boundary, call dlopen with
the loader lock verified free, or replace dlopen with manual ELF mapping.
Launch-time LD_PRELOAD capture (the proven path today) is unaffected by any
of this and is what the GUI/vkrun use.

## GL capture on a real game (2026-12-29)

gltide under LD_PRELOAD captured a live sm64coopdx session on nvidia
(Nobara KDE Plasma Wayland; session env borrowed from plasmashell's
/proc/environ): 30s = 564,950 draw events, vkrip converted 369,751 meshes,
ripped.nr 250MB + gltf/bin 49MB, official-parser verify PASS.
Bug that gated it: buffer target enums were 0x8893/0x8894 instead of
GL_ARRAY_BUFFER 0x8892 / GL_ELEMENT_ARRAY_BUFFER 0x8893, so bindings never
landed in the tracked slots and every array draw bailed 'no-vbo' while
texture hooks kept working. Limits: one mesh per draw (needs dedup/merge),
gapi mislabeled Vulkan in rip_desc for GL captures, textures are raw .rgba
uploads not yet gltf materials.

## Polish phase (2026-12-29 late): formats, materials, implicit layer, CLI

- vkrip.py now exports OBJ+MTL (map_Kd), glTF 2.0 (images/textures/samplers/
  materials with baseColorTexture), FBX 7.1 ASCII (geometry+normals+UV+material
  slots), plus .nr; textures materialize from .rgba uploads to PNG via PIL.
  Verified on a synthetic 2-mesh capture: mtl/gltf carry the texture material,
  official .nr parser verify PASS.
- gltide tracks texture unit binds (glBindTexture/glActiveTexture/
  glBindTextureUnit) and stamps them into draw events; enum fix included
  (GL_TEXTURE_2D is 0x0DE1, an earlier 0x1702 typo killed all binds).
- vkcap gained an enable gate (VKCAP_ENABLE / VKCAP_LOG) so implicit installs
  stay a silent passthrough; install_implicit.sh registers VK_LAYER_riptideEX_
  capture as an IMPLICIT layer with enable_environment, lsfg-style, so native
  Vulkan AND Wine/DXVK apps are covered without launch options.
- `ripper` CLI: install | capture -- cmd | rip -- cmd | convert dir.
  End-to-end on a live coopdx session: 25s capture = 423,774 draws, 80
  textures, convert = 211,887 meshes, ripped.nr 96MB official-verify PASS,
  obj/mtl/gltf/bin/fbx all written.
- OPEN: real-game per-mesh material assignment (coopdx resolves glBindTexture
  via cached pointers the PLT hooks miss; next: debug-print the hook, or query
  bound-texture state with glGetIntegerv at draw time). Blender 5.2 rejects
  ASCII FBX and its glTF importer crashed on our file (deferred; binary FBX
  via Blender-as-encoder is the planned route once gltf import is fixed).
  Mesh dedup/merge still pending (one mesh per draw).

## Compatible FBX + glTF import fix (2026-12-29, late)

- Blender 5.2 rejects ASCII FBX outright, so vkrip's FBX route is now,
  most-compatible first: (1) headless Blender as encoder (import our glTF,
  export binary FBX with its own exporter - carries materials+textures),
  (2) hand-rolled binary FBX via Blender's io_scene_fbx encode_bin driven
  from a hand-built FBX json tree (4-tuple schema; array props pass the
  list as ONE data element with lowercase type chars; FBXVersion node
  takes a bare "I" types string), (3) ASCII last resort.
  VERIFIED: route-produced ripped.fbx imports in Blender 5.2 with
  objects=2 meshes=2 mats=1 imgs=2 uv=1.
- glTF importer crash root cause found: our buffers lacked 'uri'; added.
  Blender 5.2 now imports our glTF clean (objects=2 mats=1 imgs=1 uv=1).
- Known quirk: the hand-rolled binary FBX (fallback 2) writes but Blender's
  importer reports 'No GlobalSettings found' - its top-level skeleton
  differs from a real exporter's (missing FileId/CreationTime/Documents/
  References etc.); fallback 1 sidesteps it entirely.

## POLISHED (2026-12-29, final): real-game materials + dedup + GUI pass

- Materials on a REAL game: draw-time texture source now falls back to a
  read-only glGetIntegerv(GL_TEXTURE_BINDING_2D) query (single current unit
  by default; GLTIDE_TEXSCAN=1 enables a save/restore 0..3 unit scan),
  because coopdx resolves glBindTexture through cached pointers the PLT
  hooks miss. Hex ids are quoted in JSON (an unquoted 0x%x made captures
  invalid JSON once the query path started firing); vkrip parse_capture
  now skips malformed lines with a count instead of dying.
- Content-hash mesh dedup: a 14s coopdx capture = 129,467 tagged draws ->
  10 UNIQUE meshes (12,946x reduction): ripped.nr 5.4KB, obj+mtl with 10
  materials, gltf, binary FBX via the Blender encoder, 80 textures -> PNG,
  official-parser verify PASS. The title loop was redrawing 10 meshes ~13k
  times each; dedup is what makes captures usable.
- GUI pass (ripperGui): format checkboxes (OBJ+MTL / glTF / FBX-binary),
  optional vertex-layout field, Install-implicit-layer button, results
  panel parsing vkrip stats (dedup/materialized/wrote/verify + per-file
  sizes), offscreen-verified end to end (screenshot in session log).

## FINISHED state (2026-12-29): instancing, FBX routing, shipped

- Instancing: draw-time glGetFloatv(GL_MODELVIEW_MATRIX) capture ("mv" field,
  bracketed JSON), content-hash dedup PLUS identical-transform collapse:
  110,271 draws -> 10 unique meshes -> 10 instances (static title scene);
  glTF emits one node per instance carrying its matrix; OBJ writes
  transformed instance copies; official-parser verify PASS.
- FBX routing finalized: route 1 = headless Blender encoder via our glTF
  (binary, import-verified); route 2 = ASCII last resort; the hand-rolled
  binary encoder stays in vkrip.py as EXPERIMENTAL/unrouted (its skeleton is
  rejected by Blender's importer: 'No GlobalSettings') - documented boundary,
  not an open bug.
- Texture queries extended past 2D (3D + cube binding pnames; wrong enums
  are harmless); GLTIDE_TEXSCAN=1 gates the 0..3 unit scan.
- SHIPPED: repo at ~/Documents/AI_Output/RipTideEX (README + docs/
  HOW_IT_WORKS.md + docs/POC_NOTES.md + docs/screenshots/gui.png), commit
  aad3491, pushed to gitea (http://192.168.1.18:3000/riri/RipTideEX, private)
  AND github (RiRiRawrZ615/RipTideEX, private) per the fleet rule
  (gitea origin first, github offsite best-effort).

## Next steps (not built yet)

1. Real pipeline in `vkcap_test` (SPIR-V vert+frag via spirv-as, VkPipeline
   with vertex input state) so submits execute; then capture-on-submit.
2. ~~Capture -> .nr emitter~~ DONE: `vkrip.py` (POC D).
2b. Pipeline vertex-input capture in vkcap so --layout is automatic.
3. Shader capture (VkShaderModule SPIR-V interception) into SHD1 chunks.
4. Texture capture (image layout/output attachment readback) + TXTR entries.
5. The Windows-side equivalents (D3D wrapper RE) only if Wine routing is
   wanted instead; `d3dwrapper.dll` and `injhelper.exe` are unpacked and
   readable (`/tmp/re/nr/x/files/bin` during session).

## Provenance

* Installer: `https://n3.pawchive.pw/data/23f/53/3f53...zip` (NinjaRipper221,
  dated 2026-12-12), zip password `ninjaripper`.
* Format spec sources: `official_importers/noesis/import_nr/nrfile.py`,
  `nrripdesc.py`, `nrimp.py` (shipped inside the installer).
* All verification outputs in this session's chat log 2026-12-28.
