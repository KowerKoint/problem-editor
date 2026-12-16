// pe の実行ヘルパ。対象のプロセスを fork + exec し、時間・メモリを測って結果をファイルに書く。
//
// Python から直接 fork すると Python 自身のメモリが最大 RSS に混ざるので、小さなこのプロセスを挟む。
//
// usage: runner <result-file> <wall-limit-sec> <cpu-limit-sec> <memory-valve-kib> -- cmd args...
#include <cerrno>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <sys/resource.h>
#include <sys/time.h>
#include <sys/wait.h>
#include <unistd.h>

static double now() {
    timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec + ts.tv_nsec * 1e-9;
}

static long rss_kib(pid_t pid) {
    char path[64];
    snprintf(path, sizeof path, "/proc/%d/status", (int)pid);
    FILE* f = fopen(path, "r");
    if (!f) return 0;
    char line[256];
    long v = 0;
    while (fgets(line, sizeof line, f)) {
        if (strncmp(line, "VmRSS:", 6) == 0) {
            v = atol(line + 6);
            break;
        }
    }
    fclose(f);
    return v;
}

int main(int argc, char* argv[]) {
    if (argc < 7 || strcmp(argv[5], "--") != 0) {
        fprintf(stderr, "usage: runner <result-file> <wall> <cpu> <valve-kib> -- cmd...\n");
        return 2;
    }
    const char* result_path = argv[1];
    double wall_limit = atof(argv[2]);
    long cpu_limit = atol(argv[3]);
    long valve = atol(argv[4]);
    char** cmd = argv + 6;

    double start = now();
    pid_t pid = fork();
    if (pid < 0) {
        perror("fork");
        return 2;
    }
    if (pid == 0) {
        rlimit rl;
        if (getrlimit(RLIMIT_STACK, &rl) == 0) {
            rl.rlim_cur = rl.rlim_max;
            setrlimit(RLIMIT_STACK, &rl);
        }
        rl.rlim_cur = cpu_limit;
        rl.rlim_max = cpu_limit + 1;
        setrlimit(RLIMIT_CPU, &rl);
        rl.rlim_cur = rl.rlim_max = 0;
        setrlimit(RLIMIT_CORE, &rl);
        execvp(cmd[0], cmd);
        fprintf(stderr, "runner: exec %s: %s\n", cmd[0], strerror(errno));
        _exit(127);
    }

    const char* killed = nullptr;
    int status = 0;
    rusage ru;
    memset(&ru, 0, sizeof ru);
    for (;;) {
        pid_t r = wait4(pid, &status, WNOHANG, &ru);
        if (r == pid) break;
        if (r < 0 && errno != EINTR) {
            perror("wait4");
            return 2;
        }
        if (!killed) {
            if (now() - start > wall_limit) {
                killed = "time";
                kill(pid, SIGKILL);
            } else if (valve > 0 && rss_kib(pid) > valve) {
                killed = "memory";
                kill(pid, SIGKILL);
            }
        }
        usleep(2000);
    }
    double wall = now() - start;

    FILE* out = fopen(result_path, "w");
    if (!out) {
        perror("result");
        return 2;
    }
    int exit_code = WIFEXITED(status) ? WEXITSTATUS(status) : -1;
    int sig = WIFSIGNALED(status) ? WTERMSIG(status) : 0;
    double cpu = ru.ru_utime.tv_sec + ru.ru_utime.tv_usec * 1e-6 + ru.ru_stime.tv_sec + ru.ru_stime.tv_usec * 1e-6;
    fprintf(out, "{\"exit\": %d, \"signal\": %d, \"cpu\": %.6f, \"wall\": %.6f, \"maxrss_kib\": %ld, \"killed\": %s%s%s}\n",
            exit_code, sig, cpu, wall, (long)ru.ru_maxrss, killed ? "\"" : "", killed ? killed : "null", killed ? "\"" : "");
    fclose(out);
    return 0;
}
