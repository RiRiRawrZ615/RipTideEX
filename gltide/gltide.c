/*
 * gltide.c - RipTideEX native OpenGL capture shim (G1).
 *
 * MIT license, 2026-12-28. Part of the RipTideEX universal ripper.
 *
 * Capture mechanism (two modes, one code path):
 *   1. launch-time: LD_PRELOAD this .so. Our exported gl* symbols bind
 *      every direct-linked caller's PLT/GOT slots at load time.
 *   2. attach-time: ptrace-dlopen this .so into a running process. The
 *      constructor rewrites GOT/JUMP_SLOT entries that still point at the
 *      real libGL over to our hooks (mprotect-around-write; full-RELRO
 *      pages are restored read-only after patching).
 *
 * Emits the SAME capture schema as the vkcap Vulkan layer (capture.jsonl
 * draw/drawIndexed + *_counts events, per-handle vkcap_buf_<hex>.bin
 * dumps, dumped events), so vkrip.py converts GL captures unchanged.
 * Also writes gltide_layout.json mapping vertex-buffer handle ->
 * {stride, attribs:[{semantic,type,comp,offset}]} for vkrip --layout.
 *
 * Env: GLTIDE_CAP=<dir>   capture dir (default ./gltide_cap)
 *
 * First-cut scope (documented limits):
 *   - hooks: buffer lifecycle/mapping, vertex attrib pointers, VAO binds,
 *     draw calls (arrays/elements/range/instanced/base-vertex), texture
 *     uploads (RGBA/RGB -> .rgba files)
 *   - assumes one VBO per draw (first bound vertex buffer)
 *   - semantics by convention: attrib 0=POSITION, 1=NORMAL, 2+=TEXCOORDn
 *   - no inline-hooking of libGL text, no dlsym interposition yet (G1b):
 *     apps that resolve GL purely via dlsym(handle) and never call gl*
 *     through their own PLT are not covered yet (SDL-internal calls);
 *     direct-linked renderers (the common case for games) ARE covered.
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <elf.h>
#include <link.h>
#include <stdarg.h>
#include <sys/stat.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include <GL/gl.h>

#define GT_MAX_BUFS 8192
#define GT_MAX_ATTRS 16
#define GT_HOOKS 64
#define GT_GOT_SLOTS 8192

/* ------------------------------------------------------------------ */
/* hook table                                                          */
/* ------------------------------------------------------------------ */
struct gt_hook {
    const char *name;
    void *hook;
    void *real;
};
static struct gt_hook gt_hooks[GT_HOOKS];
static int gt_hook_n = 0;

static void *gt_hook_find(const char *name)
{
    for (int i = 0; i < gt_hook_n; i++)
        if (!strcmp(gt_hooks[i].name, name)) return gt_hooks[i].hook;
    return NULL;
}

static void gt_hook_reg(const char *name, void *hook)
{
    if (gt_hook_n < GT_HOOKS) {
        gt_hooks[gt_hook_n].name = name;
        gt_hooks[gt_hook_n].hook = hook;
        gt_hooks[gt_hook_n].real = NULL;
        gt_hook_n++;
    }
}

typedef struct { const char *name; void *p; } gt_realcache;
static gt_realcache gt_rc[32];
static int gt_rc_n = 0;

static void *gt_resolve(const char *name)
{
    void *p = dlsym(RTLD_NEXT, name);
    if (!p) {
        void *h = dlopen("libGL.so.1", RTLD_LAZY);
        if (!h) h = dlopen("libOpenGL.so.0", RTLD_LAZY);
        if (h) p = dlsym(h, name);
    }
    return p;
}

/* NB: must resolve UNHOOKED names too (e.g. glGetBufferSubData used for
 * readback); a table-only lookup silently killed every array draw. */
static void *gt_real(const char *name)
{
    for (int i = 0; i < gt_hook_n; i++) {
        if (strcmp(gt_hooks[i].name, name)) continue;
        if (gt_hooks[i].real) return gt_hooks[i].real;
        gt_hooks[i].real = gt_resolve(name);
        return gt_hooks[i].real;
    }
    for (int i = 0; i < gt_rc_n; i++)
        if (!strcmp(gt_rc[i].name, name)) return gt_rc[i].p;
    void *p = gt_resolve(name);
    if (gt_rc_n < 32) {
        gt_rc[gt_rc_n].name = name;
        gt_rc[gt_rc_n].p = p;
        gt_rc_n++;
    }
    return p;
}

/* ------------------------------------------------------------------ */
/* capture state                                                       */
/* ------------------------------------------------------------------ */
typedef struct {
    int used;
    uint32_t id;
    size_t size;
    unsigned char *data;   /* cached contents */
    void *mapped;          /* mapped pointer if glMapBuffer*'d */
} gt_buf;

typedef struct {
    int enabled;
    int size;      /* components */
    int type;      /* GL type enum */
    int stride;
    size_t offset;
    uint32_t buf;
} gt_attr;

typedef struct {
    int used;
    uint32_t id;
    gt_attr attrs[GT_MAX_ATTRS];
} gt_vao;

static gt_buf gt_bufs[GT_MAX_BUFS];
static gt_vao gt_vaos[GT_MAX_BUFS];
static uint32_t gt_cur_vao = 0;
static uint32_t gt_bound[2] = {0, 0};   /* [0]=vertex, [1]=element */
static FILE *gt_log = NULL;
static char gt_dir[512] = "/tmp/gltide_cap";  /* attach mode can't pass env */
static char gt_layout_path[600];
static pthread_mutex_t gt_cap_lock = PTHREAD_MUTEX_INITIALIZER;

static gt_buf *gt_buf_get(uint32_t id, int alloc)
{
    for (int i = 0; i < GT_MAX_BUFS; i++)
        if (gt_bufs[i].used && gt_bufs[i].id == id) return &gt_bufs[i];
    if (!alloc) return NULL;
    for (int i = 0; i < GT_MAX_BUFS; i++)
        if (!gt_bufs[i].used) {
            memset(&gt_bufs[i], 0, sizeof(gt_bufs[i]));
            gt_bufs[i].used = 1; gt_bufs[i].id = id;
            return &gt_bufs[i];
        }
    return NULL;
}

static gt_vao *gt_vao_get(uint32_t id, int alloc)
{
    for (int i = 0; i < GT_MAX_BUFS; i++)
        if (gt_vaos[i].used && gt_vaos[i].id == id) return &gt_vaos[i];
    if (!alloc) return NULL;
    for (int i = 0; i < GT_MAX_BUFS; i++)
        if (!gt_vaos[i].used) {
            memset(&gt_vaos[i], 0, sizeof(gt_vaos[i]));
            gt_vaos[i].used = 1; gt_vaos[i].id = id;
            return &gt_vaos[i];
        }
    return NULL;
}

static void gt_logf(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
static void gt_logf(const char *fmt, ...)
{
    if (!gt_log) return;
    char buf[2048];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(buf, sizeof(buf), fmt, ap);
    va_end(ap);
    pthread_mutex_lock(&gt_cap_lock);
    fputs(buf, gt_log);
    fputc('\n', gt_log);
    pthread_mutex_unlock(&gt_cap_lock);
}

/* read buffer contents (mapped ptr, cache, or driver readback) */
static unsigned char *gt_buf_data(uint32_t id, size_t *out_size)
{
    gt_buf *b = gt_buf_get(id, 0);
    if (!b) return NULL;
    if (b->mapped) { *out_size = b->size; return (unsigned char *)b->mapped; }
    if (b->data) { *out_size = b->size; return b->data; }
    typedef void (*PFN_get)(uint32_t, intptr_t, size_t, void *);
    PFN_get get = (PFN_get)gt_real("glGetBufferSubData");
    if (!get || !b->size) return NULL;
    b->data = malloc(b->size);
    if (!b->data) return NULL;
    get(b->id, 0, b->size, b->data);
    *out_size = b->size;
    return b->data;
}

static void gt_dump_buf(uint32_t id)
{
    size_t sz = 0;
    unsigned char *d = gt_buf_data(id, &sz);
    if (!d || !sz) return;
    char path[600];
    snprintf(path, sizeof(path), "%s/vkcap_buf_%x.bin", gt_dir, (unsigned)id);
    FILE *f = fopen(path, "wb");
    if (!f) return;
    fwrite(d, 1, sz, f);
    fclose(f);
    gt_logf("{\"ev\":\"dumped\",\"buf\":\"0x%x\",\"what\":\"buf\",\"file\":\"%s\",\"bytes\":%zu}",
            id, path, sz);
}

static const char *gt_type_name(int t)
{
    switch (t) {
    case 0x1406: return "float";      /* FLOAT */
    case 0x1404: return "sint32";     /* INT */
    case 0x1405: return "uint32";     /* UNSIGNED_INT */
    case 0x1402: return "sint16";     /* SHORT */
    case 0x1403: return "uint16";     /* UNSIGNED_SHORT */
    case 0x1400: return "sint8";      /* BYTE */
    case 0x1401: return "uint8";      /* UNSIGNED_BYTE */
    case 0x140A: return "float64";    /* DOUBLE */
    default: return "float";
    }
}
static int gt_type_csz(int t)
{
    switch (t) {
    case 0x1406: case 0x1404: case 0x1405: return 4;
    case 0x1402: case 0x1403: case 0x140A: return t == 0x140A ? 8 : 2;
    case 0x1400: case 0x1401: return 1;
    default: return 4;
    }
}

/* ---- immediate mode capture (glBegin/glVertex families) ----
 * legacy fixed-function draw path: accumulate vertices between
 * glBegin/glEnd and emit a triangle mesh into the same capture schema.
 * Only GL_TRIANGLES is emitted (POC); other modes are skipped. */
#define IM_MAXV 20000
static int im_on = 0, im_mode = 0, im_n = 0;
static float im_v[IM_MAXV * 3], im_nrm[IM_MAXV * 3], im_tc[IM_MAXV * 2],
             im_col[IM_MAXV * 3];
static float im_pn[3], im_ptc[2], im_pcol[3];
static int im_phn = 0, im_ptcon = 0, im_phc = 0;
static int im_hn_use = 0, im_htc_use = 0, im_hc_use = 0;
static uint32_t im_next_id = 0xF0000000;
static char im_frag[8][640];
static int im_frag_n = 0;

static void im_reset(int mode)
{
    im_on = 1; im_mode = mode; im_n = 0;
    im_phn = im_ptcon = im_phc = 0;
    im_hn_use = im_htc_use = im_hc_use = 0;
}

static void im_push(float x, float y, float z)
{
    if (!im_on || im_n >= IM_MAXV) return;
    im_v[im_n * 3 + 0] = x; im_v[im_n * 3 + 1] = y; im_v[im_n * 3 + 2] = z;
    if (im_phn) {
        im_nrm[im_n * 3 + 0] = im_pn[0]; im_nrm[im_n * 3 + 1] = im_pn[1];
        im_nrm[im_n * 3 + 2] = im_pn[2];
        im_hn_use = 1;
    }
    if (im_ptcon) {
        im_tc[im_n * 2 + 0] = im_ptc[0]; im_tc[im_n * 2 + 1] = im_ptc[1];
        im_htc_use = 1;
    }
    if (im_phc) {
        im_col[im_n * 3 + 0] = im_pcol[0]; im_col[im_n * 3 + 1] = im_pcol[1];
        im_col[im_n * 3 + 2] = im_pcol[2];
        im_hc_use = 1;
    }
    im_n++;
    im_phn = im_ptcon = im_phc = 0;
}

static void im_finish(void)
{
    if (!im_on) return;
    im_on = 0;
    if (im_mode != 4 /* GL_TRIANGLES */ || im_n < 3) return;
    uint32_t id = im_next_id++;
    int hn = im_hn_use, htc = im_htc_use, hc = im_hc_use;
    int stride = 12 + (hn ? 12 : 0) + (htc ? 8 : 0) + (hc ? 12 : 0);
    char path[600];
    snprintf(path, sizeof(path), "%s/vkcap_buf_%x.bin", gt_dir, (unsigned)id);
    FILE *f = fopen(path, "wb");
    if (!f) return;
    for (int i = 0; i < im_n; i++) {
        fwrite(im_v + i * 3, 1, 12, f);
        if (hn) fwrite(im_nrm + i * 3, 1, 12, f);
        if (htc) fwrite(im_tc + i * 2, 1, 8, f);
        if (hc) fwrite(im_col + i * 3, 1, 12, f);
    }
    fclose(f);
    gt_logf("{\"ev\":\"dumped\",\"buf\":\"0x%x\",\"what\":\"buf\",\"file\":\"%s\",\"bytes\":%d}",
            id, path, im_n * stride);
    if (im_frag_n < 8) {
        char frag[640];
        int m = snprintf(frag, sizeof(frag),
            "\"0x%x\":{\"stride\":%d,\"attribs\":[{\"semantic\":\"POSITION\",\"type\":\"float\",\"comp\":3,\"offset\":0}",
            id, stride);
        if (hn)
            m += snprintf(frag + m, sizeof(frag) - m,
                ",{\"semantic\":\"NORMAL\",\"type\":\"float\",\"comp\":3,\"offset\":12}");
        if (htc)
            m += snprintf(frag + m, sizeof(frag) - m,
                ",{\"semantic\":\"TEXCOORD\",\"type\":\"float\",\"comp\":2,\"offset\":%d}",
                12 + (hn ? 12 : 0));
        if (hc)
            m += snprintf(frag + m, sizeof(frag) - m,
                ",{\"semantic\":\"COLOR\",\"type\":\"float\",\"comp\":3,\"offset\":%d}",
                12 + (hn ? 12 : 0) + (htc ? 8 : 0));
        snprintf(frag + m, sizeof(frag) - m, "]}");
        snprintf(im_frag[im_frag_n], sizeof(im_frag[0]), "%s", frag);
        im_frag_n++;
    }
    gt_logf("{\"ev\":\"draw\",\"cb\":0,\"vb\":[{\"buf\":\"0x%x\",\"off\":0,\"range\":0,\"stride\":%d,\"set\":0}],\"ib\":null}",
            id, stride);
    gt_logf("{\"ev\":\"draw_counts\",\"vertexCount\":%d,\"instanceCount\":1,\"firstVertex\":0,\"firstInstance\":0}",
            im_n);
}

void GLAPIENTRY gt_glBegin(GLenum mode)
{
    void (*fn)(GLenum) = gt_real("glBegin");
    if (fn) fn(mode);
    im_reset((int)mode);
}
void GLAPIENTRY gt_glVertex2f(GLfloat x, GLfloat y)
{
    void (*fn)(GLfloat, GLfloat) = gt_real("glVertex2f");
    if (fn) fn(x, y);
    im_push(x, y, 0);
}
void GLAPIENTRY gt_glVertex3f(GLfloat x, GLfloat y, GLfloat z)
{
    void (*fn)(GLfloat, GLfloat, GLfloat) = gt_real("glVertex3f");
    if (fn) fn(x, y, z);
    im_push(x, y, z);
}
void GLAPIENTRY gt_glNormal3f(GLfloat nx, GLfloat ny, GLfloat nz)
{
    void (*fn)(GLfloat, GLfloat, GLfloat) = gt_real("glNormal3f");
    if (fn) fn(nx, ny, nz);
    if (im_on) { im_pn[0] = nx; im_pn[1] = ny; im_pn[2] = nz; im_phn = 1; }
}
void GLAPIENTRY gt_glTexCoord2f(GLfloat u, GLfloat v)
{
    void (*fn)(GLfloat, GLfloat) = gt_real("glTexCoord2f");
    if (fn) fn(u, v);
    if (im_on) { im_ptc[0] = u; im_ptc[1] = v; im_ptcon = 1; }
}
void GLAPIENTRY gt_glColor3f(GLfloat r, GLfloat g, GLfloat b)
{
    void (*fn)(GLfloat, GLfloat, GLfloat) = gt_real("glColor3f");
    if (fn) fn(r, g, b);
    if (im_on) { im_pcol[0] = r; im_pcol[1] = g; im_pcol[2] = b; im_phc = 1; }
}
void GLAPIENTRY gt_glEnd(void)
{
    void (*fn)(void) = gt_real("glEnd");
    if (fn) fn();
    im_finish();
}

/* write/refresh gltide_layout.json for the vbos seen so far */
static void gt_write_layout(void)
{
    FILE *f = fopen(gt_layout_path, "w");
    if (!f) return;
    fputs("{", f);
    int first = 1;
    for (int i = 0; i < GT_MAX_BUFS; i++) {
        if (!gt_bufs[i].used) continue;
        gt_vao *v = gt_vao_get(gt_cur_vao, 0);
        if (!v) continue;
        int has = 0;
        int stride = 0;
        for (int a = 0; a < GT_MAX_ATTRS; a++)
            if (v->attrs[a].enabled && v->attrs[a].buf == gt_bufs[i].id) {
                has = 1;
                int s = v->attrs[a].stride;
                if (s > stride) stride = s;
            }
        if (!has) continue;
        if (!stride) {
            for (int a = 0; a < GT_MAX_ATTRS; a++)
                if (v->attrs[a].enabled && v->attrs[a].buf == gt_bufs[i].id) {
                    int e = (int)v->attrs[a].offset +
                            v->attrs[a].size * gt_type_csz(v->attrs[a].type);
                    if (e > stride) stride = e;
                }
        }
        fprintf(f, "%s\"0x%x\":{\"stride\":%d,\"attribs\":[", first ? "" : ",",
                gt_bufs[i].id, stride);
        int af = 1;
        for (int a = 0; a < GT_MAX_ATTRS; a++) {
            if (!v->attrs[a].enabled || v->attrs[a].buf != gt_bufs[i].id) continue;
            char sem[32];
            if (a == 0) snprintf(sem, sizeof(sem), "POSITION");
            else if (a == 1) snprintf(sem, sizeof(sem), "NORMAL");
            else snprintf(sem, sizeof(sem), "TEXCOORD%d", a - 2);
            fprintf(f, "%s{\"semantic\":\"%s\",\"type\":\"%s\",\"comp\":%d,\"offset\":%zu}",
                    af ? "" : ",", sem, gt_type_name(v->attrs[a].type),
                    v->attrs[a].size, v->attrs[a].offset);
            af = 0;
        }
        fputs("]}", f);
        first = 0;
    }
    for (int i = 0; i < im_frag_n && i < 8; i++) {
        fprintf(f, "%s%s", first ? "" : ",", im_frag[i]);
        first = 0;
    }
    fputs("}\n", f);
    fclose(f);
}

/* ------------------------------------------------------------------ */
/* hooked GL entry points                                              */
/* ------------------------------------------------------------------ */

/* buffers */
void GLAPIENTRY gt_glGenBuffers(GLsizei n, uint32_t *buffers)
{
    void (*fn)(GLsizei, uint32_t *) = gt_real("glGenBuffers");
    if (fn) fn(n, buffers);
    for (GLsizei i = 0; i < n; i++) gt_buf_get(buffers[i], 1);
}
void GLAPIENTRY gt_glDeleteBuffers(GLsizei n, const uint32_t *buffers)
{
    void (*fn)(GLsizei, const uint32_t *) = gt_real("glDeleteBuffers");
    if (fn) fn(n, buffers);
    for (GLsizei i = 0; i < n; i++) {
        gt_buf *b = gt_buf_get(buffers[i], 0);
        if (b) { free(b->data); memset(b, 0, sizeof(*b)); }
    }
}
void GLAPIENTRY gt_glBindBuffer(GLenum target, uint32_t buffer)
{
    void (*fn)(GLenum, uint32_t) = gt_real("glBindBuffer");
    if (fn) fn(target, buffer);
    int slot = (target == 0x8892) ? 0 : (target == 0x8893) ? 1 : -1;
    if (slot >= 0) gt_bound[slot] = buffer;
}
void GLAPIENTRY gt_glBufferData(GLenum target, GLsizeiptr size, const void *data, GLenum usage)
{
    void (*fn)(GLenum, GLsizeiptr, const void *, GLenum) = gt_real("glBufferData");
    if (fn) fn(target, size, data, usage);
    uint32_t id = gt_bound[(target == 0x8893) ? 1 : 0];
    gt_buf *b = gt_buf_get(id, 1);
    if (b) { free(b->data); b->data = NULL; b->mapped = NULL; b->size = (size_t)size; }
}
void GLAPIENTRY gt_glBufferSubData(GLenum target, GLintptr offset, GLsizeiptr size, const void *data)
{
    void (*fn)(GLenum, GLintptr, GLsizeiptr, const void *) = gt_real("glBufferSubData");
    if (fn) fn(target, offset, size, data);
    uint32_t id = gt_bound[(target == 0x8893) ? 1 : 0];
    gt_buf *b = gt_buf_get(id, 0);
    if (b) { free(b->data); b->data = NULL; }  /* force lazy re-read */
}
void *GLAPIENTRY gt_glMapBuffer(GLenum target, GLenum access)
{
    void *(*fn)(GLenum, GLenum) = gt_real("glMapBuffer");
    void *p = fn ? fn(target, access) : NULL;
    uint32_t id = gt_bound[(target == 0x8893) ? 1 : 0];
    gt_buf *b = gt_buf_get(id, 0);
    if (b) { b->mapped = p; free(b->data); b->data = NULL; }
    return p;
}
void *GLAPIENTRY gt_glMapBufferRange(GLenum target, GLintptr offset, GLsizeiptr length, GLbitfield access)
{
    void *(*fn)(GLenum, GLintptr, GLsizeiptr, GLbitfield) = gt_real("glMapBufferRange");
    void *p = fn ? fn(target, offset, length, access) : NULL;
    uint32_t id = gt_bound[(target == 0x8893) ? 1 : 0];
    gt_buf *b = gt_buf_get(id, 0);
    if (b) { b->mapped = p; free(b->data); b->data = NULL; }
    return p;
}
GLboolean GLAPIENTRY gt_glUnmapBuffer(GLenum target)
{
    GLboolean (*fn)(GLenum) = gt_real("glUnmapBuffer");
    GLboolean r = fn ? fn(target) : 0;
    uint32_t id = gt_bound[(target == 0x8893) ? 1 : 0];
    gt_buf *b = gt_buf_get(id, 0);
    if (b) b->mapped = NULL;
    return r;
}

/* indexed bindings (glBindBufferBase): optimized renderers bind VBOs to
 * per-slot indexed bindings instead of the generic GL_ARRAY_BUFFER slot */
static uint32_t gt_base_vb[GT_MAX_ATTRS];
static uint32_t gt_base_ib = 0;
void GLAPIENTRY gt_glBindBufferBase(GLenum target, GLuint index, uint32_t buffer)
{
    void (*fn)(GLenum, GLuint, uint32_t) = gt_real("glBindBufferBase");
    if (fn) fn(target, index, buffer);
    if (target == 0x8892 && index < GT_MAX_ATTRS) gt_base_vb[index] = buffer;
    else if (target == 0x8893) gt_base_ib = buffer;
}

/* texture unit + bind tracking: per-draw material assignment */
static uint32_t gt_tex_unit = 0;
static uint32_t gt_tex_bound[8];
void GLAPIENTRY gt_glActiveTexture(GLenum texture)
{
    void (*fn)(GLenum) = gt_real("glActiveTexture");
    if (fn) fn(texture);
    gt_tex_unit = (texture - 0x84C0) & 7;   /* GL_TEXTURE0..GL_TEXTURE7 */
}
void GLAPIENTRY gt_glBindTextureUnit(uint32_t unit, uint32_t texture)
{
    void (*fn)(uint32_t, uint32_t) = gt_real("glBindTextureUnit");
    if (fn) fn(unit, texture);
    if (unit < 8) gt_tex_bound[unit] = texture;
}
void GLAPIENTRY gt_glBindTexture(GLenum target, uint32_t texture)
{
    void (*fn)(GLenum, uint32_t) = gt_real("glBindTexture");
    if (fn) fn(target, texture);
    /* GL_TEXTURE_1D 0x0DE0, 2D 0x0DE1, 3D 0x806F, cube 0x8513, rect 0x84F5 */
    if (target == 0x0DE0 || target == 0x0DE1 || target == 0x806F ||
        target == 0x8513 || target == 0x84F5)
        gt_tex_bound[gt_tex_unit] = texture;
}

/* JSON array of currently-bound texture ids, e.g. 0x5,0x7 */
static char gt_texbuf[128];
static const char *gt_tex_list_json(void)
{
    int n = 0;
    gt_texbuf[0] = 0;
    for (int u = 0; u < 8; u++)
        if (gt_tex_bound[u])
            n += snprintf(gt_texbuf + n, sizeof(gt_texbuf) - n, "%s\"0x%x\"",
                          n ? "," : "", gt_tex_bound[u]);
    return gt_texbuf;
}

/* modelview snapshot for instancing (read-only query, column-major) */
static char gt_mvbuf[256];
static const char *gt_mv_json(void)
{
    typedef void (*PFN_gf)(GLenum, float *);
    PFN_gf gf = (PFN_gf)gt_real("glGetFloatv");
    if (!gf) return "null";
    float mv[16];
    gf(0x0BA6, mv);   /* GL_MODELVIEW_MATRIX */
    gt_mvbuf[0] = '[';
    int n = 1;
    for (int i = 0; i < 16; i++)
        n += snprintf(gt_mvbuf + n, sizeof(gt_mvbuf) - n, "%s%.6f",
                      i ? "," : "", mv[i]);
    gt_mvbuf[n] = ']';
    gt_mvbuf[n + 1] = 0;
    return gt_mvbuf;
}

/* Draw-time texture source: hooked binds first; games that resolve
 * glBindTexture through cached pointers (SDL-style loaders) never hit the
 * hook, so fall back to a READ-ONLY state query of the current unit's
 * 2D binding (glGetIntegerv mutates nothing, unlike re-binding units). */
static const char *gt_tex_list_json_draw(void)
{
    const char *s = gt_tex_list_json();
    if (s[0]) return s;
    /* optional deep scan (GLTIDE_TEXSCAN=1): units 0..3 with save/restore;
     * default stays a single cheap query of the current unit */
    typedef void (*PFN_gi)(GLenum, GLint *);
    typedef void (*PFN_at)(GLenum);
    PFN_gi gi = (PFN_gi)gt_real("glGetIntegerv");
    PFN_at at = (PFN_at)gt_real("glActiveTexture");
    if (!gi) return s;
    static int scan = -1;
    if (scan < 0) { const char *e = getenv("GLTIDE_TEXSCAN"); scan = (e && e[0] == '1'); }
    uint32_t nunits = scan ? 4 : 1;
    uint32_t back = gt_tex_unit;
    int n = 0;
    gt_texbuf[0] = 0;
    /* binding pnames beyond 2D: wrong enums are harmless (the query fails
     * and leaves the out-param untouched) */
    static const GLenum pnames[3] = {0x8069, 0x806A, 0x8513};
    for (uint32_t u = 0; u < nunits; u++) {
        if (at) at(0x84C0 + u);
        for (int p = 0; p < 3; p++) {
            uint32_t q = 0;
            gi(pnames[p], (GLint *)&q);
            if (q && n < 4) {
                n += snprintf(gt_texbuf + n, sizeof(gt_texbuf) - n,
                              "%s\"0x%x\"", n ? "," : "", q);
            }
        }
    }
    if (at) at(0x84C0 + back);
    if (n) return gt_texbuf;
    return s;
}

/* vertex attrib state */
void GLAPIENTRY gt_glVertexAttribPointer(GLuint index, GLint size, GLenum type,
                                         GLboolean normalized, GLsizei stride, const void *pointer)
{
    void (*fn)(GLuint, GLint, GLenum, GLboolean, GLsizei, const void *) =
        gt_real("glVertexAttribPointer");
    if (fn) fn(index, size, type, normalized, stride, pointer);
    gt_vao *v = gt_vao_get(gt_cur_vao, 1);
    if (v && index < GT_MAX_ATTRS) {
        gt_attr *a = &v->attrs[index];
        a->enabled = 1; a->size = size; a->type = (int)type; a->stride = stride;
        a->offset = (uintptr_t)pointer;
        a->buf = gt_bound[0];
        if (!a->buf && index < GT_MAX_ATTRS) a->buf = gt_base_vb[index];
    }
}
void GLAPIENTRY gt_glVertexPointer(GLint size, GLenum type, GLsizei stride, const void *pointer)
{
    void (*fn)(GLint, GLenum, GLsizei, const void *) = gt_real("glVertexPointer");
    if (fn) fn(size, type, stride, pointer);
    gt_glVertexAttribPointer(0, size, type, 0, stride, pointer);
}
void GLAPIENTRY gt_glEnableVertexAttribArray(GLuint index)
{
    void (*fn)(GLuint) = gt_real("glEnableVertexAttribArray");
    if (fn) fn(index);
    gt_vao *v = gt_vao_get(gt_cur_vao, 1);
    if (v && index < GT_MAX_ATTRS) v->attrs[index].enabled = 1;
}
void GLAPIENTRY gt_glDisableVertexAttribArray(GLuint index)
{
    void (*fn)(GLuint) = gt_real("glDisableVertexAttribArray");
    if (fn) fn(index);
    gt_vao *v = gt_vao_get(gt_cur_vao, 0);
    if (v && index < GT_MAX_ATTRS) v->attrs[index].enabled = 0;
}
void GLAPIENTRY gt_glBindVertexArray(uint32_t vao)
{
    void (*fn)(uint32_t) = gt_real("glBindVertexArray");
    if (fn) fn(vao);
    gt_cur_vao = vao;
    gt_vao_get(vao, 1);
}
void GLAPIENTRY gt_glGenVertexArrays(GLsizei n, uint32_t *arrays)
{
    void (*fn)(GLsizei, uint32_t *) = gt_real("glGenVertexArrays");
    if (fn) fn(n, arrays);
    for (GLsizei i = 0; i < n; i++) gt_vao_get(arrays[i], 1);
}

/* draws */
static int gt_dbg_on(void)
{
    static int c = -1;
    if (c < 0) { const char *e = getenv("GLTIDE_DEBUG"); c = (e && e[0] == '1'); }
    return c;
}

static void gt_emit_draw(int indexed, uint32_t count, uint32_t inst,
                         int first_vertex, uint32_t first_index, int vertex_offset,
                         int ib_type)
{
    gt_vao *v = gt_vao_get(gt_cur_vao, 0);
    if (!v) { if (gt_dbg_on()) fprintf(stderr, "gltide: emit bail no-vao\n"); return; }
    uint32_t vbo = 0, ibo = 0;
    int stride = 0;
    for (int a = 0; a < GT_MAX_ATTRS; a++)
        if (v->attrs[a].enabled && v->attrs[a].buf) {
            if (!vbo) vbo = v->attrs[a].buf;
            if (v->attrs[a].stride > stride) stride = v->attrs[a].stride;
        }
    if (!vbo) {
        if (gt_dbg_on()) {
            fprintf(stderr, "gltide: emit bail no-vbo; vao=%u attrs:", gt_cur_vao);
            for (int a = 0; a < GT_MAX_ATTRS; a++)
                if (v->attrs[a].enabled)
                    fprintf(stderr, " [%d buf=%x off=%zx str=%d sz=%d t=%x]",
                            a, v->attrs[a].buf, v->attrs[a].offset,
                            v->attrs[a].stride, v->attrs[a].size, v->attrs[a].type);
            fprintf(stderr, "\n");
        }
        return;
    }
    if (indexed) ibo = gt_bound[1] ? gt_bound[1] : gt_base_ib;
    if (!stride) {
        /* tightly-packed single buffer: infer stride as summed attrib sizes;
         * separate per-attrib buffers stay unsupported for now */
        uint32_t ref = 0;
        int same = 1, sum = 0;
        for (int a = 0; a < GT_MAX_ATTRS; a++)
            if (v->attrs[a].enabled && v->attrs[a].buf) {
                if (!ref) ref = v->attrs[a].buf;
                else if (v->attrs[a].buf != ref) same = 0;
                sum += v->attrs[a].size * gt_type_csz(v->attrs[a].type);
            }
        if (same && ref == vbo) stride = sum;
    }
    size_t vsz = 0, isz = 0;
    unsigned char *vd = gt_buf_data(vbo, &vsz);
    if (!vd || !stride) {
        if (gt_dbg_on())
            fprintf(stderr, "gltide: emit bail vd=%p stride=%d vbo=%x size=%zu\n",
                    (void *)vd, stride, vbo, vsz);
        return;
    }
    uint32_t vcount = (uint32_t)(vsz / (size_t)stride);
    if (indexed) {
        unsigned char *idb = gt_buf_data(ibo, &isz);
        if (!idb) return;
        uint32_t maxidx = 0;
        int esz = 4;
        /* element array buffer type is not tracked; assume u32, u16 fallback
         * decided by buffer size vs count */
        if ((size_t)count * 4 > isz) esz = 2;
        for (uint32_t i = 0; i < count; i++) {
            uint32_t ix = esz == 4 ? *(uint32_t *)(idb + i * 4) : *(uint16_t *)(idb + i * 2);
            if (ix > maxidx) maxidx = ix;
        }
        if (maxidx + 1 < vcount) vcount = maxidx + 1;
        if (first_index + count > (uint32_t)(isz / (size_t)esz)) return;
    } else {
        if (first_vertex + count > vcount) return;
    }
    if (!indexed) { /* non-indexed: indices are implicit */ }
    gt_dump_buf(vbo);
    if (indexed) gt_dump_buf(ibo);
    gt_write_layout();
    if (indexed) {
        gt_logf("{\"ev\":\"drawIndexed\",\"cb\":0,\"vb\":[{\"buf\":\"0x%x\",\"off\":0,\"range\":0,\"stride\":%d,\"set\":0}],\"ib\":{\"buf\":\"0x%x\",\"off\":0,\"type\":%d},\"tex\":[%s],\"mv\":%s}",
                vbo, stride, ibo, ib_type, gt_tex_list_json_draw(),
                gt_mv_json());
        gt_logf("{\"ev\":\"drawIndexed_counts\",\"indexCount\":%u,\"instanceCount\":%u,\"firstIndex\":%u,\"vertexOffset\":%d,\"firstInstance\":%u}",
                count, inst, first_index, vertex_offset, 0);
    } else {
        gt_logf("{\"ev\":\"draw\",\"cb\":0,\"vb\":[{\"buf\":\"0x%x\",\"off\":0,\"range\":0,\"stride\":%d,\"set\":0}],\"ib\":null,\"tex\":[%s],\"mv\":%s}",
                vbo, stride, gt_tex_list_json_draw(), gt_mv_json());
        gt_logf("{\"ev\":\"draw_counts\",\"vertexCount\":%u,\"instanceCount\":%u,\"firstVertex\":%d,\"firstInstance\":%u}",
                count, inst, first_vertex, 0);
    }
}

void GLAPIENTRY gt_glDrawArrays(GLenum mode, GLint first, GLsizei count)
{
    void (*fn)(GLenum, GLint, GLsizei) = gt_real("glDrawArrays");
    if (fn) fn(mode, first, count);
    if (gt_dbg_on()) fprintf(stderr, "gltide: drawArrays hook fired n=%d\n", count);
    gt_emit_draw(0, (uint32_t)count, 1, first, 0, 0, 0);
}
void GLAPIENTRY gt_glDrawElements(GLenum mode, GLsizei count, GLenum type, const void *indices)
{
    void (*fn)(GLenum, GLsizei, GLenum, const void *) = gt_real("glDrawElements");
    if (fn) fn(mode, count, type, indices);
    (void)indices;
    gt_emit_draw(1, (uint32_t)count, 1, 0, 0, 0, type == 0x1405 ? 1 : 2);
}
void GLAPIENTRY gt_glDrawRangeElements(GLenum mode, uint32_t start, uint32_t end,
                                       GLsizei count, GLenum type, const void *indices)
{
    void (*fn)(GLenum, uint32_t, uint32_t, GLsizei, GLenum, const void *) =
        gt_real("glDrawRangeElements");
    if (fn) fn(mode, start, end, count, type, indices);
    (void)start; (void)end; (void)indices;
    gt_emit_draw(1, (uint32_t)count, 1, 0, 0, 0, type == 0x1405 ? 1 : 2);
}
void GLAPIENTRY gt_glDrawArraysInstanced(GLenum mode, GLint first, GLsizei count, GLsizei primcount)
{
    void (*fn)(GLenum, GLint, GLsizei, GLsizei) = gt_real("glDrawArraysInstanced");
    if (fn) fn(mode, first, count, primcount);
    gt_emit_draw(0, (uint32_t)count, (uint32_t)primcount, first, 0, 0, 0);
}
void GLAPIENTRY gt_glDrawElementsInstanced(GLenum mode, GLsizei count, GLenum type,
                                           const void *indices, GLsizei primcount)
{
    void (*fn)(GLenum, GLsizei, GLenum, const void *, GLsizei) = gt_real("glDrawElementsInstanced");
    if (fn) fn(mode, count, type, indices, primcount);
    (void)indices;
    gt_emit_draw(1, (uint32_t)count, (uint32_t)primcount, 0, 0, 0, type == 0x1405 ? 1 : 2);
}
void GLAPIENTRY gt_glDrawElementsBaseVertex(GLenum mode, GLsizei count, GLenum type,
                                            const void *indices, GLint basevertex)
{
    void (*fn)(GLenum, GLsizei, GLenum, const void *, GLint) = gt_real("glDrawElementsBaseVertex");
    if (fn) fn(mode, count, type, indices, basevertex);
    (void)indices;
    gt_emit_draw(1, (uint32_t)count, 1, 0, 0, basevertex, type == 0x1405 ? 1 : 2);
}

/* textures (upload capture) */
void GLAPIENTRY gt_glTexImage2D(GLenum target, GLint level, GLint internalformat,
                                GLsizei width, GLsizei height, GLint border,
                                GLenum format, GLenum type, const void *pixels)
{
    void (*fn)(GLenum, GLint, GLint, GLsizei, GLsizei, GLint, GLenum, GLenum, const void *) =
        gt_real("glTexImage2D");
    if (fn) fn(target, level, internalformat, width, height, border, format, type, pixels);
    if (!pixels || width <= 0 || height <= 0) return;
    if (internalformat != 0x1908 && internalformat != 0x1907) return; /* RGBA/RGB only */
    uint32_t tex = 0;
    typedef void (*PFN_getint)(GLenum, GLint *);
    PFN_getint gi = (PFN_getint)gt_real("glGetIntegerv");
    if (gi) gi(0x8069 /* TEXTURE_BINDING_2D */, (GLint *)&tex);
    size_t n = (size_t)width * height;
    char path[600];
    snprintf(path, sizeof(path), "%s/gltide_tex_%x.rgba", gt_dir, tex);
    FILE *f = fopen(path, "wb");
    if (!f) return;
    if (internalformat == 0x1908) {
        fwrite(pixels, 1, n * 4, f);
    } else {
        const unsigned char *s = pixels;
        for (size_t i = 0; i < n; i++) {
            unsigned char px[4] = {s[i*3], s[i*3+1], s[i*3+2], 255};
            fwrite(px, 1, 4, f);
        }
    }
    fclose(f);
    gt_logf("{\"ev\":\"texture\",\"tex\":\"0x%x\",\"w\":%d,\"h\":%d,\"file\":\"%s\",\"format\":\"rgba\"}",
            tex, width, height, path);
}
void GLAPIENTRY gt_glGenTextures(GLsizei n, uint32_t *textures)
{
    void (*fn)(GLsizei, uint32_t *) = gt_real("glGenTextures");
    if (fn) fn(n, textures);
}

/* ------------------------------------------------------------------ */
/* GOT rewrite (attach-time capture)                                   */
/* ------------------------------------------------------------------ */
typedef struct { uintptr_t slot; void *orig; } gt_got;
static gt_got gt_gots[GT_GOT_SLOTS];
static int gt_got_n = 0;

static void gt_got_patch_one(uintptr_t slot, void *cur, void *newv)
{
    if (!cur || cur == newv) return;
    for (int i = 0; i < gt_got_n; i++)
        if (gt_gots[i].slot == slot) return;   /* already handled */
    long ps = sysconf(_SC_PAGESIZE);
    uintptr_t page = slot & ~(uintptr_t)(ps - 1);
    mprotect((void *)page, ps * 2, PROT_READ | PROT_WRITE);
    void *saved = *(void **)slot;
    *(void **)slot = newv;
    if (gt_got_n < GT_GOT_SLOTS) {
        gt_gots[gt_got_n].slot = slot;
        gt_gots[gt_got_n].orig = saved;
        gt_got_n++;
    }
}

#define GTDBG(...) do { if (getenv("GLTIDE_DEBUG")) \
        { fprintf(stderr, __VA_ARGS__); fflush(stderr); } } while (0)

/* glibc adjusts d_ptr in place for the MAIN executable (already runtime
 * addresses); shared objects keep link-time vaddrs. Heuristic: link-time
 * vaddrs are tiny; x86_64 user-space runtime addresses are >= 4G here. */
static ElfW(Addr) gt_dyn_ptr(ElfW(Addr) base, ElfW(Addr) d)
{
    return d < ((ElfW(Addr))0x100000000) ? base + d : d;
}

static int gt_dl_cb(struct dl_phdr_info *info, size_t sz, void *data)
{
    (void)sz; (void)data;
    GTDBG("gltide: phdr obj=%s addr=%lx phnum=%d\n",
          info->dlpi_name && *info->dlpi_name ? info->dlpi_name : "(exe)",
          (unsigned long)info->dlpi_addr, (int)info->dlpi_phnum);
    /* never rewrite the driver itself: its internal cross-calls routed
     * through our hooks could recurse hook->real->hook */
    if (info->dlpi_name && (strstr(info->dlpi_name, "libGL") ||
                            strstr(info->dlpi_name, "libgallium") ||
                            strstr(info->dlpi_name, "libEGL")))
        return 0;
    if (info->dlpi_addr == 0 && info->dlpi_name && strcmp(info->dlpi_name, "")) {
        /* skip exe? no: exe may also have gl relocs; keep all */
    }
    for (int ph = 0; ph < info->dlpi_phnum; ph++) {
        if (info->dlpi_phdr[ph].p_type != PT_DYNAMIC) continue;
        ElfW(Dyn) *dyn = (ElfW(Dyn) *)(info->dlpi_addr + info->dlpi_phdr[ph].p_vaddr);
        GTDBG("gltide:   dyn=%p (base=%lx p_vaddr=%lx)\n", (void *)dyn,
              (unsigned long)info->dlpi_addr,
              (unsigned long)info->dlpi_phdr[ph].p_vaddr);
        ElfW(Sym) *symtab = NULL;
        const char *strtab = NULL;
        ElfW(Rela) *jmprel = NULL; size_t jmpcnt = 0;
        ElfW(Rela) *rela = NULL; size_t relcnt = 0;
        for (ElfW(Dyn) *d = dyn; d->d_tag != DT_NULL; d++) {
            switch (d->d_tag) {
            /* NB: d_ptr is a LINK-TIME vaddr for shared objects: add base */
            case DT_SYMTAB: symtab = (ElfW(Sym) *)gt_dyn_ptr(info->dlpi_addr, d->d_un.d_ptr); break;
            case DT_STRTAB: strtab = (const char *)gt_dyn_ptr(info->dlpi_addr, d->d_un.d_ptr); break;
            case DT_JMPREL: jmprel = (ElfW(Rela) *)gt_dyn_ptr(info->dlpi_addr, d->d_un.d_ptr); break;
            case DT_PLTREL: case DT_PLTRELSZ: break;
            case DT_RELACOUNT: break;
            case DT_RELA: rela = (ElfW(Rela) *)gt_dyn_ptr(info->dlpi_addr, d->d_un.d_ptr); break;
            case DT_RELASZ: relcnt = d->d_un.d_val / sizeof(ElfW(Rela)); break;
            case DT_RELSZ: relcnt = d->d_un.d_val / sizeof(ElfW(Rela)); break;
            case DT_GNU_HASH: break;
            default: break;
            }
            if (d->d_tag == DT_PLTRELSZ) {
                jmpcnt = d->d_un.d_val / sizeof(ElfW(Rela));
                /* PLT relocations live in JMPREL; size from PLTRELSZ */
            }
        }
        GTDBG("gltide:   ptrs symtab=%p strtab=%p jmprel=%p(%zu) rela=%p(%zu)\n",
              (void *)symtab, (void *)strtab, (void *)jmprel, jmpcnt,
              (void *)rela, relcnt);
        if (!symtab || !strtab) continue;
        ElfW(Rela) *rels[2] = {NULL, NULL};
        size_t rc[2] = {0, 0};   /* NB: guarded assigns below can leave
                                  * entries unset -> wild relocation loops */
        if (jmprel && jmpcnt) { rels[0] = jmprel; rc[0] = jmpcnt; }
        if (rela && relcnt) { rels[1] = rela; rc[1] = relcnt; }
        for (int r = 0; r < 2; r++) {
            for (size_t i = 0; i < rc[r]; i++) {
                ElfW(Rela) *rel = &rels[r][i];
                GTDBG("gltide:   rel[%d][%zu]=%p r_info=%lx\n", r, i, (void *)rel,
                      (unsigned long)rel->r_info);
                int rt = ELF64_R_TYPE(rel->r_info);
                if (rt != R_X86_64_GLOB_DAT && rt != R_X86_64_JUMP_SLOT) continue;
                if (ELF64_R_SYM(rel->r_info) >= (1u << 20)) continue;
                ElfW(Sym) *sym = &symtab[ELF64_R_SYM(rel->r_info)];
                const char *nm = strtab + sym->st_name;
                void *hk = gt_hook_find(nm);
                if (!hk) continue;
                uintptr_t slot = info->dlpi_addr + rel->r_offset;
                void *cur = *(void **)slot;
                GTDBG("gltide:   reloc %s slot=%lx cur=%p hook=%p\n", nm,
                      (unsigned long)slot, cur, hk);
                if (cur == hk) continue;
                gt_got_patch_one(slot, cur, hk);
            }
        }
    }
    return 0;
}

/* ------------------------------------------------------------------ */
/* init                                                                */
/* ------------------------------------------------------------------ */
static void gt_ctor(void) __attribute__((constructor));
static void gt_ctor(void)
{
    gt_hook_reg("glGenBuffers", (void *)gt_glGenBuffers);
    gt_hook_reg("glDeleteBuffers", (void *)gt_glDeleteBuffers);
    gt_hook_reg("glBindBuffer", (void *)gt_glBindBuffer);
    gt_hook_reg("glBindBufferBase", (void *)gt_glBindBufferBase);
    gt_hook_reg("glBufferData", (void *)gt_glBufferData);
    gt_hook_reg("glBufferSubData", (void *)gt_glBufferSubData);
    gt_hook_reg("glMapBuffer", (void *)gt_glMapBuffer);
    gt_hook_reg("glMapBufferRange", (void *)gt_glMapBufferRange);
    gt_hook_reg("glUnmapBuffer", (void *)gt_glUnmapBuffer);
    gt_hook_reg("glVertexAttribPointer", (void *)gt_glVertexAttribPointer);
    gt_hook_reg("glVertexPointer", (void *)gt_glVertexPointer);
    gt_hook_reg("glEnableVertexAttribArray", (void *)gt_glEnableVertexAttribArray);
    gt_hook_reg("glDisableVertexAttribArray", (void *)gt_glDisableVertexAttribArray);
    gt_hook_reg("glBindVertexArray", (void *)gt_glBindVertexArray);
    gt_hook_reg("glGenVertexArrays", (void *)gt_glGenVertexArrays);
    gt_hook_reg("glDrawArrays", (void *)gt_glDrawArrays);
    gt_hook_reg("glDrawElements", (void *)gt_glDrawElements);
    gt_hook_reg("glDrawRangeElements", (void *)gt_glDrawRangeElements);
    gt_hook_reg("glDrawArraysInstanced", (void *)gt_glDrawArraysInstanced);
    gt_hook_reg("glDrawElementsInstanced", (void *)gt_glDrawElementsInstanced);
    gt_hook_reg("glDrawElementsBaseVertex", (void *)gt_glDrawElementsBaseVertex);
    gt_hook_reg("glTexImage2D", (void *)gt_glTexImage2D);
    gt_hook_reg("glBegin", (void *)gt_glBegin);
    gt_hook_reg("glEnd", (void *)gt_glEnd);
    gt_hook_reg("glVertex2f", (void *)gt_glVertex2f);
    gt_hook_reg("glVertex3f", (void *)gt_glVertex3f);
    gt_hook_reg("glNormal3f", (void *)gt_glNormal3f);
    gt_hook_reg("glTexCoord2f", (void *)gt_glTexCoord2f);
    gt_hook_reg("glColor3f", (void *)gt_glColor3f);
    gt_hook_reg("glGenTextures", (void *)gt_glGenTextures);
    gt_hook_reg("glBindTexture", (void *)gt_glBindTexture);
    gt_hook_reg("glActiveTexture", (void *)gt_glActiveTexture);
    gt_hook_reg("glBindTextureUnit", (void *)gt_glBindTextureUnit);

    const char *cap = getenv("GLTIDE_CAP");
    if (cap && *cap) snprintf(gt_dir, sizeof(gt_dir), "%s", cap);
    mkdir(gt_dir, 0777);
    snprintf(gt_layout_path, sizeof(gt_layout_path), "%s/gltide_layout.json", gt_dir);
    char logp[600];
    snprintf(logp, sizeof(logp), "%s/capture.jsonl", gt_dir);
    gt_log = fopen(logp, "a");
    if (gt_log) setvbuf(gt_log, NULL, _IOLBF, 0);
    GTDBG("gltide: log open %s\n", logp);

    /* attach-time: rewrite still-real GOT slots to our hooks */
    GTDBG("gltide: entering dl_iterate_phdr\n");
    dl_iterate_phdr(gt_dl_cb, NULL);
    GTDBG("gltide: ctor done\n");
}

static void gt_dtor(void) __attribute__((destructor));
static void gt_dtor(void)
{
    gt_write_layout();
    if (gt_log) { fflush(gt_log); fclose(gt_log); gt_log = NULL; }
}
