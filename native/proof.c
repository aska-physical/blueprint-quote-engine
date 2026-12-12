/* Lean 4.36 C ABI. Called under Python's GIL on the single worker thread.
 * No IO action, task manager, worker pool or separate verifier process. */
#include <lean/lean.h>
extern lean_object *initialize_formal_Check(uint8_t);
extern lean_object *l_Takeoff_accepts___boxed(lean_object *);

__attribute__((visibility("default"))) int cad_verify(const char *payload) {
    static int initialized = 0;
    if (!initialized) {
        lean_object *r = initialize_formal_Check(1);
        initialized = lean_io_result_is_ok(r) ? 1 : -1;
        lean_dec_ref(r);
        lean_io_mark_end_initialization();
    }
    if (initialized != 1) return -1;
    /* The generated boxed calling convention consumes the string. */
    return lean_unbox(l_Takeoff_accepts___boxed(lean_mk_string(payload)));
}
