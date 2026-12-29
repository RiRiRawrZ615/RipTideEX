/*
 * vkcap_test.c - POC C test harness: minimal valid Vulkan triangle app.
 * Creates instance+device, one host-visible VB and IB, records a single
 * vkCmdDrawIndexed into a real render pass, submits, waits. With the vkcap
 * layer active (VK_LAYER_PATH + GLOBAL manifest, or VK_INSTANCE_LAYERS)
 * the layer should log the draw and optionally dump the buffers.
 *
 * Build: gcc -O2 -o vkcap_test vkcap_test.c -lvulkan
 */
#include <vulkan/vulkan.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CK(x) do { VkResult r_ = (x); if (r_ != VK_SUCCESS) { \
    fprintf(stderr, "FAIL %s = %d at %s:%d\n", #x, (int)r_, __FILE__, __LINE__); exit(1); } } while (0)
#define STAGE(s) do { fprintf(stderr, "stage: %s\n", s); fflush(stderr); } while (0)

static VkInstance g_inst;
static VkPhysicalDevice g_phys;
static VkDevice g_dev;
static VkQueue g_queue;
static uint32_t g_qfamily;

static VkBuffer create_buf(VkDeviceSize size, VkBufferUsageFlags usage, void *fill, int fill_u32)
{
    VkBuffer buf; VkDeviceMemory mem; VkMemoryRequirements req = {0,0,0};
    VkBufferCreateInfo bi = { VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO, NULL, 0, size,
                              usage, VK_SHARING_MODE_EXCLUSIVE, 0, NULL };
    CK(vkCreateBuffer(g_dev, &bi, NULL, &buf));
    vkGetBufferMemoryRequirements(g_dev, buf, &req); /* void in 1.4.341 headers */
    VkMemoryAllocateInfo ai = { VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO, NULL, req.size, 0 };
    /* find host-visible|coherent type */
    VkPhysicalDeviceMemoryProperties mp;
    vkGetPhysicalDeviceMemoryProperties(g_phys, &mp);
    for (uint32_t i = 0; i < mp.memoryTypeCount; i++)
        if ((req.memoryTypeBits & (1u << i)) &&
            (mp.memoryTypes[i].propertyFlags & VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT) &&
            (mp.memoryTypes[i].propertyFlags & VK_MEMORY_PROPERTY_HOST_COHERENT_BIT)) {
            ai.memoryTypeIndex = i; break;
        }
    CK(vkAllocateMemory(g_dev, &ai, NULL, &mem));
    CK(vkBindBufferMemory(g_dev, buf, mem, 0));
    if (fill) {
        void *p; CK(vkMapMemory(g_dev, mem, 0, size, 0, &p));
        memcpy(p, fill, (size_t)size);
        vkUnmapMemory(g_dev, mem);
    }
    (void)fill_u32;
    return buf;
}

int main(void)
{
    /* --- instance --- */
    VkApplicationInfo app = { VK_STRUCTURE_TYPE_APPLICATION_INFO, NULL, "vkcap_test", 0,
                              NULL, 0, VK_API_VERSION_1_1 };
    VkInstanceCreateInfo ii = { VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO, NULL, 0, &app, 0, NULL, 0, NULL };
    CK(vkCreateInstance(&ii, NULL, &g_inst)); STAGE("instance");

    uint32_t cnt = 0;
    CK(vkEnumeratePhysicalDevices(g_inst, &cnt, NULL));
    if (!cnt) { fprintf(stderr, "no physical devices\n"); return 1; }
    CK(vkEnumeratePhysicalDevices(g_inst, &cnt, &g_phys)); STAGE("enum");
    printf("phys: fetching name\n");
    {
        char name[256] = {0};
        VkPhysicalDeviceProperties pd;
        vkGetPhysicalDeviceProperties(g_phys, &pd);
        snprintf(name, sizeof(name), "%s", pd.deviceName);
        printf("phys[0]: %s (api %d.%d.%d)\n", name,
               VK_VERSION_MAJOR(pd.apiVersion), VK_VERSION_MINOR(pd.apiVersion),
               VK_VERSION_PATCH(pd.apiVersion));
    }

    /* --- queue family --- */
    uint32_t fc = 0;
    vkGetPhysicalDeviceQueueFamilyProperties(g_phys, &fc, NULL);
    VkQueueFamilyProperties qf[16];
    if (fc > 16) fc = 16;
    vkGetPhysicalDeviceQueueFamilyProperties(g_phys, &fc, qf);
    int found = -1;
    for (uint32_t i = 0; i < fc; i++)
        if (qf[i].queueFlags & VK_QUEUE_GRAPHICS_BIT) { found = (int)i; break; }
    if (found < 0) { fprintf(stderr, "no graphics queue\n"); return 1; }
    g_qfamily = (uint32_t)found; STAGE("qfamily");

    /* --- device --- */
    float prio = 1.0f;
    VkDeviceQueueCreateInfo qi = { VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO, NULL, 0,
                                   g_qfamily, 1, &prio };
    VkDeviceCreateInfo di = { VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO, NULL, 0, 1, &qi,
                              0, NULL, 0, NULL, NULL };
    CK(vkCreateDevice(g_phys, &di, NULL, &g_dev)); STAGE("device");
    vkGetDeviceQueue(g_dev, g_qfamily, 0, &g_queue); STAGE("queue");

    /* --- 1x1 RGBA image + render pass + framebuffer --- */
    VkImage img; VkDeviceMemory imgmem; VkImageView iv;
    VkImageCreateInfo ic = { VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO, NULL, 0, VK_IMAGE_TYPE_2D,
                             VK_FORMAT_R8G8B8A8_UNORM, {1,1,1}, 1, 1, VK_SAMPLE_COUNT_1_BIT,
                             VK_IMAGE_TILING_OPTIMAL, VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT,
                             VK_SHARING_MODE_EXCLUSIVE, 0, NULL, VK_IMAGE_LAYOUT_UNDEFINED };
    CK(vkCreateImage(g_dev, &ic, NULL, &img)); STAGE("image");
    VkMemoryRequirements ireq;
    vkGetImageMemoryRequirements(g_dev, img, &ireq);
    VkPhysicalDeviceMemoryProperties mp;
    vkGetPhysicalDeviceMemoryProperties(g_phys, &mp);
    VkMemoryAllocateInfo aim = { VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO, NULL, ireq.size, 0 };
    for (uint32_t i = 0; i < mp.memoryTypeCount; i++)
        if ((ireq.memoryTypeBits & (1u << i)) &&
            (mp.memoryTypes[i].propertyFlags & VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT)) {
            aim.memoryTypeIndex = i; break;
        }
    CK(vkAllocateMemory(g_dev, &aim, NULL, &imgmem)); STAGE("imgmem");
    CK(vkBindImageMemory(g_dev, img, imgmem, 0)); STAGE("bindimg");
    VkImageViewCreateInfo ivc = { VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO, NULL, 0, img,
                                  VK_IMAGE_VIEW_TYPE_2D, VK_FORMAT_R8G8B8A8_UNORM,
                                  {VK_COMPONENT_SWIZZLE_IDENTITY,VK_COMPONENT_SWIZZLE_IDENTITY,VK_COMPONENT_SWIZZLE_IDENTITY,VK_COMPONENT_SWIZZLE_IDENTITY},
                                  {VK_IMAGE_ASPECT_COLOR_BIT,0,1,0,1} };
    CK(vkCreateImageView(g_dev, &ivc, NULL, &iv)); STAGE("imageview");

    VkAttachmentDescription ad = { 0 };
    ad.format = VK_FORMAT_R8G8B8A8_UNORM;
    ad.samples = VK_SAMPLE_COUNT_1_BIT;
    ad.initialLayout = VK_IMAGE_LAYOUT_UNDEFINED;
    ad.finalLayout = VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL;
    ad.loadOp = VK_ATTACHMENT_LOAD_OP_CLEAR;
    ad.storeOp = VK_ATTACHMENT_STORE_OP_STORE;
    ad.stencilLoadOp = VK_ATTACHMENT_LOAD_OP_DONT_CARE;
    ad.stencilStoreOp = VK_ATTACHMENT_STORE_OP_DONT_CARE;
    VkAttachmentReference ar = { 0, VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL };
    VkSubpassDescription sd = { 0, VK_PIPELINE_BIND_POINT_GRAPHICS, 0, NULL, 1, &ar, NULL, NULL, 0, NULL };
    VkRenderPassCreateInfo rpc = { VK_STRUCTURE_TYPE_RENDER_PASS_CREATE_INFO, NULL, 0, 1, &ad, 1, &sd, 0, NULL };
    VkRenderPass rp;
    CK(vkCreateRenderPass(g_dev, &rpc, NULL, &rp)); STAGE("renderpass");
    VkFramebufferCreateInfo fbci = { VK_STRUCTURE_TYPE_FRAMEBUFFER_CREATE_INFO, NULL, 0, rp, 1, &iv, 1, 1, 0 };
    VkFramebuffer fb;
    CK(vkCreateFramebuffer(g_dev, &fbci, NULL, &fb)); STAGE("framebuffer");

    /* --- geometry: triangle --- */
    float verts[9] = { 0.0f, 0.5f, 0.0f,  -0.5f, -0.5f, 0.0f,  0.5f, -0.5f, 0.0f };
    uint32_t idx[3] = { 0, 1, 2 };
    VkBuffer vb = create_buf(sizeof(verts), VK_BUFFER_USAGE_VERTEX_BUFFER_BIT, verts, 0);
    VkBuffer ib = create_buf(sizeof(idx), VK_BUFFER_USAGE_INDEX_BUFFER_BIT, idx, 1); STAGE("geobufs");

    /* --- command buffer: begin, clear, bind, draw, end --- */
    VkCommandPoolCreateInfo cpci = { VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO, NULL,
                                     VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT, g_qfamily };
    VkCommandPool pool;
    CK(vkCreateCommandPool(g_dev, &cpci, NULL, &pool));
    VkCommandBufferAllocateInfo cbi = { VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO, NULL,
                                        pool, VK_COMMAND_BUFFER_LEVEL_PRIMARY, 1 };
    VkCommandBuffer cmdb;
    CK(vkAllocateCommandBuffers(g_dev, &cbi, &cmdb)); STAGE("cmdb-alloc");
    VkCommandBufferBeginInfo cbbi = { VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO, NULL,
                                      VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT, NULL };
    CK(vkBeginCommandBuffer(cmdb, &cbbi)); STAGE("begin");
    VkClearValue cv = { { { 0.1f, 0.2f, 0.3f, 1.0f } } };
    VkRenderPassBeginInfo rpb = { VK_STRUCTURE_TYPE_RENDER_PASS_BEGIN_INFO, NULL, rp, fb,
                                  { {0,0}, {1,1} }, 1, &cv };
    vkCmdBeginRenderPass(cmdb, &rpb, VK_SUBPASS_CONTENTS_INLINE); STAGE("rp-begin");
    VkViewport vp = { 0, 0, 1, 1, 0, 1 };
    VkRect2D sc = { {0,0}, {1,1} };
    vkCmdSetViewport(cmdb, 0, 1, &vp);
    vkCmdSetScissor(cmdb, 0, 1, &sc);
    vkCmdBindVertexBuffers(cmdb, 0, 1, &vb, (VkDeviceSize[]){0}); STAGE("bind-vb");
    vkCmdBindIndexBuffer(cmdb, ib, 0, VK_INDEX_TYPE_UINT32); STAGE("bind-ib");
    vkCmdDrawIndexed(cmdb, 3, 1, 0, 0, 0); STAGE("draw");
    vkCmdEndRenderPass(cmdb);
    CK(vkEndCommandBuffer(cmdb)); STAGE("end");

    VkSubmitInfo si = { VK_STRUCTURE_TYPE_SUBMIT_INFO, NULL, 0, NULL, NULL, 1, &cmdb, 0, NULL };
    CK(vkQueueSubmit(g_queue, 1, &si, VK_NULL_HANDLE)); STAGE("submit");
    CK(vkQueueWaitIdle(g_queue)); STAGE("waitidle");
    printf("submit OK; check vkcap log\n");

    vkDestroyFramebuffer(g_dev, fb, NULL);
    vkDestroyRenderPass(g_dev, rp, NULL);
    vkDestroyImageView(g_dev, iv, NULL);
    vkFreeMemory(g_dev, imgmem, NULL);
    vkDestroyImage(g_dev, img, NULL);
    vkDestroyBuffer(g_dev, vb, NULL);
    vkDestroyBuffer(g_dev, ib, NULL);
    vkFreeCommandBuffers(g_dev, pool, 1, &cmdb);
    vkDestroyCommandPool(g_dev, pool, NULL);
    vkDestroyDevice(g_dev, NULL);
    vkDestroyInstance(g_inst, NULL);
    return 0;
}
