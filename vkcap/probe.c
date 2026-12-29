/* probe.c: minimal bind-path probe. If this segfaults, the bind ABI is the problem. */
#include <vulkan/vulkan.h>
#include <stdio.h>
#include <string.h>
#define STAGE(s) do { fprintf(stderr, "stage: %s\n", s); fflush(stderr); } while (0)
#define CK(x) do { VkResult r_ = (x); if (r_ != VK_SUCCESS) { \
    fprintf(stderr, "FAIL %s = %d\n", #x, (int)r_); return 1; } } while (0)

int main(void)
{
    VkInstance inst; VkPhysicalDevice phys; VkDevice dev;
    VkApplicationInfo app = { VK_STRUCTURE_TYPE_APPLICATION_INFO, NULL, "probe", 0, NULL, 0, VK_API_VERSION_1_1 };
    VkInstanceCreateInfo ii = { VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO, NULL, 0, &app, 0, NULL, 0, NULL, NULL };
    CK(vkCreateInstance(&ii, NULL, &inst)); STAGE("instance");
    uint32_t n = 1;
    CK(vkEnumeratePhysicalDevices(inst, &n, &phys)); STAGE("enum");
    uint32_t fc = 0;
    vkGetPhysicalDeviceQueueFamilyProperties(phys, &fc, NULL);
    uint32_t qf = 0;
    for (uint32_t i = 0; i < fc; i++) {
        VkQueueFamilyProperties p;
        vkGetPhysicalDeviceQueueFamilyProperties(phys, &fc, &p); /* one at a time, sloppy but fine */
        break;
    }
    float prio = 1.f;
    VkDeviceQueueCreateInfo qi = { VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO, NULL, 0, qf, 1, &prio };
    VkDeviceCreateInfo di = { VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO, NULL, 0, 1, &qi, 0, NULL, 0, NULL, NULL };
    CK(vkCreateDevice(phys, &di, NULL, &dev)); STAGE("device");

    VkBuffer buf; VkDeviceMemory mem;
    VkBufferCreateInfo bi = { VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO, NULL, 0, 64,
                              VK_BUFFER_USAGE_VERTEX_BUFFER_BIT, VK_SHARING_MODE_EXCLUSIVE, 0, NULL };
    CK(vkCreateBuffer(dev, &bi, NULL, &buf)); STAGE("createBuffer");
    VkMemoryRequirements req = {0,0,0};
    vkGetBufferMemoryRequirements(dev, buf, &req); STAGE("getReq");
    VkPhysicalDeviceMemoryProperties mp;
    vkGetPhysicalDeviceMemoryProperties(phys, &mp); STAGE("memProps");
    VkMemoryAllocateInfo ai = { VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO, NULL, req.size, 0 };
    for (uint32_t i = 0; i < mp.memoryTypeCount; i++)
        if ((req.memoryTypeBits & (1u << i)) &&
            (mp.memoryTypes[i].propertyFlags & VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT)) {
            ai.memoryTypeIndex = i; break;
        }
    CK(vkAllocateMemory(dev, &ai, NULL, &mem)); STAGE("allocMem");
    /* THE TEST: device-first (1.4.341 header) signature */
    CK(vkBindBufferMemory(dev, buf, mem, 0)); STAGE("bindBufferMemory-deviceFirst");
    void *p = NULL;
    CK(vkMapMemory(dev, mem, 0, 64, 0, &p)); STAGE("mapMemory");
    memset(p, 0xAB, 64); STAGE("memset");
    vkUnmapMemory(dev, mem); STAGE("unmap");
    printf("PROBE OK\n");
    return 0;
}
