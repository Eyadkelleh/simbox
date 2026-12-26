/*
 * screenfix — fill a 0x0 PurpleTVOut CarPlay size.
 *
 * CarKit reads the TVOut display size while Charge a Smile starts. On the
 * Linux TVOut path that size can be 0x0, and FrontBoardServices traps in
 * FBSDisplayMode validityCheck. This library replaces a zero pixel size with
 * 720x480 and a zero physical size with 150x100 mm. Non-zero sizes, including
 * the phone display, stay unchanged.
 *
 * Optional: set SIMBOX_CARPLAY_SCREEN_FIX to the built dylib and append it to
 * X86SIM_A64_DYLD_INSERT_LIBRARIES.
 *
 * Build for the arm64 iOS Simulator, linking libobjc and libSystem:
 *
 *   clang -target arm64-apple-ios17.0-simulator -dynamiclib \
 *     src/simbox/carplay/shim/screenfix.c -o libscreenfix.dylib -lobjc -lSystem
 *
 * A Linux clang without an Apple iOS Simulator SDK cannot emit that Mach-O.
 */

#include <dlfcn.h>
#include <objc/runtime.h>

enum { SCREENFIX_WIDTH = 720, SCREENFIX_HEIGHT = 480 };
enum { SCREENFIX_PHYS_WIDTH_MM = 150, SCREENFIX_PHYS_HEIGHT_MM = 100 };

typedef struct {
    double width;
    double height;
} SFSize;

typedef SFSize (*SFSizeFn)(id, SEL);
typedef long (*SFLongFn)(id, SEL);

static SFSizeFn orig_mode_pixel;
static SFSizeFn orig_mode_size;
static SFSizeFn orig_mode_physical;
static SFLongFn orig_mode_width;
static SFLongFn orig_mode_height;
static SFSizeFn orig_config_pixel;
static SFSizeFn orig_config_size;
static SFSizeFn orig_config_physical;
static SFSizeFn orig_display_pixel;
static SFSizeFn orig_display_size;

static int size_is_empty(SFSize size)
{
    return size.width <= 0.0 || size.height <= 0.0;
}

static SFSize filled_pixels(SFSize size)
{
    if (size_is_empty(size)) {
        size.width = (double)SCREENFIX_WIDTH;
        size.height = (double)SCREENFIX_HEIGHT;
    }
    return size;
}

static SFSize filled_physical(SFSize size)
{
    if (size_is_empty(size)) {
        size.width = (double)SCREENFIX_PHYS_WIDTH_MM;
        size.height = (double)SCREENFIX_PHYS_HEIGHT_MM;
    }
    return size;
}

static SFSize hook_mode_pixel(id self, SEL cmd)
{
    return filled_pixels(orig_mode_pixel(self, cmd));
}

static SFSize hook_mode_size(id self, SEL cmd)
{
    return filled_pixels(orig_mode_size(self, cmd));
}

static SFSize hook_mode_physical(id self, SEL cmd)
{
    return filled_physical(orig_mode_physical(self, cmd));
}

static long hook_mode_width(id self, SEL cmd)
{
    long value = orig_mode_width(self, cmd);
    return value > 0 ? value : SCREENFIX_WIDTH;
}

static long hook_mode_height(id self, SEL cmd)
{
    long value = orig_mode_height(self, cmd);
    return value > 0 ? value : SCREENFIX_HEIGHT;
}

static SFSize hook_config_pixel(id self, SEL cmd)
{
    return filled_pixels(orig_config_pixel(self, cmd));
}

static SFSize hook_config_size(id self, SEL cmd)
{
    return filled_pixels(orig_config_size(self, cmd));
}

static SFSize hook_config_physical(id self, SEL cmd)
{
    return filled_physical(orig_config_physical(self, cmd));
}

static SFSize hook_display_pixel(id self, SEL cmd)
{
    return filled_pixels(orig_display_pixel(self, cmd));
}

static SFSize hook_display_size(id self, SEL cmd)
{
    return filled_pixels(orig_display_size(self, cmd));
}

static void swizzle_size(Class cls, const char *name, IMP hook, SFSizeFn *orig)
{
    SEL sel = sel_registerName(name);
    Method method = class_getInstanceMethod(cls, sel);
    if (method == NULL || *orig != NULL) {
        return;
    }
    *orig = (SFSizeFn)method_getImplementation(method);
    method_setImplementation(method, hook);
}

static void swizzle_long(Class cls, const char *name, IMP hook, SFLongFn *orig)
{
    SEL sel = sel_registerName(name);
    Method method = class_getInstanceMethod(cls, sel);
    if (method == NULL || *orig != NULL) {
        return;
    }
    *orig = (SFLongFn)method_getImplementation(method);
    method_setImplementation(method, hook);
}

static void screenfix_patch(void)
{
    Class mode = objc_getClass("FBSDisplayMode");
    Class config = objc_getClass("FBSDisplayConfiguration");
    Class display = objc_getClass("CADisplay");
    if (mode != NULL) {
        swizzle_size(mode, "pixelSize", (IMP)hook_mode_pixel, &orig_mode_pixel);
        swizzle_size(mode, "size", (IMP)hook_mode_size, &orig_mode_size);
        swizzle_size(mode, "physicalSize", (IMP)hook_mode_physical, &orig_mode_physical);
        swizzle_long(mode, "width", (IMP)hook_mode_width, &orig_mode_width);
        swizzle_long(mode, "height", (IMP)hook_mode_height, &orig_mode_height);
    }
    if (config != NULL) {
        swizzle_size(config, "pixelSize", (IMP)hook_config_pixel, &orig_config_pixel);
        swizzle_size(config, "size", (IMP)hook_config_size, &orig_config_size);
        swizzle_size(config, "physicalSize", (IMP)hook_config_physical, &orig_config_physical);
    }
    if (display != NULL) {
        swizzle_size(display, "pixelSize", (IMP)hook_display_pixel, &orig_display_pixel);
        swizzle_size(display, "size", (IMP)hook_display_size, &orig_display_size);
    }
}

__attribute__((constructor)) static void screenfix_load(void)
{
    dlopen("/System/Library/PrivateFrameworks/FrontBoardServices.framework/FrontBoardServices",
        RTLD_NOW);
    dlopen("/System/Library/Frameworks/QuartzCore.framework/QuartzCore", RTLD_NOW);
    screenfix_patch();
}
