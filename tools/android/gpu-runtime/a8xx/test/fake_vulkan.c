/* A Vulkan and a KGSL that exist only in a test: enough to run coh-vulkan-gpu-probe-v2.c's
 * production path on any machine and steer every branch of it from the environment.
 *
 *   FAKE_KGSL            absent | denied | present (default)   what opening /dev/kgsl-3d0 does
 *   FAKE_KGSL_IOCTL      fail                                  the property request is refused
 *   FAKE_KGSL_CHIP       the chip id KGSL reports (default 0x44050001)
 *   FAKE_VK_FAIL         the first Vulkan call of that name fails (instance, device, buffer, ...)
 *   FAKE_VK_DEVICES      how many physical devices there are (default 1)
 *   FAKE_VK_DEVICE_ID    deviceID (default: the KGSL chip)
 *   FAKE_VK_VERSION      driverVersion (default: none, so a test must give it)
 *   FAKE_VK_DRIVER_ID    driverID (default 18, Turnip)
 *   FAKE_VK_VENDOR       vendorID (default 0x5143)
 *   FAKE_VK_NAME         deviceName
 *   FAKE_VK_FILL         skip: the submitted fill never reaches memory
 */
#define _POSIX_C_SOURCE 200809L
#include <vulkan/vulkan.h>
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

struct coh_kgsl_devinfo {
    unsigned int device_id, chip_id, mmu_enabled;
    unsigned long gmem_gpubaseaddr;
    unsigned int gpu_id;
    size_t gmem_sizebytes;
};
struct coh_kgsl_getproperty { unsigned int type; void *value; size_t sizebytes; };

int __real_open(const char *path, int flags, ...);
int __real_ioctl(int fd, unsigned long request, ...);
static int kgsl_fd = -1;

static unsigned long number(const char *name, unsigned long fallback) {
    const char *text = getenv(name);
    return text && text[0] ? strtoul(text, NULL, 0) : fallback;
}
static int is(const char *name, const char *value) {
    const char *text = getenv(name);
    return text && !strcmp(text, value);
}

int __wrap_open(const char *path, int flags, ...) {
    if (!strcmp(path, "/dev/kgsl-3d0")) {
        if (is("FAKE_KGSL", "absent")) { errno = ENOENT; return -1; }
        if (is("FAKE_KGSL", "denied")) { errno = EACCES; return -1; }
        kgsl_fd = __real_open("/dev/null", O_RDWR);
        return kgsl_fd;
    }
    return __real_open(path, flags, 0);
}

int __wrap_ioctl(int fd, unsigned long request, ...) {
    va_list arguments;
    void *argument;
    va_start(arguments, request);
    argument = va_arg(arguments, void *);
    va_end(arguments);
    if (fd == kgsl_fd && fd >= 0) {
        struct coh_kgsl_getproperty *property = argument;
        struct coh_kgsl_devinfo *info;
        if (is("FAKE_KGSL_IOCTL", "fail") || property->type != 1 || property->sizebytes != sizeof(*info)) { errno = EINVAL; return -1; }
        info = property->value;
        info->device_id = 1; info->chip_id = (unsigned int)number("FAKE_KGSL_CHIP", 0x44050001u);
        info->mmu_enabled = 1; info->gmem_gpubaseaddr = 0; info->gpu_id = 0; info->gmem_sizebytes = 3u * 1024 * 1024;
        return 0;
    }
    return __real_ioctl(fd, request, argument);
}

static int instance_token, physical_token, device_token, queue_token, command_token, buffer_token, pool_token, fence_token;
static unsigned char *memory_bytes;
static size_t memory_size;
static uint32_t fill_word;
static VkDeviceSize fill_offset, fill_size;
static int fill_recorded;

static int fails(const char *stage) { return is("FAKE_VK_FAIL", stage); }

VkResult vkCreateInstance(const VkInstanceCreateInfo *info, const void *allocator, VkInstance *out) {
    (void)info; (void)allocator;
    if (fails("instance")) return VK_ERROR_INITIALIZATION_FAILED;
    *out = (VkInstance)&instance_token; return VK_SUCCESS;
}
VkResult vkEnumeratePhysicalDevices(VkInstance instance, uint32_t *count, VkPhysicalDevice *out) {
    uint32_t devices = (uint32_t)number("FAKE_VK_DEVICES", 1);
    (void)instance;
    if (fails("devices")) return VK_ERROR_INITIALIZATION_FAILED;
    if (out && devices && *count) out[0] = (VkPhysicalDevice)&physical_token;
    *count = devices; return VK_SUCCESS;
}
void vkGetPhysicalDeviceProperties2(VkPhysicalDevice physical, VkPhysicalDeviceProperties2 *out) {
    VkPhysicalDeviceDriverProperties *driver = out->pNext;
    const char *name = getenv("FAKE_VK_NAME");
    (void)physical;
    out->properties.apiVersion = VK_MAKE_VERSION(1, 3, 290);
    out->properties.driverVersion = (uint32_t)number("FAKE_VK_VERSION", 0);
    out->properties.vendorID = (uint32_t)number("FAKE_VK_VENDOR", 0x5143);
    out->properties.deviceID = (uint32_t)number("FAKE_VK_DEVICE_ID", number("FAKE_KGSL_CHIP", 0x44050001u));
    out->properties.deviceType = VK_PHYSICAL_DEVICE_TYPE_INTEGRATED_GPU;
    snprintf(out->properties.deviceName, sizeof(out->properties.deviceName), "%s", name ? name : "Turnip Adreno (TM) 830");
    if (driver) {
        driver->driverID = (VkDriverId)number("FAKE_VK_DRIVER_ID", VK_DRIVER_ID_MESA_TURNIP);
        snprintf(driver->driverName, sizeof(driver->driverName), "turnip Mesa driver");
        snprintf(driver->driverInfo, sizeof(driver->driverInfo), "Mesa 26.3.3");
    }
}
void vkGetPhysicalDeviceQueueFamilyProperties(VkPhysicalDevice physical, uint32_t *count, VkQueueFamilyProperties *out) {
    (void)physical;
    if (out && *count) { memset(out, 0, sizeof(*out)); out[0].queueFlags = VK_QUEUE_GRAPHICS_BIT | VK_QUEUE_TRANSFER_BIT; out[0].queueCount = 1; }
    *count = fails("queues") ? 0 : 1;
}
VkResult vkCreateDevice(VkPhysicalDevice physical, const VkDeviceCreateInfo *info, const void *allocator, VkDevice *out) {
    (void)physical; (void)info; (void)allocator;
    if (fails("device")) return VK_ERROR_INITIALIZATION_FAILED;
    *out = (VkDevice)&device_token; return VK_SUCCESS;
}
void vkGetDeviceQueue(VkDevice device, uint32_t family, uint32_t index, VkQueue *out) { (void)device; (void)family; (void)index; *out = (VkQueue)&queue_token; }
VkResult vkCreateBuffer(VkDevice device, const VkBufferCreateInfo *info, const void *allocator, VkBuffer *out) {
    (void)device; (void)info; (void)allocator;
    if (fails("buffer")) return VK_ERROR_INITIALIZATION_FAILED;
    *out = (VkBuffer)&buffer_token; return VK_SUCCESS;
}
void vkGetBufferMemoryRequirements(VkDevice device, VkBuffer buffer, VkMemoryRequirements *out) {
    (void)device; (void)buffer;
    out->size = fails("memory") ? 16 : 4096; out->alignment = 4096; out->memoryTypeBits = 1;
}
void vkGetPhysicalDeviceMemoryProperties(VkPhysicalDevice physical, VkPhysicalDeviceMemoryProperties *out) {
    (void)physical; memset(out, 0, sizeof(*out));
    out->memoryTypeCount = 1;
    out->memoryTypes[0].propertyFlags = VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
}
VkResult vkAllocateMemory(VkDevice device, const VkMemoryAllocateInfo *info, const void *allocator, VkDeviceMemory *out) {
    (void)device; (void)allocator;
    memory_size = (size_t)info->allocationSize; memory_bytes = malloc(memory_size);
    if (!memory_bytes) return VK_ERROR_INITIALIZATION_FAILED;
    memset(memory_bytes, 0xee, memory_size);
    *out = (VkDeviceMemory)memory_bytes; return VK_SUCCESS;
}
VkResult vkBindBufferMemory(VkDevice device, VkBuffer buffer, VkDeviceMemory memory, VkDeviceSize offset) { (void)device; (void)buffer; (void)memory; (void)offset; return VK_SUCCESS; }
VkResult vkMapMemory(VkDevice device, VkDeviceMemory memory, VkDeviceSize offset, VkDeviceSize size, VkFlags flags, void **out) {
    (void)device; (void)memory; (void)offset; (void)size; (void)flags;
    if (fails("map")) return VK_ERROR_INITIALIZATION_FAILED;
    *out = memory_bytes; return VK_SUCCESS;
}
VkResult vkFlushMappedMemoryRanges(VkDevice device, uint32_t count, const VkMappedMemoryRange *ranges) { (void)device; (void)count; (void)ranges; return VK_SUCCESS; }
VkResult vkInvalidateMappedMemoryRanges(VkDevice device, uint32_t count, const VkMappedMemoryRange *ranges) { (void)device; (void)count; (void)ranges; return VK_SUCCESS; }
void vkUnmapMemory(VkDevice device, VkDeviceMemory memory) { (void)device; (void)memory; }
VkResult vkCreateCommandPool(VkDevice device, const VkCommandPoolCreateInfo *info, const void *allocator, VkCommandPool *out) {
    (void)device; (void)info; (void)allocator;
    if (fails("pool")) return VK_ERROR_INITIALIZATION_FAILED;
    *out = (VkCommandPool)&pool_token; return VK_SUCCESS;
}
VkResult vkAllocateCommandBuffers(VkDevice device, const VkCommandBufferAllocateInfo *info, VkCommandBuffer *out) {
    (void)device; (void)info;
    if (fails("command")) return VK_ERROR_INITIALIZATION_FAILED;
    *out = (VkCommandBuffer)&command_token; return VK_SUCCESS;
}
VkResult vkBeginCommandBuffer(VkCommandBuffer command, const VkCommandBufferBeginInfo *info) { (void)command; (void)info; return VK_SUCCESS; }
void vkCmdFillBuffer(VkCommandBuffer command, VkBuffer buffer, VkDeviceSize offset, VkDeviceSize size, uint32_t data) {
    (void)command; (void)buffer; fill_offset = offset; fill_size = size; fill_word = data; fill_recorded = 1;
}
void vkCmdPipelineBarrier(VkCommandBuffer command, VkFlags source, VkFlags destination, VkFlags dependency, uint32_t memory_count,
    const void *memory, uint32_t buffer_count, const VkBufferMemoryBarrier *buffers, uint32_t image_count, const void *images) {
    (void)command; (void)source; (void)destination; (void)dependency; (void)memory_count; (void)memory; (void)buffer_count; (void)buffers; (void)image_count; (void)images;
}
VkResult vkEndCommandBuffer(VkCommandBuffer command) { (void)command; return VK_SUCCESS; }
VkResult vkCreateFence(VkDevice device, const VkFenceCreateInfo *info, const void *allocator, VkFence *out) {
    (void)device; (void)info; (void)allocator;
    if (fails("fence")) return VK_ERROR_INITIALIZATION_FAILED;
    *out = (VkFence)&fence_token; return VK_SUCCESS;
}
VkResult vkQueueSubmit(VkQueue queue, uint32_t count, const VkSubmitInfo *info, VkFence fence) {
    (void)queue; (void)count; (void)info; (void)fence;
    if (fails("submit")) return VK_ERROR_DEVICE_LOST;
    if (fill_recorded && !is("FAKE_VK_FILL", "skip") && fill_offset + fill_size <= memory_size) {
        VkDeviceSize at;
        for (at = 0; at + 4 <= fill_size; at += 4) memcpy(memory_bytes + fill_offset + at, &fill_word, 4);
    }
    return VK_SUCCESS;
}
VkResult vkWaitForFences(VkDevice device, uint32_t count, const VkFence *fences, VkBool32 all, uint64_t timeout) {
    (void)device; (void)count; (void)fences; (void)all; (void)timeout;
    return fails("wait") ? VK_TIMEOUT : VK_SUCCESS;
}
VkResult vkDeviceWaitIdle(VkDevice device) { (void)device; return VK_SUCCESS; }
void vkDestroyFence(VkDevice device, VkFence fence, const void *allocator) { (void)device; (void)fence; (void)allocator; }
void vkDestroyCommandPool(VkDevice device, VkCommandPool pool, const void *allocator) { (void)device; (void)pool; (void)allocator; }
void vkDestroyBuffer(VkDevice device, VkBuffer buffer, const void *allocator) { (void)device; (void)buffer; (void)allocator; }
void vkFreeMemory(VkDevice device, VkDeviceMemory memory, const void *allocator) { (void)device; (void)memory; (void)allocator; free(memory_bytes); memory_bytes = NULL; }
void vkDestroyDevice(VkDevice device, const void *allocator) { (void)device; (void)allocator; }
void vkDestroyInstance(VkInstance instance, const void *allocator) { (void)instance; (void)allocator; }
