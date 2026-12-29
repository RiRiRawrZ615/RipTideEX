# RipTideEX: native OpenGL capture design + research log (2026-12-28)

Companion to README.md. Research done via web search/fetch this session;
every claim below is tagged **seen** (source fetched/searched this session),
**inferred** (engineering reasoning), or **unknown**.

## Goal

Native (non-translated) OpenGL geometry + texture capture on Linux, as a
first-class path next to the Vulkan layer. OBJ and FBX as primary outputs,
`.nr` secondary (RiRi's spec). Must work for GL games like sm64coopdx
(SDL2 + libGL, verified on amd: ldd shows libGL/libGLX/libGLdispatch and
NO libvulkan).

## Verified facts and sources

1. **apitrace's Linux mechanism is per-API LD_PRELOAD wrapper shared
   objects** that export the full API surface: `glxtrace.so` for GLX,
   `egltrace.so` for EGL; an `LD_LIBRARY_PATH` wrapper-dir is the
   documented alternative. The README states preload "should work with the
   majority app[s]" and documents the failure class: applications holding
   global function pointers whose names collide with GL entry points.
   *seen: apitrace README mirror fetched this session (cache 27aafb533d51,
   lines ~274-290, 410-470).*
2. **dlsym(handle) searches only that object plus its dependencies**
   (man7 dlsym(3); Oracle Linker_and_Libraries Guide "Obtaining New
   Symbols"). Consequence (*inferred from these semantics*): an app whose
   loader does `dlopen("libGL.so.1")` + `dlsym(handle, "glDrawElements")`
   receives the REAL libGL symbols even when our preloaded library exports
   identically-named hooks. Export-only interposition therefore misses
   dlsym-based loaders (SDL2, GLFW, many engine loaders).
3. **SDL2 is exactly that pain point in practice**: a Steam community
   thread reports apitrace failing on Steam/SDL games with
   `sdl_gl_loadlibrary(null) fail`. *seen: search snippet this session.*
4. **amdgpu buffer objects are reached through DRM/GEM ioctls by the
   OWNING process**; kernel debugfs is root-only and command/ring-centric
   (amdgpu_ring_*, amdgpu_mqd_*, IB test nodes), with no generic
   cross-process "read this VRAM BO" node in the documented interfaces.
   *seen: docs.kernel.org amdgpu debugfs + amdgpu driver pages, snippet
   level.*
5. **Neither fleet machine has apitrace installed** (checked both). amd has
   mesa-vulkan-drivers (radv ICDs present, vulkaninfo shows NAVI21);
   nvidia does not. Zink ships inside mesa's vulkan drivers, so a Zink ICD
   on amd is *likely but unverified this session* (*unknown*).

## Interposition ladder (the roadmap, in order)

**G1 - native shim (primary build).** One LD_PRELOAD library that catches
BOTH resolution styles:
  a. export common gl* symbols directly (catches PLT-linked apps), AND
  b. interpose `dlsym`, `glXGetProcAddress`, `eglGetProcAddress` (and the
     glvnd dispatch path) so ANY GL symbol name an app resolves comes back
     as our wrapper. This is the trick that defeats SDL2-style dlsym
     loaders; fact 2 is why export-only designs fail there.
  Hooks: buffer lifecycle/mapping, all draw variants, vertex attrib
  pointers, shader sources, texture uploads, FBO texture bindings.
  At draw time, read bound VBOs via `glGetBufferSubData` / mapped-pointer
  reads and decode per the attributed layout -> mesh stream. Textures via
  `glGetTexImage` or upload tracking -> image files. Because we run INSIDE
  the owning process, this is also the legitimate version of "steal from
  GPU memory": the driver hands us BO contents through its own API.
**G2 - apitrace ally.** When apitrace is installed: trace to `.trace`,
convert with our own parser. Zero interposition risk, but needs the tool
(absent on the fleet today) and produces huge files.
**G3 - Zink tunnel.** `GALLIUM_DRIVER=zink` makes a GL game emit Vulkan
inside its process; our existing vkcap core then sees it, and the P2
device-local readback covers geometry. Fallback/cross-check, and the only
GL route needing no new hooking. Unverified until the coopdx smoke test.
**G4 - framebuffer steal.** `glReadPixels` / render-to-texture readback of
the swapchain or FBO: rendered pixels only, no raw meshes. Visual last
resort.
**G5 - VRAM steal (assessed, demoted).** Cross-process reads of the game's
VRAM BOs are not a supported userspace path on amdgpu (fact 4): GEM needs
the owner process, debugfs is root and ring-centric, PCIe BAR aperture
reads need driver page-table knowledge. In-process BO reads ARE possible
and are folded into G1's readback. Verdict: research thread, not roadmap.

## Output plan

OBJ (exists) + FBX ASCII writer (new, P3) as primary; `.nr` v3 via nrpy
secondary. Textures exported as PNG beside meshes with per-mesh references.

## Next build steps

1. G1 shim skeleton: dlsym+glXGetProcAddress interposition + draw/buffer
   hooks + glGetBufferSubData readback; test against a small SDL2/GL app
   built on amd (radv) so the dlsym-loader path is exercised for real.
2. G3 smoke test: coopdx under `GALLIUM_DRIVER=zink` + vkcap on amd.
3. Vulkan P2: device-local staging readback + vkCreateGraphicsPipelines
   vertex-layout capture (real games keep VBs device-local).
4. FBX ASCII writer.
5. Runtime-attach tiers: implicit-layer manifest drop-in, then ptrace
   dlopen-shim prototype (the "attach to running processes" requirement).

## Source list (fetched/searched 2026-12-28)

- apitrace README mirror (chromium googlesource, regal vendored copy),
  cached page 27aafb533d51.
- apitrace GitHub + apitrace.github.io (search hits).
- man7.org dlsym(3); Oracle Linker and Libraries Guide, "Obtaining New
  Symbols" (search snippets).
- Steam community thread: apitrace + SDL/Steam games, sdl_gl_loadlibrary
  failure (search snippet).
- docs.kernel.org AMDGPU DebugFS + drm/amdgpu driver pages (search snippets).
- rezural/mesh-ripper GitHub README (prior art; raw fetch returned empty
  this session, contents unknown).
- amd/nvidia local checks: ldd/strings on sm64coopdx, ICD listings,
  apitrace absence.
