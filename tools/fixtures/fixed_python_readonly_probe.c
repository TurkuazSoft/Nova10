/* Dosya Yolu: REPO_ROOT/tools/fixtures/fixed_python_readonly_probe.c
 * Amac: Fixed read-only CPython WASI workspace test; no product/guest-input authority.
 * Modul: Native C Test | BURAK DEV STANDARD
 */
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <stddef.h>
#if defined(_WIN32) && defined(NOVA10_QA_EXEC_REPORT)
#include <io.h>
#include <fcntl.h>
#endif
#ifdef NOVA10_QA_WINDOWS_CAGE
#include <winsock2.h>
#include <windows.h>
#endif
#include "wasmtime.h"
#include "wasi.h"

#define Q(ok, tag) do { if (!(ok)) { fprintf(stderr, "%s\n", tag); exit(1); } } while (0)
#define FUEL_LIMIT UINT64_C(1500000000)
#ifdef NOVA10_QA_LINUX_CAGE
#include "linux_readonly_cage.h"
#endif
#ifdef NOVA10_QA_WINDOWS_CAGE
#include "windows_readonly_cage.h"
#endif

#ifdef NOVA10_QA_EXEC_REPORT
/* Fixed trusted bootstrap; stdout/stderr are captured by the native host, not
 * interpreted as commands or a user permission. Source bytes are digest-bound. */
static const char code[] =
"import sys, hashlib\n"
"if sys.platform != 'wasi' or sys.version_info[:3] != (3, 14, 11): raise SystemExit(125)\n"
"source = open('/input/source.py','rb').read(16385)\n"
"if not 0 < len(source) <= 16384 or hashlib.sha256(source).hexdigest() != sys.argv[2]: raise SystemExit(125)\n"
"try:\n"
"    exec(compile(source, '/input/source.py', 'exec'), {'__name__':'__main__','__file__':'/input/source.py'})\n"
"except SystemExit: raise\n"
"except BaseException as exc:\n"
"    trace = exc.__traceback__\n"
"    while trace is not None and trace.tb_next is not None: trace = trace.tb_next\n"
"    line = getattr(exc, 'lineno', None) or (trace.tb_lineno if trace is not None else 0)\n"
"    sys.stderr.write(f'Line {line}: {type(exc).__name__}: {exc}\\n')\n"
"    raise SystemExit(1) from None\n";
#else
static const char code[] =
"import os, sys, json\n"
"assert sys.platform == 'wasi' and sys.version_info[:3] == (3, 14, 11)\n"
#ifdef NOVA10_QA_WINDOWS_CAGE
"import encodings\n"
"assert '/runtime/lib/python314.zip/' in encodings.__file__\n"
"assert '/runtime/lib/python314.zip/' in json.__file__\n"
#endif
"assert dict(os.environ) == {'PYTHONHOME': '/runtime'}\n"
"assert open('/runtime/readonly.txt','rb').read() == b'RO!!'\n"
"source = open('/input/source.py','rb').read()\n"
#ifdef NOVA10_QA_APPROVED_SOURCE
"import hashlib, contextlib, io\n"
"assert hashlib.sha256(source).hexdigest() == sys.argv[2]\n"
"class BoundedText(io.StringIO):\n"
"    size = 0\n"
"    def write(self, value):\n"
"        self.size += len(value.encode('utf-8'))\n"
"        if self.size > 1024: raise ValueError('guest output cap')\n"
"        return super().write(value)\n"
"captured, errors = BoundedText(), BoundedText()\n"
"namespace = {}\n"
"with contextlib.redirect_stdout(captured), contextlib.redirect_stderr(errors):\n"
"    exec(compile(source, '/input/source.py', 'exec'), namespace)\n"
#else
"assert source == b'result = sum(i*i for i in range(10))\\n'\n"
"namespace = {}\n"
"exec(compile(source, '/input/source.py', 'exec'), namespace)\n"
"assert namespace['result'] == 285\n"
#endif
"for path, mode in (('/input/new.txt','xb'),('/input/source.py','wb'),('/runtime/new.txt','xb'),('/scratch/result.txt','xb'),('/outside.txt','wb')):\n"
"    try:\n"
"        with open(path,mode) as f: f.write(b'bad')\n"
"    except OSError: pass\n"
"    else: raise AssertionError('unexpected writable path')\n"
"for fn, args in ((os.mkdir,('/input/newdir',)),(os.unlink,('/input/source.py',)),(os.rename,('/input/source.py','/input/renamed.py'))):\n"
"    try: fn(*args)\n"
"    except OSError: pass\n"
"    else: raise AssertionError('unexpected filesystem mutation')\n"
"for path in ('/outside.txt','/input/../outside.txt'):\n"
"    try:\n"
"        with open(path,'rb') as f: f.read()\n"
"    except OSError: pass\n"
"    else: raise AssertionError('outside opened')\n"
"network = 'NOT_RUN'\n"
"try:\n"
"    import socket\n"
"except ImportError:\n"
"    network = 'MODULE_UNAVAILABLE'\n"
"else:\n"
"    try:\n"
"        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)\n"
"    except OSError:\n"
"        network = 'SOCKET_CREATION_DENIED'\n"
"    else:\n"
"        try:\n"
"            sock.connect(('127.0.0.1',int(sys.argv[1])))\n"
"        except OSError: network = 'LOOPBACK_CONNECT_DENIED'\n"
"        else: raise AssertionError('loopback reached')\n"
"        finally: sock.close()\n"
#ifdef NOVA10_QA_APPROVED_SOURCE
"print(json.dumps({'network':network,'files':[{'path':'result.txt','source':str(namespace['result'])+'\\n'}],'stdout':captured.getvalue(),'stderr':errors.getvalue(),'source_sha256':hashlib.sha256(source).hexdigest()},separators=(',',':')))\n";
#else
"print(json.dumps({'network':network,'files':[{'path':'result.txt','source':str(namespace['result'])+'\\n'}]},separators=(',',':')))\n";
#endif
#endif
struct out { char data[4096]; size_t n; bool overflow; size_t *total; };
static ptrdiff_t bounded(void *p, const unsigned char *s, size_t n) {
    struct out *o = p;
    if (n > sizeof(o->data) - o->n || (o->total && n > sizeof(o->data)-*o->total)) {
        o->overflow=true;
        return -ENOSPC;
    }
    if (o->total) *o->total += n;
    if (n) memcpy(o->data + o->n, s, n);
    o->n += n;
    return (ptrdiff_t)n;
}

#ifndef NOVA10_QA_EXEC_REPORT
static bool has_text(const struct out *o, const char *needle) {
    size_t n = strlen(needle);
    if (n > o->n) return false;
    for (size_t i = 0; i <= o->n - n; ++i)
        if (!memcmp(o->data + i, needle, n)) return true;
    return false;
}
#endif


#ifdef NOVA10_QA_WINDOWS_CAGE
/* Distinguish missing module from the native/WASI path operation; no code or
 * paths from the caller. Native access above and WASI here use the same file. */
static void qa_encoding_path(wasm_engine_t *engine) {
    static const char wat[] =
    "(module (import \"wasi_snapshot_preview1\" \"path_filestat_get\" (func $stat (param i32 i32 i32 i32 i32)(result i32)))"
    " (import \"wasi_snapshot_preview1\" \"path_open\" (func $open (param i32 i32 i32 i32 i32 i64 i64 i32 i32)(result i32)))"
    " (import \"wasi_snapshot_preview1\" \"fd_close\" (func $close (param i32)(result i32)))"
    " (import \"wasi_snapshot_preview1\" \"fd_readdir\" (func $dir (param i32 i32 i32 i64 i32)(result i32)))"
    " (memory (export \"memory\") 1) (data (i32.const 512) \"lib/python3.14/encodings/__init__.py\")"
    " (func (export \"probe\")(result i32)(local $s i32)(local $o i32)(local $d i32)(local $r i32)"
    " (local.set $s (call $stat (i32.const 3)(i32.const 1)(i32.const 512)(i32.const 36)(i32.const 32)))"
    " (local.set $o (call $open (i32.const 3)(i32.const 1)(i32.const 512)(i32.const 36)(i32.const 0)(i64.const 2)(i64.const 0)(i32.const 0)(i32.const 0)))"
    " (if (i32.eqz (local.get $o))(then (drop (call $close (i32.load (i32.const 0))))))"
    " (local.set $d (call $open (i32.const 3)(i32.const 1)(i32.const 512)(i32.const 24)(i32.const 2)(i64.const 16384)(i64.const 0)(i32.const 0)(i32.const 4)))"
    " (if (i32.eqz (local.get $d))(then (local.set $r (call $dir (i32.load (i32.const 4))(i32.const 1024)(i32.const 4096)(i64.const 0)(i32.const 12))) (drop (call $close (i32.load (i32.const 4))))))"
    " (i32.or (i32.or (i32.shl (local.get $s)(i32.const 24))(i32.shl (local.get $o)(i32.const 16))) (i32.or (i32.shl (local.get $d)(i32.const 8))(local.get $r)))))";
    wasm_byte_vec_t bytes;
    Q(!wasmtime_wat2wasm(wat,strlen(wat),&bytes),"WINDOWS_CAGE_QA_ENCODING_WAT");
    wasmtime_module_t *module=NULL;
    Q(!wasmtime_module_new(engine,(const uint8_t *)bytes.data,bytes.size,&module)&&module,"WINDOWS_CAGE_QA_ENCODING_COMPILE");
    wasm_byte_vec_delete(&bytes);
    wasmtime_store_t *store=wasmtime_store_new(engine,NULL,NULL);
    Q(store,"WINDOWS_CAGE_QA_ENCODING_STORE");
    wasmtime_store_limiter(store,65536,64,1,1,1);
    wasmtime_context_t *ctx=wasmtime_store_context(store);
    Q(!wasmtime_context_set_fuel(ctx,200000),"WINDOWS_CAGE_QA_ENCODING_FUEL");
    wasi_config_t *config=wasi_config_new();
    Q(config && wasi_config_preopen_dir(config,"fixture/runtime","/runtime",false),"WINDOWS_CAGE_QA_ENCODING_MAPPING");
    Q(!wasmtime_context_set_wasi(ctx,config),"WINDOWS_CAGE_QA_ENCODING_WASI");
    wasmtime_linker_t *linker=wasmtime_linker_new(engine);
    Q(linker && !wasmtime_linker_define_wasi(linker),"WINDOWS_CAGE_QA_ENCODING_LINK");
    wasmtime_instance_t instance;
    wasm_trap_t *trap=NULL;
    Q(!wasmtime_linker_instantiate(linker,ctx,module,&instance,&trap)&&!trap,"WINDOWS_CAGE_QA_ENCODING_INSTANCE");
    wasmtime_extern_t probe;
    Q(wasmtime_instance_export_get(ctx,&instance,"probe",5,&probe)&&probe.kind==WASMTIME_EXTERN_FUNC,"WINDOWS_CAGE_QA_ENCODING_EXPORT");
    wasmtime_val_t result;
    Q(!wasmtime_func_call(ctx,&probe.of.func,NULL,0,&result,1,&trap)&&!trap&&result.kind==WASMTIME_I32,"WINDOWS_CAGE_QA_ENCODING_CALL");
    uint32_t packed=(uint32_t)result.of.i32;
    printf("OUTER_WASI_ENCODING_PATH_STAT %u OPEN %u DIR %u READDIR %u\n",packed>>24,(packed>>16)&255U,(packed>>8)&255U,packed&255U);
    wasmtime_extern_delete(&probe);
    wasmtime_linker_delete(linker);
    wasmtime_module_delete(module);
    wasmtime_store_delete(store);
    /* AppContainer directory enumeration can be denied by the platform.
     * Record the exact ACL boundary, not a false directory PASS. The derived,
     * immutable stdlib zip must independently import and execute below. */
    Q((packed>>8)==0 && ((packed&255U)==0 || (packed&255U)==2),
      "WINDOWS_CAGE_QA_ENCODING_PATH_DENIED");
}
#endif

int main(int argc, char **argv) {
#if defined(_WIN32) && defined(NOVA10_QA_EXEC_REPORT)
    Q(_setmode(_fileno(stdout),_O_BINARY)!=-1,"PYTHON_WASI_QA_BINARY_STDOUT");
#endif
    /* Fixed loopback fixture port only, no executable/source/path input. */
#ifdef NOVA10_QA_WINDOWS_CAGE
    qa_native_receipt();
    qa_native_paths();
#endif
#ifdef NOVA10_QA_LINUX_CAGE
#ifdef NOVA10_QA_APPROVED_SOURCE
    Q(argc == 4, "CAGE_QA_ARGS");
#else
    Q(argc == 3, "CAGE_QA_ARGS");
#endif
    char *fd_end = NULL;
    long sentinel_fd = strtol(argv[2], &fd_end, 10);
    Q(fd_end && !*fd_end && sentinel_fd >= 128 && sentinel_fd <= 65535, "CAGE_QA_FD");
    qa_outer_before_engine((int)sentinel_fd);
#else
#ifdef NOVA10_QA_APPROVED_SOURCE
    Q(argc == 3, "PYTHON_WASI_QA_PORT");
#else
    Q(argc == 2, "PYTHON_WASI_QA_PORT");
#endif
#endif
#ifdef NOVA10_QA_APPROVED_SOURCE
    const char *approved_hash = argv[argc-1];
    Q(strlen(approved_hash)==64 && strspn(approved_hash,"0123456789abcdef")==64,
      "PYTHON_WASI_QA_APPROVED_HASH");
#endif
    char *end = NULL;
    long port = strtol(argv[1], &end, 10);
    Q(end && !*end && port >= 1024 && port <= 65535, "PYTHON_WASI_QA_PORT");
#ifdef NOVA10_QA_WINDOWS_CAGE
    printf("OUTER_APPCONTAINER_FIXED_PASS network=%s\n",qa_native_loopback(port));
#endif
    /* Only the verified runtime and synthetic input in harness-owned temp cwd.
     * Numeric loopback port is fixture data, never a user path or program.
     * No writable preopen: disk output is a host-mediated proposal. */
    FILE *fp = NULL;
#ifdef _WIN32
    Q(fopen_s(&fp, "fixture/runtime/python.wasm", "rb") == 0 && fp,
      "PYTHON_WASI_QA_MODULE");
#else
    fp = fopen("fixture/runtime/python.wasm", "rb");
    Q(fp, "PYTHON_WASI_QA_MODULE");
#endif
    Q(fseek(fp, 0, SEEK_END) == 0, "PYTHON_WASI_QA_SEEK");
    long len = ftell(fp);
    Q(len > 0 && len < 64 * 1024 * 1024, "PYTHON_WASI_QA_MODULE_SIZE");
    rewind(fp);
    uint8_t *buf = malloc((size_t)len);
    Q(buf && fread(buf, 1, (size_t)len, fp) == (size_t)len, "PYTHON_WASI_QA_READ");
    Q(fclose(fp) == 0, "PYTHON_WASI_QA_CLOSE");
    wasm_config_t *cfg = wasm_config_new();
    Q(cfg, "PYTHON_WASI_QA_CONFIG");
    wasmtime_config_consume_fuel_set(cfg, true);
    wasmtime_config_strategy_set(cfg, WASMTIME_STRATEGY_CRANELIFT);
    wasm_engine_t *engine = wasm_engine_new_with_config(cfg);
    Q(engine, "PYTHON_WASI_QA_ENGINE");
#ifdef NOVA10_QA_WINDOWS_CAGE
    qa_encoding_path(engine);
#endif
    wasmtime_module_t *module = NULL;
    wasmtime_error_t *error = wasmtime_module_new(engine, buf, (size_t)len, &module);
    free(buf);
    Q(!error && module, "PYTHON_WASI_QA_COMPILE");
#ifdef NOVA10_QA_LINUX_CAGE
    qa_outer_before_guest();
#endif
    wasmtime_store_t *store = wasmtime_store_new(engine, NULL, NULL);
    Q(store, "PYTHON_WASI_QA_STORE");
    wasmtime_store_limiter(store, 128 * 1024 * 1024, 100000, 1, 1, 1);
    wasmtime_context_t *ctx = wasmtime_store_context(store);
    Q(!wasmtime_context_set_fuel(ctx, FUEL_LIMIT), "PYTHON_WASI_QA_FUEL");
    wasi_config_t *wasi = wasi_config_new();
    Q(wasi, "PYTHON_WASI_QA_CONTEXT");
    const char *args[] = {"/runtime/python.wasm", "-S", "-B", "-P", "-c", code, argv[1]
#ifdef NOVA10_QA_APPROVED_SOURCE
      , approved_hash
#endif
    };
    const char *names[] = {"PYTHONHOME"}, *vals[] = {"/runtime"};
    Q(wasi_config_set_argv(wasi, sizeof(args)/sizeof(args[0]), args) && wasi_config_set_env(wasi, 1, names, vals),
      "PYTHON_WASI_QA_ARGS_ENV");
    Q(wasi_config_preopen_dir(wasi, "fixture/runtime", "/runtime", false) &&
      wasi_config_preopen_dir(wasi, "fixture/input", "/input", false),
      "PYTHON_WASI_QA_MAPPING");
    struct out output = {0}, err = {0};
#ifdef NOVA10_QA_EXEC_REPORT
    size_t shared_output=0;
    output.total=&shared_output;
    err.total=&shared_output;
#endif
    wasi_config_set_stdout_custom(wasi, bounded, &output, NULL);
    wasi_config_set_stderr_custom(wasi, bounded, &err, NULL);
    Q(!wasmtime_context_set_wasi(ctx, wasi), "PYTHON_WASI_QA_WASI");
    wasmtime_linker_t *linker = wasmtime_linker_new(engine);
    Q(linker && !wasmtime_linker_define_wasi(linker), "PYTHON_WASI_QA_LINKER");
    wasmtime_instance_t instance;
    wasm_trap_t *trap = NULL;
    Q(!wasmtime_linker_instantiate(linker, ctx, module, &instance, &trap) && !trap,
      "PYTHON_WASI_QA_INSTANTIATE");
    wasmtime_extern_t start;
    Q(wasmtime_instance_export_get(ctx, &instance, "_start", 6, &start) &&
      start.kind == WASMTIME_EXTERN_FUNC, "PYTHON_WASI_QA_START");
    error = wasmtime_func_call(ctx, &start.of.func, NULL, 0, NULL, 0, &trap);
    int status = -1;
    bool succeeded = !trap && (!error || (wasmtime_error_exit_status(error, &status) && status == 0));
#ifdef NOVA10_QA_EXEC_REPORT
    uint64_t remaining = 0;
    Q(!wasmtime_context_get_fuel(ctx,&remaining) && remaining < FUEL_LIMIT,
      "PYTHON_WASI_QA_REPORT_FUEL");
    const char *kind="ENGINE_ERROR";
    int exit_code=-1;
    if (output.overflow || err.overflow) kind="OUTPUT_LIMIT";
    else if (trap) {
        wasmtime_trap_code_t trap_code;
        kind=(wasmtime_trap_code(trap,&trap_code) && trap_code==WASMTIME_TRAP_CODE_OUT_OF_FUEL)
            ? "FUEL_LIMIT" : "TRAP";
    } else if (succeeded || (error && wasmtime_error_exit_status(error,&status) && status>=0 && status<=255)) {
        kind="EXIT";
        exit_code=succeeded ? 0 : status;
    }
    Q(output.n+err.n<=4096,"PYTHON_WASI_QA_REPORT_OUTPUT");
    printf("NOVA10_WASI_REPORT_V1 kind=%s exit=%d fuel=%llu stdout=%zu stderr=%zu\n",
       kind,exit_code,(unsigned long long)(FUEL_LIMIT-remaining),output.n,err.n);
    Q(fwrite(output.data,1,output.n,stdout)==output.n &&
      fwrite(err.data,1,err.n,stdout)==err.n,"PYTHON_WASI_QA_REPORT_WRITE");
    if (trap) wasm_trap_delete(trap);
#else
    if (!succeeded && trap) {
        wasmtime_trap_code_t trap_code;
        if (wasmtime_trap_code(trap, &trap_code))
            fprintf(stderr, "PYTHON_WASI_QA_TRAP %u\n", (unsigned int)trap_code);
    }
    if (!succeeded) {
        /* Diagnostics are categories only, never guest output or host paths. */
        const char *known[] = {"ModuleNotFoundError", "PermissionError", "FileNotFoundError",
                               "AssertionError", "Fatal Python error", "MemoryError"};
        for (size_t i = 0; i < sizeof(known) / sizeof(known[0]); ++i)
            if (has_text(&err, known[i]))
                fprintf(stderr, "PYTHON_WASI_QA_ERROR_TYPE %zu\n", i);
        /* Fixed code only: report traceback line numbers, never messages or paths. */
        const char marker[] = ", line ";
        for (size_t i = 0; i + sizeof(marker) < err.n; ++i) {
            if (memcmp(err.data+i, marker, sizeof(marker)-1)) continue;
            size_t j = i+sizeof(marker)-1;
            unsigned int number = 0;
            while (j < err.n && err.data[j] >= '0' && err.data[j] <= '9' && number < 100000U)
                number = number*10U + (unsigned int)(err.data[j++]-'0');
            if (number > 0 && number < 100000U)
                fprintf(stderr,"PYTHON_WASI_QA_LINE %u\n",number);
        }
        const char *categories[] = {"Access is denied", "Permission denied", "Not a directory",
                                    "No such file or directory", "Operation not permitted",
                                    "Read-only file system", "failed to get the Python codec",
                                    "init_fs_encoding", "can't open", "No module named 'encodings'",
                                    "No module named 'os'", "No module named 'codecs'",
                                    "No module named 'json'", "Failed to import encodings module"};
        for (size_t i=0; i<sizeof(categories)/sizeof(categories[0]); ++i)
            if (has_text(&err,categories[i])) fprintf(stderr,"PYTHON_WASI_QA_CATEGORY %zu\n",i);
        if (status >= 0 && status <= 255)
            fprintf(stderr, "PYTHON_WASI_QA_EXIT %d\n", status);
    }
    Q(succeeded, "PYTHON_WASI_QA_GUEST");
    Q(output.n > 0 && output.n <= sizeof(output.data) && err.n == 0,
      "PYTHON_WASI_QA_OUTPUT");
    uint64_t remaining = 0;
    Q(!wasmtime_context_get_fuel(ctx, &remaining) && remaining < FUEL_LIMIT,
      "PYTHON_WASI_QA_MEASUREMENT");
    printf("PYTHON_READONLY_PASS fuel_consumed=%llu\n",
           (unsigned long long)(FUEL_LIMIT - remaining));
    Q(fwrite(output.data, 1, output.n, stdout) == output.n, "PYTHON_WASI_QA_WRITE_HOST");
#endif
    if (error) wasmtime_error_delete(error);
    wasmtime_extern_delete(&start);
    wasmtime_linker_delete(linker);
    wasmtime_module_delete(module);
    wasmtime_store_delete(store);
    wasm_engine_delete(engine);
    return 0;
}
