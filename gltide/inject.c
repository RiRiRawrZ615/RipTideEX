/*
 * inject.c - minimal ptrace dlopen injector for RipTideEX runtime attach.
 *
 * Attaches to a running same-user process (yama ptrace_scope 0), runs a
 * tiny shellcode stub in it that calls dlopen(libpath, RTLD_NOW), waits
 * until the library shows up in the target's maps, then restores the
 * original registers and detaches so the process resumes normally.
 *
 * usage: ./inject <pid> <libpath> [wait_seconds]
 *
 * POC caveats: freezes the target while the stub runs (ms), assumes the
 * tracee is not mid-syscall in a state that breaks reg-restore, and picks
 * scratch stack 32KB below the current rsp.
 */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ptrace.h>
#include <sys/user.h>
#include <sys/wait.h>
#include <unistd.h>

#define SCRATCH_OFF 0x40000   /* 256KB: dlopen+ctors recurse deep */
#define PATH_OFF 256

static long mem_write(int memfd, unsigned long addr, const void *buf, size_t len)
{
    ssize_t n = pwrite(memfd, buf, len, (off_t)addr);
    return n == (ssize_t)len ? 0 : -1;
}

/* find runtime base + path of the object whose maps line matches needle
 * and whose mapping offset is 0 */
static void read_maps_base(pid_t pid, const char *needle, unsigned long *base,
                           char *pathout, size_t pathlen)
{
    char cmd[256];
    snprintf(cmd, sizeof(cmd), "/proc/%d/maps", (int)pid);
    FILE *f = fopen(cmd, "r");
    if (!f) return;
    char line[1024];
    *base = 0;
    pathout[0] = 0;
    while (fgets(line, sizeof(line), f)) {
        if (!strstr(line, needle)) continue;
        /* fixed columns: addr perms offset dev inode path(rest) */
        char *a1 = strchr(line, ' '); if (!a1) continue;
        char *a2 = strchr(a1 + 1, ' '); if (!a2) continue;
        char *a3 = strchr(a2 + 1, ' '); if (!a3) continue;
        char *a4 = strchr(a3 + 1, ' '); if (!a4) continue;
        char *a5 = strchr(a4 + 1, ' '); if (!a5) continue;
        unsigned long start = strtoul(line, NULL, 16);
        char keep = *a3;
        *a3 = 0;
        unsigned long off = strtoul(a2 + 1, NULL, 16);
        *a3 = keep;
        char *path = a5 + 1;
        path[strcspn(path, "\n")] = 0;
        if (off == 0) {
            *base = start;
            snprintf(pathout, pathlen, "%s", path);
            break;
        }
    }
    fclose(f);
}

static unsigned long find_sym(pid_t pid, const char *sym)
{
    unsigned long base = 0;
    char path[512];
    read_maps_base(pid, "libc.so", &base, path, sizeof(path));
    if (!base || !*path)
        read_maps_base(pid, "libc-", &base, path, sizeof(path));
    if (!base || !*path) {
        fprintf(stderr, "inject: libc not found in target maps\n");
        return 0;
    }
    char cmd[700];
    /* versioned symbols print as dlopen@@GLIBC_x.y: match the prefix */
    snprintf(cmd, sizeof(cmd),
             "nm -D %s 2>/dev/null | awk '$3 ~ /^%s(@|$)/ {print $1; exit}'",
             path, sym);
    FILE *p = popen(cmd, "r");
    char offbuf[64] = {0};
    if (!p || !fgets(offbuf, sizeof(offbuf), p)) {
        if (p) pclose(p);
        fprintf(stderr, "inject: nm %s lookup failed on %s\n", sym, path);
        return 0;
    }
    pclose(p);
    unsigned long off = strtoul(offbuf, NULL, 16);
    fprintf(stderr, "inject: libc=%s base=%lx dlopen@+%lx\n", path, base, off);
    return base + off;
}

/* prefer a thread that reports user mode (the renderer) over the main
 * thread, which typically sits in a blocked wait whose state can poison
 * an in-process dlopen */
static pid_t pick_running_tid(pid_t pid)
{
    char dir[64];
    snprintf(dir, sizeof(dir), "/proc/%d/task", (int)pid);
    DIR *d = opendir(dir);
    if (!d) return pid;
    int best = pid, found = 0;
    struct dirent *e;
    while ((e = readdir(d))) {
        if (e->d_name[0] == '.') continue;
        char sp[96];
        snprintf(sp, sizeof(sp), "%s/%s/syscall", dir, e->d_name);
        FILE *f = fopen(sp, "r");
        if (!f) continue;
        int c = fgetc(f);
        fclose(f);
        if (c == 'r') { best = atoi(e->d_name); found = 1; break; }
    }
    closedir(d);
    return found ? best : pid;
}

int main(int argc, char **argv)
{
    if (argc < 3) {
        fprintf(stderr, "usage: %s <pid> <libpath> [wait_secs]\n", argv[0]);
        return 2;
    }
    pid_t pid = pick_running_tid((pid_t)atoi(argv[1]));
    fprintf(stderr, "inject: attaching to tid %d\n", (int)pid);
    const char *lib = argv[2];
    int waitsec = argc > 3 ? atoi(argv[3]) : 30;
    char found = 0;

    /* resolve everything we need BEFORE touching the target */
    unsigned long dlopen_addr = find_sym(pid, "dlopen");
    if (!dlopen_addr) return 1;
    unsigned long mprot = find_sym(pid, "mprotect");
    if (!mprot) { fprintf(stderr, "inject: no mprotect symbol\n"); return 1; }

    if (ptrace(PTRACE_ATTACH, pid, NULL, NULL) == -1) {
        perror("PTRACE_ATTACH");
        return 1;
    }
    int st = 0;
    waitpid(pid, &st, 0);

    /* If the tracee sits in a syscall-stop (blocked thread: epoll/futex),
     * PTRACE_CONT would resume the OLD syscall, not our regs. Nudge with
     * PTRACE_SYSCALL until /proc/pid/syscall reports user mode. */
    for (int i = 0; i < 8; i++) {
        char sp[64];
        snprintf(sp, sizeof(sp), "/proc/%d/syscall", (int)pid);
        FILE *sf = fopen(sp, "r");
        int running = 1;
        if (sf) {
            int c = fgetc(sf);
            running = (c == 'r');
            fclose(sf);
        }
        if (running) break;
        ptrace(PTRACE_SYSCALL, pid, NULL, NULL);
        /* bounded wait: blocking syscalls (nanosleep/epoll -1) never hit a
         * boundary on their own; escape with INTERRUPT after 200ms */
        int stopped = 0;
        for (int w = 0; w < 20 && !stopped; w++) {
            usleep(10 * 1000);
            if (waitpid(pid, &st, WNOHANG) > 0) stopped = 1;
        }
        if (!stopped) {
            ptrace(PTRACE_INTERRUPT, pid, NULL, NULL);
            waitpid(pid, &st, 0);
        }
    }

    struct user_regs_struct regs, orig;
    if (ptrace(PTRACE_GETREGS, pid, NULL, &regs) == -1) {
        perror("PTRACE_GETREGS");
        goto detach_restore;
    }
    orig = regs;

    unsigned long scratch = ((orig.rsp & ~0xFFFULL) - SCRATCH_OFF) & ~0xFUL;
    unsigned long path_addr = scratch + PATH_OFF;

    /* stage 2 shellcode with progress markers:
     *   [scratch+0x800] = 0xDEAD0001 once we start
     *   [scratch+0x900] = dlopen() return value (0 = failed) */
    unsigned char sc[64];
    int n = 0;
    long d1 = (long)(scratch + 0x800) - (long)(scratch + n + 11);
    sc[n++] = 0x48; sc[n++] = 0xC7; sc[n++] = 0x05;     /* mov qword [rip+d1], imm32 */
    for (int i = 0; i < 4; i++) sc[n++] = (unsigned char)(d1 >> (8 * i));
    sc[n++] = 0x01; sc[n++] = 0x00; sc[n++] = 0xDE; sc[n++] = 0xAD;
    sc[n++] = 0x48; sc[n++] = 0xBF;                     /* movabs rdi, imm64 */
    for (int i = 0; i < 8; i++) sc[n++] = (unsigned char)(path_addr >> (8 * i));
    const char *fflag = getenv("INJECT_FLAGS");
    unsigned long dflags = fflag ? strtoul(fflag, NULL, 0) : 2;
    sc[n++] = 0x48; sc[n++] = 0xC7; sc[n++] = 0xC6;     /* mov rsi, flags */
    for (int i = 0; i < 4; i++) sc[n++] = (unsigned char)(dflags >> (8 * i));
    long rel = (long)dlopen_addr - (long)(scratch + n + 5);
    sc[n++] = 0xE8;                                     /* call dlopen */
    for (int i = 0; i < 4; i++) sc[n++] = (unsigned char)(rel >> (8 * i));
    long d2 = (long)(scratch + 0x900) - (long)(scratch + n + 7);
    sc[n++] = 0x48; sc[n++] = 0x89; sc[n++] = 0x05;     /* mov [rip+d2], rax */
    for (int i = 0; i < 4; i++) sc[n++] = (unsigned char)(d2 >> (8 * i));
    sc[n++] = 0xEB; sc[n++] = 0xFE;                     /* jmp $ */

    char memp[64];
    snprintf(memp, sizeof(memp), "/proc/%d/mem", (int)pid);
    int memfd = open(memp, O_RDWR);
    if (memfd == -1) {
        perror("open /proc/pid/mem");
        goto detach_restore;
    }
    uint64_t land = scratch;
    if (mem_write(memfd, scratch, sc, (size_t)n) ||
        mem_write(memfd, path_addr, lib, strlen(lib) + 1) ||
        mem_write(memfd, scratch + 0x100, &land, sizeof(land))) {
        perror("mem write");
        close(memfd);
        goto detach_restore;
    }
    close(memfd);

    /* stage 1: one-gadget mprotect(scratch, 0x2000, RWX); stacks are NX,
     * so shellcode can only run after this. The gadget's `ret` pops
     * [scratch+0x100] == scratch and lands in stage 2 (the dlopen stub). */
    regs.rdi = scratch;
    regs.rsi = 0x41000;
    regs.rdx = 7;             /* PROT_READ|WRITE|EXEC */
    regs.rsp = scratch + 0x100;
    regs.rip = mprot;
    if (ptrace(PTRACE_SETREGS, pid, NULL, &regs) == -1) {
        perror("PTRACE_SETREGS");
        goto detach_restore;
    }
    ptrace(PTRACE_CONT, pid, NULL, NULL);

    for (int i = 0; i < waitsec * 10 && !found; i++) {
        usleep(100 * 1000);
        snprintf(memp, sizeof(memp), "/proc/%d/maps", (int)pid);
        int fd = open(memp, O_RDONLY);
        if (fd == -1) break;                 /* target died */
        /* read the WHOLE maps file: the lib line can be far past 4K */
        static char mbuf[524288];
        size_t got = 0;
        ssize_t r;
        while ((r = read(fd, mbuf + got, sizeof(mbuf) - 1 - got)) > 0)
            got += (size_t)r;
        close(fd);
        mbuf[got] = 0;
        if (strstr(mbuf, lib)) found = 1;
    }
    fprintf(stderr, "inject: lib present in target maps: %s\n",
            found ? "YES" : "no");
    /* read back stub markers for diagnosis */
    {
        snprintf(memp, sizeof(memp), "/proc/%d/mem", (int)pid);
        int mfd = open(memp, O_RDONLY);
        if (mfd != -1) {
            uint64_t m1 = 0, m2 = 0;
            char pbuf[64] = {0};
            pread(mfd, &m1, 8, (off_t)(scratch + 0x800));
            pread(mfd, &m2, 8, (off_t)(scratch + 0x900));
            pread(mfd, pbuf, 63, (off_t)path_addr);
            fprintf(stderr, "inject: marker1=%lx marker2(dlopen ret)=%lx path='%s'\n",
                    (unsigned long)m1, (unsigned long)m2, pbuf);
            close(mfd);
        }
    }

detach_restore:
    ptrace(PTRACE_INTERRUPT, pid, NULL, NULL);
    waitpid(pid, &st, 0);
    ptrace(PTRACE_SETREGS, pid, NULL, &orig);
    ptrace(PTRACE_DETACH, pid, NULL, NULL);
    fprintf(stderr, "inject: detached, target resumed\n");
    return found ? 0 : 3;
}
