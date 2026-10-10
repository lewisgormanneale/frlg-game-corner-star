// A small mGBA (libmgba) runner for testing the card: it boots a ROM with a
// save and plays a list of commands read from stdin, one per line:
//
//   wait N             run N frames with no keys held
//   hold KEYS N        hold KEYS (A, B, START, SELECT, UP, DOWN, LEFT, RIGHT,
//                      L, R, joined with +) for N frames
//   tap KEYS           hold KEYS for 6 frames, then wait 24
//   reset              reset the GBA (the cartridge keeps its save)
//   shot FILE          write the screen as a PPM
//   peek16 ADDR        print the u16 at ADDR
//   peek32 ADDR        print the u32 at ADDR
//   peekptr16 PTR OFF  print the u16 at *(u32 *)PTR + OFF
//
//   cc -O2 -o harness harness.c -lmgba
//   ./harness rom.gba game.sav < commands.txt

#include <mgba/core/core.h>
#include <mgba/core/log.h>
#include <mgba-util/vfs.h>

#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static const char *const KEY_NAMES[] = {
    "A", "B", "SELECT", "START", "RIGHT", "LEFT", "UP", "DOWN", "R", "L",
};

static uint32_t parse_keys(const char *text) {
    uint32_t keys = 0;
    char buffer[128];
    snprintf(buffer, sizeof(buffer), "%s", text);
    for (char *name = strtok(buffer, "+"); name; name = strtok(NULL, "+")) {
        size_t i;
        for (i = 0; i < sizeof(KEY_NAMES) / sizeof(*KEY_NAMES); i++) {
            if (!strcmp(name, KEY_NAMES[i])) {
                keys |= 1u << i;
                break;
            }
        }
        if (i == sizeof(KEY_NAMES) / sizeof(*KEY_NAMES)) {
            fprintf(stderr, "unknown key %s\n", name);
            exit(2);
        }
    }
    return keys;
}

static void run(struct mCore *core, uint32_t keys, unsigned frames) {
    core->setKeys(core, keys);
    for (unsigned i = 0; i < frames; i++) {
        core->runFrame(core);
    }
    core->setKeys(core, 0);
}

static void shot(const color_t *video, unsigned width, unsigned height, const char *path) {
    FILE *f = fopen(path, "wb");
    if (!f) {
        perror(path);
        exit(1);
    }
    fprintf(f, "P6\n%u %u\n255\n", width, height);
    for (unsigned i = 0; i < width * height; i++) {
        uint32_t c = video[i];
        unsigned char rgb[3] = { c & 0xFF, (c >> 8) & 0xFF, (c >> 16) & 0xFF };
        fwrite(rgb, 1, 3, f);
    }
    fclose(f);
}

static void quiet(struct mLogger *logger, int category, enum mLogLevel level, const char *format,
                  va_list args) {
    (void) logger, (void) category, (void) level, (void) format, (void) args;
}

int main(int argc, char **argv) {
    static struct mLogger logger = { .log = quiet };
    mLogSetDefaultLogger(&logger);
    if (argc != 3) {
        fprintf(stderr, "usage: %s ROM SAVE < commands\n", argv[0]);
        return 2;
    }
    struct mCore *core = mCoreFind(argv[1]);
    if (!core || !core->init(core)) {
        fprintf(stderr, "can't start a core for %s\n", argv[1]);
        return 1;
    }
    mCoreInitConfig(core, NULL);

    unsigned width, height;
    core->desiredVideoDimensions(core, &width, &height);
    color_t *video = calloc(width * height, sizeof(color_t));
    core->setVideoBuffer(core, video, width);

    if (!mCoreLoadFile(core, argv[1])) {
        fprintf(stderr, "can't load %s\n", argv[1]);
        return 1;
    }
    struct VFile *save = VFileOpen(argv[2], O_RDWR);
    if (!save || !core->loadSave(core, save)) {
        fprintf(stderr, "can't load the save %s\n", argv[2]);
        return 1;
    }
    core->reset(core);

    char line[256];
    while (fgets(line, sizeof(line), stdin)) {
        char command[32], a[128], b[128];
        int n = sscanf(line, "%31s %127s %127s", command, a, b);
        if (n <= 0 || command[0] == '#') {
            continue;
        }
        if (!strcmp(command, "wait") && n == 2) {
            run(core, 0, strtoul(a, NULL, 0));
        } else if (!strcmp(command, "hold") && n == 3) {
            run(core, parse_keys(a), strtoul(b, NULL, 0));
        } else if (!strcmp(command, "tap") && n == 2) {
            run(core, parse_keys(a), 6);
            run(core, 0, 24);
        } else if (!strcmp(command, "reset") && n == 1) {
            core->reset(core);
        } else if (!strcmp(command, "shot") && n == 2) {
            shot(video, width, height, a);
        } else if (!strcmp(command, "peek16") && n == 2) {
            uint32_t addr = strtoul(a, NULL, 0);
            printf("peek16 0x%08x = %u\n", addr, core->busRead16(core, addr));
        } else if (!strcmp(command, "peek32") && n == 2) {
            uint32_t addr = strtoul(a, NULL, 0);
            printf("peek32 0x%08x = 0x%08x\n", addr, core->busRead32(core, addr));
        } else if (!strcmp(command, "peekptr16") && n == 3) {
            uint32_t base = core->busRead32(core, strtoul(a, NULL, 0));
            uint32_t addr = base + strtoul(b, NULL, 0);
            printf("peekptr16 0x%08x = %u\n", addr, core->busRead16(core, addr));
        } else {
            fprintf(stderr, "bad command: %s", line);
            return 2;
        }
        fflush(stdout);
    }
    core->deinit(core);
    free(video);
    return 0;
}
