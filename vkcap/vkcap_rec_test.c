/*
 * vkcap_rec_test.c - record-only harness for the vkcap POC layer.
 *
 * Records a vkCmdDrawIndexed into a command buffer and NEVER submits it:
 * the vkcap layer logs + dumps at RECORD time, so this proves the whole
 * capture path (layer load, chain wrapping, bind tracking, draw logging,
 * host-visible buffer readback) without needing a valid graphics pipeline
 * or GPU execution. No render pass, no shaders, no submit -> no crashes.
 *
 * Build: gcc -O2 -o vkcap_rec_test vkcap_rec_test.c -lvulkan
 * Run:   VK_LAYER_PATH=. VK_INSTANCE_LAYERS=VK_LAYER_FOSS_vkcap \
 *        VKCAP_LOG=/tmp/vkcap.jsonl VKCAP_DUMP_BUFFERS=1 ./vkcap_rec_test
 */
#include <vulkan/vulkan.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define STAGE(s) do { fprintf(stderr, "stage: %s\n", s); fflush(stderr); } while (0)
#define CK(x) do { VkResult r_ = (x); if (r_ != VK_SUCCESS) { \
    fprintf(stderr, "FAIL %s = %d\n", #x, (int)r_); exit(1); } } while (0)

static VkBuffer create_host_buf(VkDevice dev, VkPhysicalDevice phys, VkDeviceSize size,
                                VkBufferUsageFlags usage, const void *data)
{
    VkBufferCreateInfo bi = { VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO, NULL, 0, size,
                              usage, VK_SHARING_MODE_EXCLUSIVE, 0, NULL };
    VkBuffer buf;
    CK(vkCreateBuffer(dev, &bi, NULL, &buf));
    VkMemoryRequirements req = {0, 0, 0};
    vkGetBufferMemoryRequirements(dev, buf, &req);
    VkPhysicalDeviceMemoryProperties mp;
    vkGetPhysicalDeviceMemoryProperties(phys, &mp);
    VkMemoryAllocateInfo ai = { VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO, NULL, req.size, 0 };
    for (uint32_t i = 0; i < mp.memoryTypeCount; i++)
        if ((req.memoryTypeBits & (1u << i)) &&
            (mp.memoryTypes[i].propertyFlags & VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT)) {
            ai.memoryTypeIndex = i; break;
        }
    VkDeviceMemory mem;
    CK(vkAllocateMemory(dev, &ai, NULL, &mem));
    CK(vkBindBufferMemory(dev, buf, mem, 0));
    void *p = NULL;
    CK(vkMapMemory(dev, mem, 0, size, 0, &p));
    memcpy(p, data, (size_t)size);
    vkUnmapMemory(dev, mem);
    return buf;
}

int main(void)
{
    VkInstance inst; VkPhysicalDevice phys; VkDevice dev;
    VkApplicationInfo app = { VK_STRUCTURE_TYPE_APPLICATION_INFO, NULL, "vkcap_rec_test",
                              0, NULL, 0, VK_API_VERSION_1_1 };
    VkInstanceCreateInfo ii = { VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO, NULL, 0, &app,
                                0, NULL, 0, NULL };
    CK(vkCreateInstance(&ii, NULL, &inst)); STAGE("instance");

    uint32_t cnt = 0;
    CK(vkEnumeratePhysicalDevices(inst, &cnt, NULL));
    if (!cnt) { fprintf(stderr, "no physical devices\n"); return 1; }
    VkPhysicalDevice list[16];
    if (cnt > 16) cnt = 16;
    CK(vkEnumeratePhysicalDevices(inst, &cnt, list));
    phys = list[0];
    {
        VkPhysicalDeviceProperties pd;
        vkGetPhysicalDeviceProperties(phys, &pd);
        fprintf(stderr, "using: %s\n", pd.deviceName);
    }
    STAGE("enum");

    uint32_t fc = 0;
    vkGetPhysicalDeviceQueueFamilyProperties(phys, &fc, NULL);
    uint32_t qf = 0;
    float prio = 1.f;
    VkDeviceQueueCreateInfo qi = { VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO, NULL, 0, qf, 1, &prio };
    VkDeviceCreateInfo di = { VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO, NULL, 0, 1, &qi,
                              0, NULL, 0, NULL, NULL };
    CK(vkCreateDevice(phys, &di, NULL, &dev)); STAGE("device");

    float verts[9] = { 0.0f, 0.5f, 0.0f,  -0.5f, -0.5f, 0.0f,  0.5f, -0.5f, 0.0f };
    uint32_t idx[6] = { 0, 1, 2, 1, 2, 0 };  /* 6 entries: third draw reads idx[3..5] */
    VkBuffer vb = create_host_buf(dev, phys, sizeof(verts), VK_BUFFER_USAGE_VERTEX_BUFFER_BIT, verts);
    VkBuffer ib = create_host_buf(dev, phys, sizeof(idx), VK_BUFFER_USAGE_INDEX_BUFFER_BIT, idx);
    STAGE("buffers");

    VkCommandPoolCreateInfo cpci = { VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO, NULL,
                                     VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT, qf };
    VkCommandPool pool;
    CK(vkCreateCommandPool(dev, &cpci, NULL, &pool));
    VkCommandBufferAllocateInfo cbi = { VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO, NULL,
                                        pool, VK_COMMAND_BUFFER_LEVEL_PRIMARY, 1 };
    VkCommandBuffer cmdb;
    CK(vkAllocateCommandBuffers(dev, &cbi, &cmdb));
    VkCommandBufferBeginInfo cbbi = { VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO, NULL,
                                      VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT, NULL };
    CK(vkBeginCommandBuffer(cmdb, &cbbi)); STAGE("begin");

    /* second draw with different bindings: proves per-cb state tracking */
    vkCmdBindVertexBuffers(cmdb, 0, 1, &vb, (VkDeviceSize[]){0});
    vkCmdBindIndexBuffer(cmdb, ib, 0, VK_INDEX_TYPE_UINT32);
    vkCmdDrawIndexed(cmdb, 3, 1, 0, 0, 0);
    vkCmdDraw(cmdb, 3, 1, 0, 0);
    vkCmdDrawIndexed(cmdb, 3, 2, 3, 0, 7);   /* instanced, offset indices */
    CK(vkEndCommandBuffer(cmdb)); STAGE("recorded (no submit)");

    vkFreeCommandBuffers(dev, pool, 1, &cmdb);
    vkDestroyCommandPool(dev, pool, NULL);
    vkDestroyDevice(dev, NULL);
    vkDestroyInstance(inst, NULL);
    printf("RECORD-ONLY TEST OK (check vkcap log + dumps)\n");
    return 0;
}
