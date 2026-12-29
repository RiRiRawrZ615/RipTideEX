/*
 * vkcap - POC C: minimal Vulkan implicit/explicit layer that captures draw
 *          calls and (optionally) dumps vertex/index buffer contents.
 *
 * FOSS POC, MIT license, 2026-12-28. Part of the Linux ripper effort:
 * the goal is a ninja-ripper-class capture tool native to Linux. This
 * skeleton proves the layer plumbing + per-cmd-buffer bind tracking +
 * host-visible buffer readback. It logs JSONL:
 *
 *   {"ev":"drawIndexed","cb":0x..,"indexCount":3,"instanceCount":1,...,
 *    "vb":[{"buf":0x..,"off":0,"range":0,"stride":0,"set":0}],"ib":{...}}
 *
 * Env:
 *   VKCAP_LOG=/path/out.jsonl   (default ./vkcap.jsonl)
 *   VKCAP_DUMP_BUFFERS=1        also copy bound VB/IB contents to
 *                               vkcap_buf_<n>.bin when host-visible
 *
 * Limitations (POC scope, documented on purpose):
 *   - single instance/device (statics, no per-handle maps)
 *   - indirect draw counts not read back from the indirect buffer
 *   - buffer dump assumes allocation offset 0 and whole-allocation map
 *   - no multithreaded recording contention handling beyond a mutex
 */
#define _GNU_SOURCE
#include <vulkan/vulkan.h>
#include <vulkan/vk_layer.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
#include <pthread.h>
#include <dlfcn.h>
#include <inttypes.h>

#if defined(_WIN32)
#define VK_LAYER_EXPORT __declspec(dllexport)
#else
#define VK_LAYER_EXPORT __attribute__((visibility("default")))
#endif

#define LAYER_NAME "VK_LAYER_FOSS_vkcap"
/* debug tracing gated behind VKCAP_DEBUG=1 */
static int vkdbg_on(void)
{
    static int cached = -1;
    if (cached < 0) { const char *e = getenv("VKCAP_DEBUG"); cached = (e && e[0] == '1'); }
    return cached;
}
#define VKDBG(s) do { if (vkdbg_on()) { fprintf(stderr, "vkcap: %s\n", s); fflush(stderr); } } while (0)
#define MAX_CB 256
#define MAX_MEM 1024
#define MAX_SETS 16

/* ------------------------------------------------------------------ */
/* state                                                               */
/* ------------------------------------------------------------------ */

typedef struct {
    VkCommandBuffer cb;
    int valid;
    int vb_count;                       /* slots used in arrays below */
    VkBuffer vb_buf[MAX_SETS];
    VkDeviceSize vb_off[MAX_SETS];
    VkDeviceSize vb_range[MAX_SETS];
    VkDeviceSize vb_stride[MAX_SETS];
    VkBuffer ib_buf;
    VkDeviceSize ib_off;
    VkDeviceSize ib_size;
    VkIndexType ib_type;
    int ib_valid;
} cb_state;

typedef struct {
    VkBuffer buf;
    VkDeviceMemory mem;
    int valid;
} memrec;

static cb_state g_cb[MAX_CB];
static memrec g_mem[MAX_MEM];
static pthread_mutex_t g_mtx;

/* recursive: log_draw_common holds it while calling log_json */
__attribute__((constructor)) static void vkcap_init(void)
{
    pthread_mutexattr_t attr;
    pthread_mutexattr_init(&attr);
    pthread_mutexattr_settype(&attr, PTHREAD_MUTEX_RECURSIVE);
    pthread_mutex_init(&g_mtx, &attr);
    pthread_mutexattr_destroy(&attr);
}

static FILE *g_log = NULL;
static int g_dump_buffers = 0;
static char g_dump_dir[512] = ".";

/* dispatch to the next layer / driver */
static PFN_vkGetInstanceProcAddr g_next_gipa = NULL;
static PFN_vkGetDeviceProcAddr g_next_gdpa = NULL;
static VkInstance g_instance = VK_NULL_HANDLE;
static VkPhysicalDeviceMemoryProperties g_memprops;
static int g_memprops_ok = 0;
static VkDevice g_device = VK_NULL_HANDLE;

/* wrapped real device functions */
static PFN_vkCmdBindVertexBuffers p_real_bind_vb = NULL;
static PFN_vkCmdBindVertexBuffers2 p_real_bind_vb2 = NULL;
static PFN_vkCmdBindIndexBuffer p_real_bind_ib = NULL;
static PFN_vkCmdDraw p_real_draw = NULL;
static PFN_vkCmdDrawIndexed p_real_draw_indexed = NULL;
static PFN_vkCmdDrawIndirect p_real_draw_indirect = NULL;
static PFN_vkCmdDrawIndexedIndirect p_real_draw_indexed_indirect = NULL;
static PFN_vkResetCommandBuffer p_real_reset_cb = NULL;
static PFN_vkBindBufferMemory p_real_bind_mem = NULL;
static PFN_vkBindBufferMemory2 p_real_bind_mem2 = NULL;
static PFN_vkGetBufferMemoryRequirements2 p_real_get_memreq2 = NULL;
static PFN_vkMapMemory p_real_map_mem = NULL;
static PFN_vkUnmapMemory p_real_unmap_mem = NULL;

/* ------------------------------------------------------------------ */
/* logging                                                             */
/* ------------------------------------------------------------------ */

static void log_open(void)
{
    if (g_log) return;
    const char *path = getenv("VKCAP_LOG");
    const char *en = getenv("VKCAP_ENABLE");
    /* implicit-layer installs stay a no-op unless capture is requested,
     * either via VKCAP_LOG or VKCAP_ENABLE=1 */
    if ((!path || !*path) && !(en && en[0] == '1')) return;
    if (!path || !*path) path = "./vkcap.jsonl";
    g_log = fopen(path, "a");
    if (g_log) setvbuf(g_log, NULL, _IOLBF, 0);
    const char *dump = getenv("VKCAP_DUMP_BUFFERS");
    g_dump_buffers = (dump && dump[0] == '1');
    const char *ddir = getenv("VKCAP_DUMP_DIR");
    if (ddir && *ddir) snprintf(g_dump_dir, sizeof(g_dump_dir), "%s", ddir);
}

static void log_json(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
static void log_json(const char *fmt, ...)
{
    if (!g_log) return;
    char buf[4096];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(buf, sizeof(buf), fmt, ap);
    va_end(ap);
    pthread_mutex_lock(&g_mtx);
    fwrite(buf, 1, strlen(buf), g_log);
    fputc('\n', g_log);
    pthread_mutex_unlock(&g_mtx);
}

/* ------------------------------------------------------------------ */
/* state table helpers                                                 */
/* ------------------------------------------------------------------ */

static cb_state *cb_find(VkCommandBuffer cb)
{
    for (int i = 0; i < MAX_CB; i++)
        if (g_cb[i].valid && g_cb[i].cb == cb) return &g_cb[i];
    for (int i = 0; i < MAX_CB; i++)
        if (!g_cb[i].valid) {
            memset(&g_cb[i], 0, sizeof(g_cb[i]));
            g_cb[i].cb = cb;
            g_cb[i].valid = 1;
            return &g_cb[i];
        }
    return &g_cb[0]; /* table full: degrade, log once elsewhere */
}

static void mem_record(VkBuffer buf, VkDeviceMemory mem)
{
    for (int i = 0; i < MAX_MEM; i++)
        if (g_mem[i].valid && g_mem[i].buf == buf) { g_mem[i].mem = mem; return; }
    for (int i = 0; i < MAX_MEM; i++)
        if (!g_mem[i].valid) { g_mem[i].valid = 1; g_mem[i].buf = buf; g_mem[i].mem = mem; return; }
}

static VkDeviceMemory mem_find(VkBuffer buf)
{
    for (int i = 0; i < MAX_MEM; i++)
        if (g_mem[i].valid && g_mem[i].buf == buf) return g_mem[i].mem;
    return VK_NULL_HANDLE;
}

/* ------------------------------------------------------------------ */
/* buffer content dump (host-visible only)                             */
/* ------------------------------------------------------------------ */

/* one dump per unique buffer handle per run; filename keyed by handle so
 * the ripper (vkrip) can pair dumps with draw-event bindings */
static uint64_t g_dumped[256];
static int g_dumped_n = 0;

static int was_dumped(uint64_t h)
{
    for (int i = 0; i < g_dumped_n; i++) if (g_dumped[i] == h) return 1;
    return 0;
}

static void mark_dumped(uint64_t h)
{
    if (g_dumped_n < 256) g_dumped[g_dumped_n++] = h;
}

static void dump_buffer(VkBuffer buf, const char *what)
{
    if (!g_dump_buffers || buf == VK_NULL_HANDLE) return;
    uint64_t h = (uint64_t)(uintptr_t)buf;
    if (was_dumped(h)) return;
    VKDBG("dump_buffer enter");
    VkDeviceMemory mem = mem_find(buf);
    if (mem == VK_NULL_HANDLE || !p_real_get_memreq2 || !p_real_map_mem) {
        char dbg[160];
        snprintf(dbg, sizeof(dbg), "  skip: mem=%p memreq2=%p mapmem=%p",
                 (void*)mem, (void*)(size_t)p_real_get_memreq2, (void*)(size_t)p_real_map_mem);
        VKDBG(dbg);
        return;
    }

    VkBufferMemoryRequirementsInfo2 bi = { VK_STRUCTURE_TYPE_BUFFER_MEMORY_REQUIREMENTS_INFO_2, NULL, buf };
    VkMemoryRequirements2 req = { VK_STRUCTURE_TYPE_MEMORY_REQUIREMENTS_2, NULL, {0, 0, 0} };
    /* NOTE: headers 1.4.341 declare this void-returning */
    p_real_get_memreq2(g_device, &bi, &req);

    int mtype = -1;
    if (g_memprops_ok) {
        for (uint32_t i = 0; i < g_memprops.memoryTypeCount; i++)
            if ((req.memoryRequirements.memoryTypeBits & (1u << i)) &&
                (g_memprops.memoryTypes[i].propertyFlags & VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT)) {
                mtype = (int)i; break;
            }
    }
    if (mtype < 0) { VKDBG("  skip: no host-visible type"); return; }

    void *ptr = NULL;
    VkResult mr = p_real_map_mem(g_device, mem, 0, VK_WHOLE_SIZE, 0, &ptr);
    if (mr != VK_SUCCESS) { char dbg[128]; snprintf(dbg, sizeof(dbg), "  map failed %d", (int)mr); VKDBG(dbg); return; }
    char path[600];
    snprintf(path, sizeof(path), "%s/vkcap_buf_%" PRIx64 ".bin", g_dump_dir, h);
    { char dbg[600]; snprintf(dbg, sizeof(dbg), "  dumping to %s (%" PRIu64 " bytes)", path, (uint64_t)req.memoryRequirements.size); VKDBG(dbg); }
    FILE *f = fopen(path, "wb");
    if (!f) { VKDBG("  fopen FAILED"); }
    if (f) {
        fwrite(ptr, 1, (size_t)req.memoryRequirements.size, f);
        fclose(f);
        mark_dumped(h);
        log_json("{\"ev\":\"dumped\",\"buf\":\"0x%" PRIx64 "\",\"what\":\"%s\",\"file\":\"%s\",\"bytes\":%" PRIu64 "}",
                 h, what, path, (uint64_t)req.memoryRequirements.size);
    }
    p_real_unmap_mem(g_device, mem);
}

/* ------------------------------------------------------------------ */
/* bind tracking                                                       */
/* ------------------------------------------------------------------ */

static void record_vb(cb_state *st, uint32_t firstSet, uint32_t bindCount,
                      const VkBuffer *pBuffers, const VkDeviceSize *pOffsets,
                      const VkDeviceSize *pRanges, const VkDeviceSize *pStrides)
{
    for (uint32_t i = 0; i < bindCount && firstSet + i < MAX_SETS; i++) {
        uint32_t s = firstSet + i;
        st->vb_buf[s] = pBuffers ? pBuffers[i] : VK_NULL_HANDLE;
        st->vb_off[s] = pOffsets ? pOffsets[i] : 0;
        st->vb_range[s] = pRanges ? pRanges[i] : 0;
        st->vb_stride[s] = pStrides ? pStrides[i] : 0;
        if ((int)s >= st->vb_count) st->vb_count = (int)s + 1;
    }
}

/* ------------------------------------------------------------------ */
/* wrapped entry points                                                */
/* ------------------------------------------------------------------ */

VK_LAYER_EXPORT VKAPI_ATTR void VKAPI_CALL
vkcap_BindVertexBuffers(VkCommandBuffer cb, uint32_t firstSet, uint32_t bindCount,
                        const VkBuffer *pBuffers, const VkDeviceSize *pOffsets)
{
    VKDBG("BindVertexBuffers");
    pthread_mutex_lock(&g_mtx);
    record_vb(cb_find(cb), firstSet, bindCount, pBuffers, pOffsets, NULL, NULL);
    pthread_mutex_unlock(&g_mtx);
    if (p_real_bind_vb) p_real_bind_vb(cb, firstSet, bindCount, pBuffers, pOffsets);
}

VK_LAYER_EXPORT VKAPI_ATTR void VKAPI_CALL
vkcap_BindVertexBuffers2(VkCommandBuffer cb, uint32_t firstSet, uint32_t bindCount,
                         const VkBuffer *pBuffers, const VkDeviceSize *pOffsets,
                         const VkDeviceSize *pRanges, const VkDeviceSize *pStrides)
{
    pthread_mutex_lock(&g_mtx);
    record_vb(cb_find(cb), firstSet, bindCount, pBuffers, pOffsets, pRanges, pStrides);
    pthread_mutex_unlock(&g_mtx);
    if (p_real_bind_vb2) p_real_bind_vb2(cb, firstSet, bindCount, pBuffers, pOffsets, pRanges, pStrides);
}

VK_LAYER_EXPORT VKAPI_ATTR void VKAPI_CALL
vkcap_BindIndexBuffer(VkCommandBuffer cb, VkBuffer buffer, VkDeviceSize offset, VkIndexType type)
{
    VKDBG("BindIndexBuffer");
    pthread_mutex_lock(&g_mtx);
    cb_state *st = cb_find(cb);
    st->ib_buf = buffer; st->ib_off = offset; st->ib_type = type; st->ib_size = 0; st->ib_valid = 1;
    pthread_mutex_unlock(&g_mtx);
    if (p_real_bind_ib) p_real_bind_ib(cb, buffer, offset, type);
}

static void log_draw_common(const char *ev, VkCommandBuffer cb)
{
    pthread_mutex_lock(&g_mtx);
    cb_state *st = cb_find(cb);
    char vbs[2048]; int vn = 0;
    vn += snprintf(vbs + vn, sizeof(vbs) - vn, "[");
    for (int s = 0; s < st->vb_count && vn < (int)sizeof(vbs) - 128; s++) {
        if (st->vb_buf[s] == VK_NULL_HANDLE) continue;
        vn += snprintf(vbs + vn, sizeof(vbs) - vn, "%s{\"buf\":\"0x%" PRIx64 "\",\"off\":%" PRIu64 ",\"range\":%" PRIu64 ",\"stride\":%" PRIu64 ",\"set\":%d}",
                       s ? "," : "", (uint64_t)(uintptr_t)st->vb_buf[s],
                       (uint64_t)st->vb_off[s], (uint64_t)st->vb_range[s],
                       (uint64_t)st->vb_stride[s], s);
    }
    vn += snprintf(vbs + vn, sizeof(vbs) - vn, "]");
    char ib[160]; int in = 0; (void)in;
    if (st->ib_valid && st->ib_buf != VK_NULL_HANDLE)
        in = snprintf(ib, sizeof(ib), ",\"ib\":{\"buf\":\"0x%" PRIx64 "\",\"off\":%" PRIu64 ",\"type\":%d}",
                      (uint64_t)(uintptr_t)st->ib_buf, (uint64_t)st->ib_off, (int)st->ib_type);
    log_json("{\"ev\":\"%s\",\"cb\":\"0x%" PRIx64 "\",\"vb\":%s%s}", ev,
             (uint64_t)(uintptr_t)cb, vbs, ib);
    pthread_mutex_unlock(&g_mtx);

    if (g_dump_buffers) {
        for (int s = 0; s < st->vb_count; s++)
            if (st->vb_buf[s]) dump_buffer(st->vb_buf[s], "vb");
        if (st->ib_valid) dump_buffer(st->ib_buf, "ib");
    }
}

VK_LAYER_EXPORT VKAPI_ATTR void VKAPI_CALL
vkcap_CmdDraw(VkCommandBuffer cb, uint32_t vertexCount, uint32_t instanceCount,
              uint32_t firstVertex, uint32_t firstInstance)
{
    log_draw_common("draw", cb);
    if (p_real_draw) p_real_draw(cb, vertexCount, instanceCount, firstVertex, firstInstance);
    log_json("{\"ev\":\"draw_counts\",\"vertexCount\":%u,\"instanceCount\":%u,\"firstVertex\":%u,\"firstInstance\":%u}",
             vertexCount, instanceCount, firstVertex, firstInstance);
}

VK_LAYER_EXPORT VKAPI_ATTR void VKAPI_CALL
vkcap_CmdDrawIndexed(VkCommandBuffer cb, uint32_t indexCount, uint32_t instanceCount,
                     uint32_t firstIndex, int32_t vertexOffset, uint32_t firstInstance)
{
    VKDBG("CmdDrawIndexed");
    log_draw_common("drawIndexed", cb);
    if (p_real_draw_indexed) p_real_draw_indexed(cb, indexCount, instanceCount, firstIndex, vertexOffset, firstInstance);
    log_json("{\"ev\":\"drawIndexed_counts\",\"indexCount\":%u,\"instanceCount\":%u,\"firstIndex\":%u,\"vertexOffset\":%d,\"firstInstance\":%u}",
             indexCount, instanceCount, firstIndex, (int)vertexOffset, firstInstance);
}

VK_LAYER_EXPORT VKAPI_ATTR void VKAPI_CALL
vkcap_CmdDrawIndirect(VkCommandBuffer cb, VkBuffer buffer, VkDeviceSize offset,
                      uint32_t drawCount, uint32_t stride)
{
    log_draw_common("drawIndirect", cb);
    if (p_real_draw_indirect) p_real_draw_indirect(cb, buffer, offset, drawCount, stride);
    log_json("{\"ev\":\"drawIndirect_counts\",\"drawCount\":%u,\"stride\":%u,\"note\":\"device-side counts not read back (POC)\"}",
             drawCount, stride);
}

VK_LAYER_EXPORT VKAPI_ATTR void VKAPI_CALL
vkcap_CmdDrawIndexedIndirect(VkCommandBuffer cb, VkBuffer buffer, VkDeviceSize offset,
                             uint32_t drawCount, uint32_t stride)
{
    log_draw_common("drawIndexedIndirect", cb);
    if (p_real_draw_indexed_indirect) p_real_draw_indexed_indirect(cb, buffer, offset, drawCount, stride);
    log_json("{\"ev\":\"drawIndexedIndirect_counts\",\"drawCount\":%u,\"stride\":%u,\"note\":\"device-side counts not read back (POC)\"}",
             drawCount, stride);
}

VK_LAYER_EXPORT VKAPI_ATTR void VKAPI_CALL
vkcap_ResetCommandBuffer(VkCommandBuffer cb, VkCommandBufferResetFlags flags)
{
    pthread_mutex_lock(&g_mtx);
    cb_state *st = cb_find(cb);
    memset(st, 0, sizeof(*st));
    st->cb = cb; st->valid = 1;
    pthread_mutex_unlock(&g_mtx);
    if (p_real_reset_cb) p_real_reset_cb(cb, flags);
}

/* NOTE: headers 1.4.341 use the device-first bind signature */
VK_LAYER_EXPORT VKAPI_ATTR VkResult VKAPI_CALL
vkcap_BindBufferMemory(VkDevice device, VkBuffer buffer, VkDeviceMemory memory, VkDeviceSize memoryOffset)
{
    VKDBG("BindBufferMemory");
    mem_record(buffer, memory);
    if (p_real_bind_mem) return p_real_bind_mem(device, buffer, memory, memoryOffset);
    return VK_ERROR_INITIALIZATION_FAILED;
}

VK_LAYER_EXPORT VKAPI_ATTR VkResult VKAPI_CALL
vkcap_BindBufferMemory2(VkDevice device, uint32_t bindCount, const VkBindBufferMemoryInfo *pBinds)
{
    for (uint32_t i = 0; i < bindCount; i++)
        mem_record(pBinds[i].buffer, pBinds[i].memory);
    if (p_real_bind_mem2) return p_real_bind_mem2(device, bindCount, pBinds);
    return VK_ERROR_INITIALIZATION_FAILED;
}

/* passthroughs we need on the device chain but do not interpret */
VK_LAYER_EXPORT VKAPI_ATTR void VKAPI_CALL
vkcap_GetBufferMemoryRequirements2(VkDevice device, const VkBufferMemoryRequirementsInfo2 *pInfo,
                                   VkMemoryRequirements2 *pFeatures)
{
    if (p_real_get_memreq2) p_real_get_memreq2(device, pInfo, pFeatures);
}
VK_LAYER_EXPORT VKAPI_ATTR VkResult VKAPI_CALL
vkcap_MapMemory(VkDevice device, VkDeviceMemory memory, VkDeviceSize offset,
                VkDeviceSize size, VkMemoryMapFlags flags, void **ppData)
{
    if (p_real_map_mem) return p_real_map_mem(device, memory, offset, size, flags, ppData);
    return VK_ERROR_INITIALIZATION_FAILED;
}
VK_LAYER_EXPORT VKAPI_ATTR void VKAPI_CALL
vkcap_UnmapMemory(VkDevice device, VkDeviceMemory memory)
{
    if (p_real_unmap_mem) p_real_unmap_mem(device, memory);
}

/* ------------------------------------------------------------------ */
/* loader interface                                                    */
/* ------------------------------------------------------------------ */

static PFN_vkVoidFunction VKAPI_CALL layer_gdpa(VkDevice device, const char *name);
static PFN_vkVoidFunction VKAPI_CALL layer_gipa(VkInstance instance, const char *name);

VK_LAYER_EXPORT VKAPI_ATTR VkResult VKAPI_CALL
vkcap_CreateInstance(const VkInstanceCreateInfo *pCreateInfo,
                     const VkAllocationCallbacks *pAllocator, VkInstance *pInstance);
VK_LAYER_EXPORT VKAPI_ATTR VkResult VKAPI_CALL
vkcap_CreateDevice(VkPhysicalDevice physicalDevice, const VkDeviceCreateInfo *pCreateInfo,
                   const VkAllocationCallbacks *pAllocator, VkDevice *pDevice);

VK_LAYER_EXPORT VKAPI_ATTR VkResult VKAPI_CALL
vkNegotiateLoaderLayerInterfaceVersion(VkNegotiateLayerInterface *pVersionStruct)
{
    VKDBG("negotiate enter");
    if (!pVersionStruct)
        return VK_ERROR_INITIALIZATION_FAILED;
    if (pVersionStruct->loaderLayerInterfaceVersion < 2)
        return VK_ERROR_INITIALIZATION_FAILED;
    /* NB: loader calls us with sType == LAYER_NEGOTIATE_UNINTIALIZED first;
     * we fill the struct and mark it as the interface struct. */
    pVersionStruct->sType = LAYER_NEGOTIATE_INTERFACE_STRUCT;
    pVersionStruct->loaderLayerInterfaceVersion = 2;
    pVersionStruct->pfnGetInstanceProcAddr = layer_gipa;
    pVersionStruct->pfnGetDeviceProcAddr = layer_gdpa;
    pVersionStruct->pfnGetPhysicalDeviceProcAddr = NULL;
    VKDBG("negotiate done");
    return VK_SUCCESS;
}

static PFN_vkVoidFunction VKAPI_CALL layer_gdpa(VkDevice device, const char *name)
{
    if (!strcmp(name, "vkCmdBindVertexBuffers")) return (PFN_vkVoidFunction)vkcap_BindVertexBuffers;
    if (!strcmp(name, "vkCmdBindVertexBuffers2")) return (PFN_vkVoidFunction)vkcap_BindVertexBuffers2;
    if (!strcmp(name, "vkCmdBindIndexBuffer")) return (PFN_vkVoidFunction)vkcap_BindIndexBuffer;
    if (!strcmp(name, "vkCmdDraw")) return (PFN_vkVoidFunction)vkcap_CmdDraw;
    if (!strcmp(name, "vkCmdDrawIndexed")) return (PFN_vkVoidFunction)vkcap_CmdDrawIndexed;
    if (!strcmp(name, "vkCmdDrawIndirect")) return (PFN_vkVoidFunction)vkcap_CmdDrawIndirect;
    if (!strcmp(name, "vkCmdDrawIndexedIndirect")) return (PFN_vkVoidFunction)vkcap_CmdDrawIndexedIndirect;
    if (!strcmp(name, "vkResetCommandBuffer")) return (PFN_vkVoidFunction)vkcap_ResetCommandBuffer;
    if (!strcmp(name, "vkBindBufferMemory")) return (PFN_vkVoidFunction)vkcap_BindBufferMemory;
    if (!strcmp(name, "vkBindBufferMemory2")) return (PFN_vkVoidFunction)vkcap_BindBufferMemory2;
    if (!strcmp(name, "vkGetBufferMemoryRequirements2")) return (PFN_vkVoidFunction)vkcap_GetBufferMemoryRequirements2;
    if (!strcmp(name, "vkMapMemory")) return (PFN_vkVoidFunction)vkcap_MapMemory;
    if (!strcmp(name, "vkUnmapMemory")) return (PFN_vkVoidFunction)vkcap_UnmapMemory;
    return g_next_gdpa ? g_next_gdpa(device, name) : NULL;
}

static PFN_vkVoidFunction VKAPI_CALL layer_gipa(VkInstance instance, const char *name)
{
    if (!strcmp(name, "vkCreateInstance")) return (PFN_vkVoidFunction)vkcap_CreateInstance;
    if (!strcmp(name, "vkCreateDevice")) return (PFN_vkVoidFunction)vkcap_CreateDevice;
    return g_next_gipa ? g_next_gipa(instance, name) : NULL;
}

VK_LAYER_EXPORT VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL
vkcap_GetDeviceProcAddr(VkDevice device, const char *name) { return layer_gdpa(device, name); }

VK_LAYER_EXPORT VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL
vkcap_GetInstanceProcAddr(VkInstance instance, const char *name) { return layer_gipa(instance, name); }

/* instance/device creation: grab the chain, fetch real functions */

static void fetch_device_procs(void)
{
    if (!g_next_gdpa) return;
    p_real_bind_vb  = (PFN_vkCmdBindVertexBuffers)g_next_gdpa(g_device, "vkCmdBindVertexBuffers");
    p_real_bind_vb2 = (PFN_vkCmdBindVertexBuffers2)g_next_gdpa(g_device, "vkCmdBindVertexBuffers2");
    p_real_bind_ib  = (PFN_vkCmdBindIndexBuffer)g_next_gdpa(g_device, "vkCmdBindIndexBuffer");
    p_real_draw     = (PFN_vkCmdDraw)g_next_gdpa(g_device, "vkCmdDraw");
    p_real_draw_indexed = (PFN_vkCmdDrawIndexed)g_next_gdpa(g_device, "vkCmdDrawIndexed");
    p_real_draw_indirect = (PFN_vkCmdDrawIndirect)g_next_gdpa(g_device, "vkCmdDrawIndirect");
    p_real_draw_indexed_indirect = (PFN_vkCmdDrawIndexedIndirect)g_next_gdpa(g_device, "vkCmdDrawIndexedIndirect");
    p_real_reset_cb = (PFN_vkResetCommandBuffer)g_next_gdpa(g_device, "vkResetCommandBuffer");
    p_real_bind_mem = (PFN_vkBindBufferMemory)g_next_gdpa(g_device, "vkBindBufferMemory");
    p_real_bind_mem2 = (PFN_vkBindBufferMemory2)g_next_gdpa(g_device, "vkBindBufferMemory2");
    p_real_get_memreq2 = (PFN_vkGetBufferMemoryRequirements2)g_next_gdpa(g_device, "vkGetBufferMemoryRequirements2");
    p_real_map_mem  = (PFN_vkMapMemory)g_next_gdpa(g_device, "vkMapMemory");
    p_real_unmap_mem = (PFN_vkUnmapMemory)g_next_gdpa(g_device, "vkUnmapMemory");
}

VK_LAYER_EXPORT VKAPI_ATTR VkResult VKAPI_CALL
vkcap_CreateInstance(const VkInstanceCreateInfo *pCreateInfo,
                     const VkAllocationCallbacks *pAllocator, VkInstance *pInstance)
{
    (void)pAllocator;
    VKDBG("CreateInstance enter");
    log_open();
    /* find loader link info */
    {
        char dbg[256];
        snprintf(dbg, sizeof(dbg), "CreateInstance pNext=%p", (void*)pCreateInfo->pNext);
        VKDBG(dbg);
        for (const VkBaseOutStructure *s = (const VkBaseOutStructure *)pCreateInfo->pNext; s; s = s->pNext) {
            snprintf(dbg, sizeof(dbg), "  node sType=%d pNext=%p", (int)s->sType, (void*)s->pNext);
            VKDBG(dbg);
            if (s->sType == VK_STRUCTURE_TYPE_LOADER_INSTANCE_CREATE_INFO) {
                const VkLayerInstanceCreateInfo *li = (const VkLayerInstanceCreateInfo *)s;
                snprintf(dbg, sizeof(dbg), "  loader node function=%d pLayerInfo=%p",
                         (int)li->function, (void*)li->u.pLayerInfo);
                VKDBG(dbg);
                /* NB: the chain can carry several loader nodes (e.g. LOADER_FEATURES
                 * first); keep scanning until the LINK_INFO node shows up. */
                if (li->function == VK_LAYER_LINK_INFO && li->u.pLayerInfo) {
                    g_next_gipa = li->u.pLayerInfo->pfnNextGetInstanceProcAddr;
                    snprintf(dbg, sizeof(dbg), "  g_next_gipa=%p", (void*)g_next_gipa);
                    VKDBG(dbg);
                    break;
                }
            }
        }
    }
    VKDBG("CreateInstance chain scanned");
    if (!g_next_gipa) return VK_ERROR_INITIALIZATION_FAILED;

    PFN_vkCreateInstance real_ci =
        (PFN_vkCreateInstance)g_next_gipa(NULL, "vkCreateInstance");
    { char dbg[128]; snprintf(dbg, sizeof(dbg), "real_ci=%p", (void*)real_ci); VKDBG(dbg); }
    if (!real_ci) return VK_ERROR_INITIALIZATION_FAILED;

    VKDBG("calling real_ci now");
    VkResult r = real_ci(pCreateInfo, pAllocator, pInstance);
    { char dbg[128]; snprintf(dbg, sizeof(dbg), "real_ci returned %d", (int)r); VKDBG(dbg); }
    VKDBG("CreateInstance real_ci returned");
    if (r == VK_SUCCESS) {
        g_instance = *pInstance;
        log_json("{\"ev\":\"createInstance\",\"layer\":\"" LAYER_NAME "\"}");
    }
    return r;
}

VK_LAYER_EXPORT VKAPI_ATTR VkResult VKAPI_CALL
vkcap_CreateDevice(VkPhysicalDevice physicalDevice, const VkDeviceCreateInfo *pCreateInfo,
                   const VkAllocationCallbacks *pAllocator, VkDevice *pDevice)
{
    PFN_vkGetDeviceProcAddr next_gdpa = NULL;
    PFN_vkGetInstanceProcAddr next_gipa_dev = NULL;
    for (const VkBaseOutStructure *s = (const VkBaseOutStructure *)pCreateInfo->pNext; s; s = s->pNext) {
        if (s->sType == VK_STRUCTURE_TYPE_LOADER_DEVICE_CREATE_INFO) {
            const VkLayerDeviceCreateInfo *li = (const VkLayerDeviceCreateInfo *)s;
            /* same as instance: scan past non-LINK_INFO loader nodes */
            if (li->function == VK_LAYER_LINK_INFO && li->u.pLayerInfo) {
                next_gipa_dev = li->u.pLayerInfo->pfnNextGetInstanceProcAddr;
                next_gdpa = li->u.pLayerInfo->pfnNextGetDeviceProcAddr;
                break;
            }
        }
    }
    VKDBG("CreateDevice enter");
    if (!next_gdpa || !next_gipa_dev) return VK_ERROR_INITIALIZATION_FAILED;
    g_next_gdpa = next_gdpa;
    if (!g_next_gipa) g_next_gipa = next_gipa_dev;

    PFN_vkCreateDevice real_cd = (PFN_vkCreateDevice)next_gipa_dev(NULL, "vkCreateDevice");
    if (!real_cd) return VK_ERROR_INITIALIZATION_FAILED;

    VkResult r = real_cd(physicalDevice, pCreateInfo, pAllocator, pDevice);
    VKDBG("CreateDevice real_cd returned");
    if (r != VK_SUCCESS) return r;

    g_device = *pDevice;
    fetch_device_procs();
    VKDBG("CreateDevice procs fetched");

    /* read-only query: try GIPA (with and without instance), then dlsym fallback.
     * This loader's GIPA returned NULL for the v1 name with a NULL instance. */
    PFN_vkGetPhysicalDeviceMemoryProperties gp = NULL;
    if (g_instance)
        gp = (PFN_vkGetPhysicalDeviceMemoryProperties)g_next_gipa(g_instance, "vkGetPhysicalDeviceMemoryProperties");
    if (!gp && g_next_gipa)
        gp = (PFN_vkGetPhysicalDeviceMemoryProperties)g_next_gipa(NULL, "vkGetPhysicalDeviceMemoryProperties");
    if (!gp)
        gp = (PFN_vkGetPhysicalDeviceMemoryProperties)dlsym(RTLD_DEFAULT, "vkGetPhysicalDeviceMemoryProperties");
    { char dbg[160]; snprintf(dbg, sizeof(dbg), "memprops gp=%p", (void*)(size_t)gp); VKDBG(dbg); }
    if (gp) {
        gp(physicalDevice, &g_memprops);   /* void-returning in 1.4.341 headers */
        g_memprops_ok = 1;
        char dbg[160]; snprintf(dbg, sizeof(dbg), "memprops ok typeCount=%u", g_memprops.memoryTypeCount);
        VKDBG(dbg);
    }
    log_json("{\"ev\":\"createDevice\",\"layer\":\"" LAYER_NAME "\"}");
    return VK_SUCCESS;
}
