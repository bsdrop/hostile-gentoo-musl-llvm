/* A small guest smoke test for opt-in Landlock file-read confinement.
 * Build on the target with: cc -O2 -Wall -Wextra -o landlock-smoke landlock-smoke.c
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/landlock.h>
#include <stdio.h>
#include <sys/prctl.h>
#include <sys/syscall.h>
#include <unistd.h>

int main(void)
{
    struct landlock_ruleset_attr ruleset = {
        .handled_access_fs = LANDLOCK_ACCESS_FS_READ_FILE,
    };
    int file = open("/etc/passwd", O_RDONLY);
    if (file < 0) {
        perror("baseline open");
        return 1;
    }
    close(file);

    int rule_fd = syscall(__NR_landlock_create_ruleset, &ruleset,
                          sizeof(ruleset), 0);
    if (rule_fd < 0) {
        perror("landlock_create_ruleset");
        return 1;
    }
    if (prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) < 0 ||
        syscall(__NR_landlock_restrict_self, rule_fd, 0) < 0) {
        perror("landlock_restrict_self");
        close(rule_fd);
        return 1;
    }
    close(rule_fd);
    file = open("/etc/passwd", O_RDONLY);
    if (file >= 0) {
        close(file);
        fputs("Landlock allowed a file read after an empty read ruleset\n", stderr);
        return 1;
    }
    if (errno != EACCES) {
        perror("unexpected Landlock open result");
        return 1;
    }
    puts("Landlock denied the file read after restrict_self");
    return 0;
}
