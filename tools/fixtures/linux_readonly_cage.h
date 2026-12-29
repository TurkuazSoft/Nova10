/* Dosya Yolu: REPO_ROOT/tools/fixtures/linux_readonly_cage.h
 * Amac: Linux fixed guest defense-in-depth QA only; no product authority.
 * Modul: Native C test | BURAK DEV STANDARD
 */
#ifndef NOVA10_QA_LINUX_CAGE_HEADER
#define NOVA10_QA_LINUX_CAGE_HEADER

#include <errno.h>
#include <fcntl.h>
#include <linux/audit.h>
#include <linux/capability.h>
#include <linux/filter.h>
#include <linux/landlock.h>
#include <linux/seccomp.h>
#include <pthread.h>
#include <sched.h>
#include <stddef.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <sys/socket.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <unistd.h>

#define QA_DENY(nr) BPF_JUMP(BPF_JMP|BPF_JEQ|BPF_K,(nr),0,1), BPF_STMT(BPF_RET|BPF_K, SECCOMP_RET_ERRNO | EPERM)
#define QA_THREAD_FLAGS (CLONE_VM|CLONE_FS|CLONE_FILES|CLONE_SIGHAND|CLONE_THREAD|CLONE_SYSVSEM|CLONE_SETTLS|CLONE_PARENT_SETTID|CLONE_CHILD_CLEARTID|CLONE_CHILD_SETTID)
#define QA_REQUIRED_THREAD (CLONE_THREAD|CLONE_VM|CLONE_SIGHAND)
/* This is a measured deny layer, NOT a complete syscall allowlist.
 * It specifically blocks socket IO, process/exec creation, io_uring.
 * libc pthread clone3 fallback uses inspectable legacy clone flags.
 * TSYNC covers existing threads; new permitted threads inherit it. */
static struct sock_filter qa_outer_filter[] = {
    BPF_STMT(BPF_LD|BPF_W|BPF_ABS, offsetof(struct seccomp_data,arch)),
    BPF_JUMP(BPF_JMP|BPF_JEQ|BPF_K,AUDIT_ARCH_X86_64,1,0),
    BPF_STMT(BPF_RET|BPF_K,SECCOMP_RET_KILL_PROCESS),
    BPF_STMT(BPF_LD|BPF_W|BPF_ABS,offsetof(struct seccomp_data,nr)),
    BPF_JUMP(BPF_JMP|BPF_JGE|BPF_K,0x40000000,0,1),
    BPF_STMT(BPF_RET|BPF_K,SECCOMP_RET_KILL_PROCESS),
    QA_DENY(SYS_socket), QA_DENY(SYS_socketpair), QA_DENY(SYS_connect),
    QA_DENY(SYS_bind), QA_DENY(SYS_listen), QA_DENY(SYS_accept), QA_DENY(SYS_accept4),
    QA_DENY(SYS_sendto), QA_DENY(SYS_sendmsg), QA_DENY(SYS_sendmmsg),
    QA_DENY(SYS_recvfrom), QA_DENY(SYS_recvmsg), QA_DENY(SYS_recvmmsg),
    QA_DENY(SYS_fork), QA_DENY(SYS_vfork),
    BPF_JUMP(BPF_JMP|BPF_JEQ|BPF_K,SYS_clone3,0,1),
    BPF_STMT(BPF_RET|BPF_K,SECCOMP_RET_ERRNO|ENOSYS),
    BPF_JUMP(BPF_JMP|BPF_JEQ|BPF_K,SYS_clone,0,12),
    BPF_STMT(BPF_LD|BPF_W|BPF_ABS,offsetof(struct seccomp_data,args[0])+4),
    BPF_JUMP(BPF_JMP|BPF_JEQ|BPF_K,0,1,0),
    BPF_STMT(BPF_RET|BPF_K,SECCOMP_RET_ERRNO|EPERM),
    BPF_STMT(BPF_LD|BPF_W|BPF_ABS,offsetof(struct seccomp_data,args[0])),
    BPF_STMT(BPF_ALU|BPF_AND|BPF_K,~QA_THREAD_FLAGS),
    BPF_JUMP(BPF_JMP|BPF_JEQ|BPF_K,0,1,0),
    BPF_STMT(BPF_RET|BPF_K,SECCOMP_RET_ERRNO|EPERM),
    BPF_STMT(BPF_LD|BPF_W|BPF_ABS,offsetof(struct seccomp_data,args[0])),
    BPF_STMT(BPF_ALU|BPF_AND|BPF_K,QA_REQUIRED_THREAD),
    BPF_JUMP(BPF_JMP|BPF_JEQ|BPF_K,QA_REQUIRED_THREAD,1,0),
    BPF_STMT(BPF_RET|BPF_K,SECCOMP_RET_ERRNO|EPERM),
    BPF_STMT(BPF_RET|BPF_K,SECCOMP_RET_ALLOW),
    QA_DENY(SYS_execve), QA_DENY(SYS_execveat),
    QA_DENY(SYS_io_uring_setup), QA_DENY(SYS_io_uring_enter), QA_DENY(SYS_io_uring_register),
    BPF_STMT(BPF_RET|BPF_K,SECCOMP_RET_ALLOW)
};

static void qa_outer_before_engine(int sentinel_fd) {
    /* All native positive control reads are only synthetic files. */
    errno = 0;
    Q(fcntl(sentinel_fd, F_GETFD) == -1 && errno == EBADF, "CAGE_QA_HANDLE_INHERITANCE");
    Q(geteuid() != 0, "CAGE_QA_ROOT_REFUSED");
    const char *sentinel=getenv("NOVA10_WASI_QA_SYNTHETIC");
    Q(sentinel && !strcmp(sentinel,"must-not-be-inherited") && !getenv("LD_PRELOAD"),
      "CAGE_QA_ENV_ALLOWLIST");
    struct __user_cap_header_struct cap_header = {_LINUX_CAPABILITY_VERSION_3, 0};
    struct __user_cap_data_struct caps[2] = {{0,0,0},{0,0,0}};
    Q(syscall(SYS_capget, &cap_header, caps) == 0 &&
      !(caps[0].effective|caps[0].permitted|caps[0].inheritable|
        caps[1].effective|caps[1].permitted|caps[1].inheritable), "CAGE_QA_ACTIVE_CAPS");
    Q(prctl(PR_SET_NO_NEW_PRIVS,1,0,0,0) == 0 &&
      prctl(PR_GET_NO_NEW_PRIVS,0,0,0,0) == 1,"CAGE_QA_NNP");
    Q(prctl(PR_SET_DUMPABLE,0,0,0,0) == 0,"CAGE_QA_DUMPABLE");
    struct rlimit zero = {0,0}, cpu = {20,20};
    /* RLIMIT_FSIZE=0 blocks the trusted JIT's anonymous file backing
     * (observed SIGXFSZ). Disk quota is separate and NOT_RUN, not claimed. */
    Q(setrlimit(RLIMIT_CORE,&zero) == 0 && setrlimit(RLIMIT_CPU,&cpu) == 0,
      "CAGE_QA_NATIVE_LIMITS");
#ifdef NOVA10_QA_LINUX_LANDLOCK
    /* Require ABI 4+ for explicit TCP boundary. Known filesystem actions:
     * ABI3 includes TRUNCATE, ABI5 adds IOCTL_DEV; no metadata isolation claim. */
    long abi = syscall(SYS_landlock_create_ruleset,NULL,0,LANDLOCK_CREATE_RULESET_VERSION);
    Q(abi >= 4, "CAGE_QA_LANDLOCK_ABI");
    int outside = open("fixture/outside.txt",O_RDONLY|O_CLOEXEC);
    Q(outside >= 0, "CAGE_QA_HOST_FILE_POSITIVE");
    Q(close(outside) == 0, "CAGE_QA_HOST_FILE_CLOSE");
    struct { uint64_t fs; uint64_t net; } attr = {
       (UINT64_C(1)<<15)-1, UINT64_C(3)
    };
    if (abi >= 5) attr.fs |= UINT64_C(1)<<15;
    int ruleset = (int)syscall(SYS_landlock_create_ruleset,&attr,sizeof(attr),0);
    Q(ruleset >= 0,"CAGE_QA_LANDLOCK_RULESET");
    const char *roots[] = {"fixture/runtime","fixture/input"};
    for (size_t i = 0; i < sizeof(roots)/sizeof(roots[0]); ++i) {
        int fd = open(roots[i],O_PATH|O_DIRECTORY|O_CLOEXEC);
        Q(fd>=0,"CAGE_QA_LANDLOCK_ROOT");
        struct landlock_path_beneath_attr rule = {
            .allowed_access = LANDLOCK_ACCESS_FS_READ_FILE|LANDLOCK_ACCESS_FS_READ_DIR,
            .parent_fd = fd
        };
        Q(syscall(SYS_landlock_add_rule,ruleset,LANDLOCK_RULE_PATH_BENEATH,&rule,0)==0,
          "CAGE_QA_LANDLOCK_RULE");
        Q(close(fd)==0,"CAGE_QA_LANDLOCK_ROOT_CLOSE");
    }
    Q(syscall(SYS_landlock_restrict_self,ruleset,0)==0,"CAGE_QA_LANDLOCK_RESTRICT");
    Q(close(ruleset)==0,"CAGE_QA_LANDLOCK_CLOSE");
    int inside=open("fixture/input/source.py",O_RDONLY|O_CLOEXEC);
    Q(inside>=0,"CAGE_QA_LANDLOCK_READ_POSITIVE");
    Q(close(inside)==0,"CAGE_QA_LANDLOCK_READ_CLOSE");
    errno=0;outside=open("fixture/outside.txt",O_RDONLY|O_CLOEXEC);
    if(outside>=0){close(outside);exit(93);}
    Q(errno==EACCES,"CAGE_QA_LANDLOCK_OUTSIDE_DENIED");
    errno=0;inside=open("fixture/input/source.py",O_WRONLY|O_CLOEXEC);
    if(inside>=0){close(inside);exit(94);}
    Q(errno==EACCES,"CAGE_QA_LANDLOCK_WRITE_DENIED");
    printf("OUTER_LANDLOCK_FIXED_PASS ABI=%ld\n",abi);
#endif
}

static void *qa_thread_positive(void *unused) {
    (void)unused;
    errno=0;
    int s=socket(AF_INET,SOCK_STREAM,0);
    if(s>=0){close(s);return (void*)1;}
    return errno==EPERM ? NULL : (void*)1;
}

static void qa_outer_before_guest(void) {
    int s=socket(AF_INET,SOCK_STREAM,0);
    Q(s>=0,"CAGE_QA_SOCKET_POSITIVE");
    Q(close(s)==0,"CAGE_QA_SOCKET_CLOSE");
    struct sock_fprog program = {
        .len=(unsigned short)(sizeof(qa_outer_filter)/sizeof(qa_outer_filter[0])),
        .filter=qa_outer_filter
    };
    Q(syscall(SYS_seccomp,SECCOMP_SET_MODE_FILTER,SECCOMP_FILTER_FLAG_TSYNC,&program)==0,
      "CAGE_QA_SECCOMP");
    errno=0; s=socket(AF_INET,SOCK_STREAM,0);
    if(s>=0){close(s);exit(91);}
    Q(errno==EPERM,"CAGE_QA_SOCKET_DENIED");
    errno=0; pid_t pid=fork();
    if(pid==0)_exit(99);
    if(pid>0){waitpid(pid,NULL,0);exit(92);}
    Q(errno==EPERM,"CAGE_QA_DESCENDANT_DENIED");
    char *args[]={(char*)"/bin/true",NULL}; char *env[]={NULL};
    errno=0;execve("/bin/true",args,env);
    Q(errno==EPERM,"CAGE_QA_EXEC_DENIED");
    pthread_t thread;
    Q(pthread_create(&thread,NULL,qa_thread_positive,NULL)==0,"CAGE_QA_THREAD_POSITIVE");
    void *result=(void*)1;
    Q(pthread_join(thread,&result)==0 && result==NULL,"CAGE_QA_THREAD_INHERITED_DENIAL");
    printf("OUTER_SECCOMP_FIXED_PASS\n");
}

#endif
