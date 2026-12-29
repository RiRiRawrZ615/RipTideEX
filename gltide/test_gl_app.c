/*
 * test_gl_app.c - minimal SDL2 legacy-GL app to exercise gltide's hooks:
 * one VBO, one IBO, one texture upload, glDrawArrays + glDrawElements,
 * ~3 seconds of frames then exit. Legacy (compatibility) context so no
 * shaders are needed; fixed-function vertex arrays feed the hooks.
 *
 * Build: gcc -O2 -o test_gl_app test_gl_app.c -lSDL2 -lGL
 * Run:   GLTIDE_CAP=/tmp/gltide_t1 LD_PRELOAD=.../libgltide.so ./test_gl_app
 */
#include <SDL2/SDL.h>
#include <GL/gl.h>
#include <stdio.h>

/* Fedora's legacy GL headers (and its glext.h) stop before the VBO
 * generation; declare exactly what this app uses. x86_64 ABI-identical. */
extern void glGenBuffers(GLsizei n, unsigned int *buffers);
extern void glBindBuffer(GLenum target, unsigned int buffer);
extern void glBufferData(GLenum target, long size, const void *data, GLenum usage);
extern void glGenTextures(GLsizei n, unsigned int *textures);
extern void glBindTexture(GLenum target, unsigned int texture);
extern void glTexImage2D(GLenum target, GLint level, GLint internalformat,
                         GLsizei width, GLsizei height, GLint border,
                         GLenum format, GLenum type, const void *pixels);

int main(void)
{
    if (SDL_Init(SDL_INIT_VIDEO) != 0) {
        fprintf(stderr, "SDL_Init: %s\n", SDL_GetError());
        return 1;
    }
    SDL_Window *w = SDL_CreateWindow("gltide test", 120, 120, 320, 240,
                                     SDL_WINDOW_OPENGL);
    if (!w) { fprintf(stderr, "CreateWindow: %s\n", SDL_GetError()); return 1; }
    SDL_GLContext c = SDL_GL_CreateContext(w);
    if (!c) { fprintf(stderr, "CreateContext: %s\n", SDL_GetError()); return 1; }

    float verts[18] = {
        -0.6f, -0.6f, 0.0f,   0.6f, -0.6f, 0.0f,   0.0f, 0.6f, 0.0f,
        -0.3f, -0.3f, -0.1f,  0.3f, -0.3f, -0.1f,  0.0f, 0.3f,  0.1f,
    };
    unsigned int idx[6] = {0, 1, 2, 3, 4, 5};
    unsigned char px[4 * 4 * 4];
    for (int i = 0; i < 64; i++) {
        px[i * 4 + 0] = 255;
        px[i * 4 + 1] = (unsigned char)i;
        px[i * 4 + 2] = 128;
        px[i * 4 + 3] = 255;
    }

    unsigned int vb = 0, ib = 0, tex = 0;
    glGenBuffers(1, &vb);
    glBindBuffer(GL_ARRAY_BUFFER, vb);
    glBufferData(GL_ARRAY_BUFFER, sizeof(verts), verts, GL_STATIC_DRAW);
    glGenBuffers(1, &ib);
    glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, ib);
    glBufferData(GL_ELEMENT_ARRAY_BUFFER, sizeof(idx), idx, GL_STATIC_DRAW);
    glGenTextures(1, &tex);
    glBindTexture(GL_TEXTURE_2D, tex);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, 4, 4, 0, GL_RGBA,
                 GL_UNSIGNED_BYTE, px);

    glEnableClientState(GL_VERTEX_ARRAY);
    glVertexPointer(3, GL_FLOAT, 0, 0);

    Uint32 t0 = SDL_GetTicks();
    int frames = 0;
    int quit = 0;
    while (!quit && SDL_GetTicks() - t0 < 3000) {
        SDL_Event e;
        while (SDL_PollEvent(&e))
            if (e.type == SDL_QUIT) quit = 1;
        glClear(GL_COLOR_BUFFER_BIT);
        glDrawArrays(GL_TRIANGLES, 0, 3);
        glDrawElements(GL_TRIANGLES, 6, GL_UNSIGNED_INT, 0);
        SDL_GL_SwapWindow(w);
        frames++;
    }
    printf("gltide test: %d frames\n", frames);
    SDL_GL_DeleteContext(c);
    SDL_DestroyWindow(w);
    SDL_Quit();
    return 0;
}
