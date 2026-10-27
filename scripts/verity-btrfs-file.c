// SPDX-License-Identifier: MIT
// Minimal fs-verity ioctl wrapper for a disposable Btrfs stream image.
// Build: cc -O2 -Wall -Wextra -Werror -o verity-btrfs-file scripts/verity-btrfs-file.c
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/fsverity.h>
#include <linux/magic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/vfs.h>
#include <unistd.h>

static void fail(const char *what) {
    fprintf(stderr, "verity-btrfs-file: %s: %s\n", what, strerror(errno));
    exit(1);
}

int main(int argc, char **argv) {
    if (argc != 3 || (strcmp(argv[1], "enable") && strcmp(argv[1], "measure"))) {
        fprintf(stderr, "Usage: %s enable|measure REGULAR_BTRFS_FILE\n", argv[0]);
        return 2;
    }
    const int fd = open(argv[2], O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
    if (fd < 0) fail("open");
    struct stat st;
    struct statfs fs;
    if (fstat(fd, &st) || fstatfs(fd, &fs)) fail("stat");
    if (!S_ISREG(st.st_mode) || st.st_nlink != 1 || st.st_uid != geteuid() ||
        fs.f_type != BTRFS_SUPER_MAGIC) {
        fprintf(stderr, "verity-btrfs-file: require an owned, singly linked Btrfs regular file\n");
        close(fd);
        return 1;
    }
    if (!strcmp(argv[1], "enable")) {
        struct fsverity_enable_arg arg = {
            .version = 1,
            .hash_algorithm = FS_VERITY_HASH_ALG_SHA256,
            .block_size = 4096,
        };
        if (ioctl(fd, FS_IOC_ENABLE_VERITY, &arg)) fail("FS_IOC_ENABLE_VERITY");
        printf("Enabled SHA-256 fs-verity on %s\n", argv[2]);
    } else {
        const size_t capacity = 64;
        struct fsverity_digest *digest = calloc(1, sizeof(*digest) + capacity);
        if (!digest) fail("calloc");
        digest->digest_size = capacity;
        if (ioctl(fd, FS_IOC_MEASURE_VERITY, digest)) fail("FS_IOC_MEASURE_VERITY");
        if (digest->digest_algorithm != FS_VERITY_HASH_ALG_SHA256 ||
            digest->digest_size != 32) {
            fprintf(stderr, "verity-btrfs-file: unexpected fs-verity digest format\n");
            free(digest);
            close(fd);
            return 1;
        }
        for (size_t i = 0; i < digest->digest_size; ++i) printf("%02x", digest->digest[i]);
        putchar('\n');
        free(digest);
    }
    if (close(fd)) fail("close");
    return 0;
}
