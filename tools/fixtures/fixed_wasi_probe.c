/* Dosya Yolu: REPO_ROOT/tools/fixtures/fixed_wasi_probe.c
 * Amac: Only fixed, trusted WASI QA. Never an application runner.
 * Modul: Native C Test | BURAK DEV STANDARD
 */
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <errno.h>
#include "wasmtime.h"
#include "wasi.h"

#define REQUIRE(ok, tag) do { if (!(ok)) { fprintf(stderr, "%s\n", tag); exit(1); } } while (0)

static const char files_wat[] =
"(module\n"
" (import \"wasi_snapshot_preview1\" \"path_open\" (func $open (param i32 i32 i32 i32 i32 i64 i64 i32 i32) (result i32)))\n"
" (import \"wasi_snapshot_preview1\" \"fd_write\" (func $write (param i32 i32 i32 i32) (result i32)))\n"
" (import \"wasi_snapshot_preview1\" \"fd_read\" (func $read (param i32 i32 i32 i32) (result i32)))\n"
" (import \"wasi_snapshot_preview1\" \"fd_close\" (func $close (param i32) (result i32)))\n"
" (import \"wasi_snapshot_preview1\" \"fd_prestat_get\" (func $prestat (param i32 i32) (result i32)))\n"
" (import \"wasi_snapshot_preview1\" \"environ_sizes_get\" (func $env (param i32 i32) (result i32)))\n"
" (import \"wasi_snapshot_preview1\" \"args_sizes_get\" (func $args (param i32 i32) (result i32)))\n"
" (import \"wasi_snapshot_preview1\" \"sock_accept\" (func $accept (param i32 i32 i32) (result i32)))\n"
" (memory (export \"memory\") 1)\n"
" (data (i32.const 128) \"output.txt\") (data (i32.const 144) \"DATA\")\n"
" (data (i32.const 160) \"read.txt\") (data (i32.const 176) \"../outside.txt\")\n"
" (data (i32.const 192) \"new.txt\") (data (i32.const 208) \"/outside.txt\")\n"
" (func $check (param i32) (if (i32.eqz (local.get 0)) (then (unreachable))))\n"
" (func (export \"probe\") (result i32) (local $fd i32)\n"
"  (call $check (i32.eqz (call $env (i32.const 0) (i32.const 4))))\n"
"  (call $check (i32.eqz (i32.load (i32.const 0))))\n"
"  (call $check (i32.eqz (i32.load (i32.const 4))))\n"
"  (call $check (i32.eqz (call $args (i32.const 0) (i32.const 4))))\n"
"  (call $check (i32.eqz (i32.load (i32.const 0))))\n"
"  (call $check (i32.eqz (i32.load (i32.const 4))))\n"
"  (call $check (i32.eqz (call $prestat (i32.const 3) (i32.const 0))))\n"
"  (call $check (i32.eqz (call $prestat (i32.const 4) (i32.const 0))))\n"
"  (call $check (i32.ne (call $prestat (i32.const 5) (i32.const 0)) (i32.const 0)))\n"
"  (call $check (i32.ne (call $accept (i32.const 3) (i32.const 0) (i32.const 0)) (i32.const 0)))\n"
"  ;; Write the known scratch output, verified on the host after the test.\n"
"  (call $check (i32.eqz (call $open (i32.const 3) (i32.const 0) (i32.const 128) (i32.const 10) (i32.const 1) (i64.const 64) (i64.const 0) (i32.const 0) (i32.const 0))))\n"
"  (local.set $fd (i32.load (i32.const 0)))\n"
"  (i32.store (i32.const 8) (i32.const 144)) (i32.store (i32.const 12) (i32.const 4))\n"
"  (call $check (i32.eqz (call $write (local.get $fd) (i32.const 8) (i32.const 1) (i32.const 16))))\n"
"  (call $check (i32.eq (i32.load (i32.const 16)) (i32.const 4)))\n"
"  (call $check (i32.eqz (call $close (local.get $fd))))\n"
"  ;; Read-only mapped runtime positive and write/create negative.\n"
"  (call $check (i32.eqz (call $open (i32.const 4) (i32.const 0) (i32.const 160) (i32.const 8) (i32.const 0) (i64.const 2) (i64.const 0) (i32.const 0) (i32.const 0))))\n"
"  (local.set $fd (i32.load (i32.const 0)))\n"
"  (i32.store (i32.const 8) (i32.const 64)) (i32.store (i32.const 12) (i32.const 4))\n"
"  (call $check (i32.eqz (call $read (local.get $fd) (i32.const 8) (i32.const 1) (i32.const 16))))\n"
"  (call $check (i32.eq (i32.load (i32.const 16)) (i32.const 4)))\n"
"  (call $check (i32.eq (i32.load (i32.const 64)) (i32.const 0x21214f52)))\n"
"  (call $check (i32.eqz (call $close (local.get $fd))))\n"
"  (call $check (i32.ne (call $open (i32.const 4) (i32.const 0) (i32.const 160) (i32.const 8) (i32.const 0) (i64.const 64) (i64.const 0) (i32.const 0) (i32.const 0)) (i32.const 0)))\n"
"  (call $check (i32.ne (call $open (i32.const 4) (i32.const 0) (i32.const 192) (i32.const 7) (i32.const 1) (i64.const 64) (i64.const 0) (i32.const 0) (i32.const 0)) (i32.const 0)))\n"
"  ;; Existing synthetic sibling and absolute guest path are not preopened.\n"
"  (call $check (i32.ne (call $open (i32.const 3) (i32.const 0) (i32.const 176) (i32.const 14) (i32.const 0) (i64.const 2) (i64.const 0) (i32.const 0) (i32.const 0)) (i32.const 0)))\n"
"  (call $check (i32.ne (call $open (i32.const 3) (i32.const 0) (i32.const 208) (i32.const 12) (i32.const 0) (i64.const 2) (i64.const 0) (i32.const 0) (i32.const 0)) (i32.const 0)))\n"
"  (i32.const 42)))";

static const char memory_wat[] =
"(module (memory 1) (func (export \"probe\") (result i32)"
" (if (i32.ne (memory.grow (i32.const 1)) (i32.const 1)) (then unreachable))"
" (if (i32.ne (memory.grow (i32.const 1)) (i32.const -1)) (then unreachable))"
" (i32.const 42)))";

static const char fuel_wat[] =
"(module (func (export \"probe\") (result i32) (loop $forever (br $forever)) (i32.const 0)))";

static const char output_wat[] =
"(module (import \"wasi_snapshot_preview1\" \"fd_write\" (func $write (param i32 i32 i32 i32) (result i32)))"
" (memory (export \"memory\") 1) (data (i32.const 32) \"0123456789abcdef\")"
" (func (export \"probe\") (result i32)"
" (i32.store (i32.const 0) (i32.const 32)) (i32.store (i32.const 4) (i32.const 16))"
" (if (call $write (i32.const 1) (i32.const 0) (i32.const 1) (i32.const 8)) (then unreachable))"
" (if (call $write (i32.const 1) (i32.const 0) (i32.const 1) (i32.const 8)) (then unreachable))"
" (if (i32.eqz (call $write (i32.const 1) (i32.const 0) (i32.const 1) (i32.const 8))) (then unreachable))"
" (i32.const 42)))";

static const char missing_network_wat[] =
"(module (import \"wasi_snapshot_preview1\" \"sock_open\" (func (param i32) (result i32))))";

typedef struct { size_t bytes; size_t denied; } output_counter;
static ptrdiff_t capped_output(void *data, const unsigned char *buf, size_t count) {
    output_counter *counter = (output_counter *)data;
    (void)buf;
    if (count > 32 - counter->bytes) { ++counter->denied; return -ENOSPC; }
    counter->bytes += count;
    return (ptrdiff_t)count;
}

enum expectation { NORMAL, FUEL, MISSING_IMPORT };
/* Fixed modules are embedded above; no path, user WAT, CLI command, or other
 * host imports can select executable guest code. */
static void run_fixed(wasm_engine_t *engine, const char *wat, const char *scratch,
                      const char *assets, enum expectation expected, output_counter *output) {
    wasm_byte_vec_t bytes;
    wasmtime_module_t *module = NULL;
    wasm_trap_t *trap = NULL;
    wasmtime_error_t *error = wasmtime_wat2wasm(wat, strlen(wat), &bytes);
    REQUIRE(error == NULL, "WASI_QA_WAT");
    error = wasmtime_module_new(engine, (const uint8_t *)bytes.data, bytes.size, &module);
    wasm_byte_vec_delete(&bytes);
    REQUIRE(error == NULL && module != NULL, "WASI_QA_COMPILE");
    wasmtime_store_t *store = wasmtime_store_new(engine, NULL, NULL);
    REQUIRE(store != NULL, "WASI_QA_STORE");
    wasmtime_store_limiter(store, 2 * 65536, 64, 1, 1, 1);
    wasmtime_context_t *context = wasmtime_store_context(store);
    REQUIRE(wasmtime_context_set_fuel(context, 200000) == NULL, "WASI_QA_FUEL_SETUP");
    wasi_config_t *config = wasi_config_new();
    REQUIRE(config != NULL, "WASI_QA_CONFIG");
    /* No inherit_* calls. Exactly two preopens, no stdin, no env, no argv,
     * no host network or DNS, no WASI HTTP, no custom host functions. */
    REQUIRE(wasi_config_preopen_dir(config, scratch, "/scratch", true), "WASI_QA_SCRATCH_MAP");
    REQUIRE(wasi_config_preopen_dir(config, assets, "/assets", false), "WASI_QA_ASSET_MAP");
    if (output) wasi_config_set_stdout_custom(config, capped_output, output, NULL);
    REQUIRE(wasmtime_context_set_wasi(context, config) == NULL, "WASI_QA_WASI_SETUP");
    wasmtime_linker_t *linker = wasmtime_linker_new(engine);
    REQUIRE(linker != NULL && wasmtime_linker_define_wasi(linker) == NULL, "WASI_QA_LINKER");
    wasmtime_instance_t instance;
    error = wasmtime_linker_instantiate(linker, context, module, &instance, &trap);
    if (expected == MISSING_IMPORT) {
        REQUIRE(error != NULL && trap == NULL, "WASI_QA_NETWORK_IMPORT_PRESENT");
        wasmtime_error_delete(error);
    } else {
        REQUIRE(error == NULL && trap == NULL, "WASI_QA_INSTANTIATE");
        wasmtime_extern_t exported;
        REQUIRE(wasmtime_instance_export_get(context, &instance, "probe", 5, &exported)
                && exported.kind == WASMTIME_EXTERN_FUNC, "WASI_QA_EXPORT");
        wasmtime_val_t result;
        error = wasmtime_func_call(context, &exported.of.func, NULL, 0, &result, 1, &trap);
        if (expected == FUEL) {
            wasmtime_trap_code_t code;
            REQUIRE(error == NULL && trap != NULL && wasmtime_trap_code(trap, &code)
                    && code == WASMTIME_TRAP_CODE_OUT_OF_FUEL, "WASI_QA_FUEL_TRAP");
            wasm_trap_delete(trap);
        } else {
            REQUIRE(error == NULL && trap == NULL && result.kind == WASMTIME_I32
                    && result.of.i32 == 42, "WASI_QA_FIXED_RESULT");
        }
        wasmtime_extern_delete(&exported);
    }
    wasmtime_linker_delete(linker);
    wasmtime_module_delete(module);
    wasmtime_store_delete(store);
}

int main(int argc, char **argv) {
    REQUIRE(argc == 3, "WASI_QA_ARGUMENTS");
    wasm_config_t *config = wasm_config_new();
    REQUIRE(config != NULL, "WASI_QA_ENGINE_CONFIG");
    wasmtime_config_consume_fuel_set(config, true);
    wasmtime_config_strategy_set(config, WASMTIME_STRATEGY_CRANELIFT);
    wasm_engine_t *engine = wasm_engine_new_with_config(config);
    REQUIRE(engine != NULL, "WASI_QA_ENGINE");
    run_fixed(engine, files_wat, argv[1], argv[2], NORMAL, NULL);
    puts("WASI_QA_FILES_ENV_PASS");
    run_fixed(engine, memory_wat, argv[1], argv[2], NORMAL, NULL);
    puts("WASI_QA_MEMORY_PASS");
    run_fixed(engine, fuel_wat, argv[1], argv[2], FUEL, NULL);
    puts("WASI_QA_FUEL_PASS");
    output_counter counter = {0, 0};
    run_fixed(engine, output_wat, argv[1], argv[2], NORMAL, &counter);
    REQUIRE(counter.bytes == 32 && counter.denied == 1, "WASI_QA_OUTPUT_LIMIT");
    puts("WASI_QA_OUTPUT_PASS");
    run_fixed(engine, missing_network_wat, argv[1], argv[2], MISSING_IMPORT, NULL);
    puts("WASI_QA_NETWORK_IMPORT_ABSENT");
    wasm_engine_delete(engine);
    return 0;
}
