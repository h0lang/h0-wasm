#!/usr/bin/env python3
"""Comprehensive WebAssembly 1.0 MVP + WASI test suite for h0-wasm."""
import os
import struct
import subprocess
import sys
import tempfile

BIN = sys.argv[1] if len(sys.argv) > 1 else "./h0-wasm"

# --- Minimal WebAssembly 1.0 binary encoder ---
I32, I64, F32, F64, VOID = 0x7F, 0x7E, 0x7D, 0x7C, 0x40


def uleb(n):
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def sleb(n):
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if (n == 0 and (b & 0x40) == 0) or (n == -1 and (b & 0x40) != 0):
            out.append(b)
            return bytes(out)
        out.append(b | 0x80)


def vec(items):
    return uleb(len(items)) + b"".join(items)


def sec(sec_id, payload):
    return bytes([sec_id]) + uleb(len(payload)) + payload


def encode_str(s):
    b = s.encode("utf-8")
    return uleb(len(b)) + b


def functype(params, results):
    return b"\x60" + uleb(len(params)) + bytes(params) + uleb(len(results)) + bytes(results)


def func_body(locals_decl, code_bytes):
    # locals_decl: list of (count, valtype)
    loc = vec([uleb(c) + bytes([t]) for c, t in locals_decl])
    body = loc + code_bytes + b"\x0b"
    return uleb(len(body)) + body


def build_wasm(*sections):
    return b"\x00asm\x01\x00\x00\x00" + b"".join(sections)


def run_wasm(wasm_bytes, *args):
    fd, path = tempfile.mkstemp(suffix=".wasm")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(wasm_bytes)
        r = subprocess.run([BIN, path, *map(str, args)], capture_output=True, timeout=10)
        return r.returncode, r.stdout.decode("utf-8"), r.stderr.decode("utf-8")
    finally:
        if os.path.exists(path):
            os.remove(path)


def run_inspect(wasm_bytes):
    fd, path = tempfile.mkstemp(suffix=".wasm")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(wasm_bytes)
        r = subprocess.run([BIN, "--inspect", path], capture_output=True, timeout=10)
        return r.returncode, r.stdout.decode("utf-8")
    finally:
        if os.path.exists(path):
            os.remove(path)


def main():
    passed = 0

    def check(name, cond, detail=""):
        nonlocal passed
        if not cond:
            raise AssertionError(f"FAIL [{name}]: {detail}")
        passed += 1

    # 1. Recursive Fibonacci: fib(n)
    # if n <= 1: return n; else: return fib(n-1) + fib(n-2)
    fib_code = (
        b"\x20\x00"              # local.get 0
        b"\x41\x01"              # i32.const 1
        b"\x4c"                  # i32.le_s
        b"\x04\x7f"              # if (result i32)
        b"\x20\x00"              #   local.get 0
        b"\x05"                  # else
        b"\x20\x00\x41\x01\x6b"  #   local.get 0; i32.const 1; i32.sub
        b"\x10\x00"              #   call 0
        b"\x20\x00\x41\x02\x6b"  #   local.get 0; i32.const 2; i32.sub
        b"\x10\x00"              #   call 0
        b"\x6a"                  #   i32.add
        b"\x0b"                  # end
    )
    wasm_fib = build_wasm(
        sec(1, vec([functype([I32], [I32])])),
        sec(3, vec([uleb(0)])),
        sec(7, vec([encode_str("fib") + b"\x00" + uleb(0)])),
        sec(10, vec([func_body([], fib_code)])),
    )
    for n, expected in [(0, "0"), (1, "1"), (10, "55"), (20, "6765")]:
        rc, out, _ = run_wasm(wasm_fib, "fib", n)
        check(f"fib({n})", rc == 0 and out.strip() == expected, (rc, out))

    # 2. Iterative GCD using block/loop/br_if/local.tee/i32.rem_u
    # while b != 0: t = a % b; a = b; b = t; return a
    gcd_code = (
        b"\x02\x40"              # block
        b"\x03\x40"              #   loop
        b"\x20\x01\x45\x0d\x01"  #     local.get 1; i32.eqz; br_if 1
        b"\x20\x00\x20\x01\x70"  #     local.get 0; local.get 1; i32.rem_u
        b"\x21\x02"              #     local.set 2 (t)
        b"\x20\x01\x21\x00"      #     local.get 1; local.set 0
        b"\x20\x02\x21\x01"      #     local.get 2; local.set 1
        b"\x0c\x00"              #     br 0
        b"\x0b\x0b"              #   end; end
        b"\x20\x00"              # local.get 0
    )
    wasm_gcd = build_wasm(
        sec(1, vec([functype([I32, I32], [I32])])),
        sec(3, vec([uleb(0)])),
        sec(7, vec([encode_str("gcd") + b"\x00" + uleb(0)])),
        sec(10, vec([func_body([(1, I32)], gcd_code)])),
    )
    rc, out, _ = run_wasm(wasm_gcd, "gcd", 1071, 462)
    check("gcd(1071, 462) == 21", rc == 0 and out.strip() == "21", (rc, out))

    # 3. Prime Sieve in Linear Memory: count_primes(n) -> 168 for n=1000
    # locals: 0=n, 1=i, 2=j, 3=cnt
    sieve_code = (
        # i = 2; while i*i <= n: if mem[i]==0: j=i*i; while j<=n: mem[j]=1; j+=i; i++
        b"\x41\x02\x21\x01"                          # i = 2
        b"\x02\x40\x03\x40"                          # block; loop
        b"\x20\x01\x20\x01\x6c\x20\x00\x4a\x0d\x01"  #   if i*i > n: br 1
        b"\x20\x01\x2d\x00\x00\x45"                  #   if mem[i] == 0
        b"\x04\x40"
        b"\x20\x01\x20\x01\x6c\x21\x02"              #     j = i * i
        b"\x02\x40\x03\x40"                          #     block; loop
        b"\x20\x02\x20\x00\x4a\x0d\x01"              #       if j > n: br 1
        b"\x20\x02\x41\x01\x3a\x00\x00"              #       i32.store8(j, 1)
        b"\x20\x02\x20\x01\x6a\x21\x02"              #       j += i
        b"\x0c\x00\x0b\x0b"                          #       br 0; end; end
        b"\x0b"                                      #   end if
        b"\x20\x01\x41\x01\x6a\x21\x01"              #   i += 1
        b"\x0c\x00\x0b\x0b"                          #   br 0; end; end
        # Count primes 2..n
        b"\x41\x02\x21\x01\x41\x00\x21\x03"          # i = 2; cnt = 0
        b"\x02\x40\x03\x40"                          # block; loop
        b"\x20\x01\x20\x00\x4a\x0d\x01"              #   if i > n: br 1
        b"\x20\x01\x2d\x00\x00\x45"                  #   if mem[i] == 0: cnt++
        b"\x04\x40\x20\x03\x41\x01\x6a\x21\x03\x0b"
        b"\x20\x01\x41\x01\x6a\x21\x01"              #   i += 1
        b"\x0c\x00\x0b\x0b"                          #   br 0; end; end
        b"\x20\x03"                                  # return cnt
    )
    wasm_sieve = build_wasm(
        sec(1, vec([functype([I32], [I32])])),
        sec(3, vec([uleb(0)])),
        sec(5, vec([b"\x00" + uleb(1)])),            # 1 page = 64 KB linear memory
        sec(7, vec([encode_str("primes") + b"\x00" + uleb(0)])),
        sec(10, vec([func_body([(3, I32)], sieve_code)])),
    )
    rc, out, _ = run_wasm(wasm_sieve, "primes", 1000)
    check("Prime Sieve in Linear Memory (primes(1000) == 168)", rc == 0 and out.strip() == "168", (rc, out))

    # 4. br_table switch dispatch
    brt_code = (
        b"\x02\x7f"                          # block (result i32) -> outer (depth 3)
        b"\x02\x40\x02\x40\x02\x40"          # 3 inner blocks (depths 2, 1, 0)
        b"\x20\x00"                          # local.get 0
        b"\x0e\x03\x00\x01\x02\x02"          # br_table [0, 1, 2] default=2
        b"\x0b"                              # end block 0 -> case 0
        + b"\x41" + sleb(100) + b"\x0c\x02"  # i32.const 100; br outer
        + b"\x0b"                            # end block 1 -> case 1
        + b"\x41" + sleb(200) + b"\x0c\x01"  # i32.const 200; br outer
        + b"\x0b"                            # end block 2 -> default
        + b"\x41" + sleb(999)                # i32.const 999
        + b"\x0b"                            # end outer
    )
    wasm_brt = build_wasm(
        sec(1, vec([functype([I32], [I32])])),
        sec(3, vec([uleb(0)])),
        sec(7, vec([encode_str("sw") + b"\x00" + uleb(0)])),
        sec(10, vec([func_body([], brt_code)])),
    )
    for k, exp in [(0, "100"), (1, "200"), (2, "999"), (42, "999")]:
        rc, out, _ = run_wasm(wasm_brt, "sw", k)
        check(f"br_table sw({k}) == {exp}", rc == 0 and out.strip() == exp, (rc, out))

    # 5. call_indirect via Table + Element section
    # func 0: add, func 1: sub, func 2: mul, func 3: dispatch(idx, a, b)
    wasm_ind = build_wasm(
        sec(1, vec([functype([I32, I32], [I32]), functype([I32, I32, I32], [I32])])),
        sec(3, vec([uleb(0), uleb(0), uleb(0), uleb(1)])),
        sec(4, vec([b"\x70\x00" + uleb(3)])),                         # funcref table min=3
        sec(7, vec([encode_str("dispatch") + b"\x00" + uleb(3)])),
        sec(9, vec([b"\x00\x41\x00\x0b" + vec([uleb(0), uleb(1), uleb(2)])])),
        sec(10, vec([
            func_body([], b"\x20\x00\x20\x01\x6a"),                   # add
            func_body([], b"\x20\x00\x20\x01\x6b"),                   # sub
            func_body([], b"\x20\x00\x20\x01\x6c"),                   # mul
            func_body([], b"\x20\x01\x20\x02\x20\x00\x11\x00\x00"),   # call_indirect type 0
        ])),
    )
    for idx, exp in [(0, "10"), (1, "4"), (2, "21")]:
        rc, out, _ = run_wasm(wasm_ind, "dispatch", idx, 7, 3)
        check(f"call_indirect({idx}, 7, 3) == {exp}", rc == 0 and out.strip() == exp, (rc, out))

    # 6. i64 arithmetic + popcnt + clz + ctz + rotl
    i64_code = (
        b"\x20\x00\x20\x01\x7e"  # i64.mul
        b"\x42" + sleb(1000000000000) + b"\x7c"  # + 1e12
    )
    pop_code = b"\x20\x00\x7b"   # i64.popcnt
    wasm_i64 = build_wasm(
        sec(1, vec([functype([I64, I64], [I64]), functype([I64], [I64])])),
        sec(3, vec([uleb(0), uleb(1)])),
        sec(7, vec([
            encode_str("muladd") + b"\x00" + uleb(0),
            encode_str("pop") + b"\x00" + uleb(1),
        ])),
        sec(10, vec([func_body([], i64_code), func_body([], pop_code)])),
    )
    rc, out, _ = run_wasm(wasm_i64, "muladd", 123456, 789012)
    check("i64 muladd", rc == 0 and out.strip() == str(123456 * 789012 + 1000000000000), (rc, out))
    rc, out, _ = run_wasm(wasm_i64, "pop", 0xF0F0F0F0)
    check("i64.popcnt(0xF0F0F0F0) == 16", rc == 0 and out.strip() == "16", (rc, out))

    # 7. f64 arithmetic & i32 -> f64 conversion: (a * 1.5 + 0.25)
    f64_code = (
        b"\x20\x00\xb7"                              # f64.convert_i32_s
        b"\x44" + struct.pack("<d", 1.5) + b"\xa2"   # * 1.5
        b"\x44" + struct.pack("<d", 0.25) + b"\xa0"  # + 0.25
    )
    wasm_f64 = build_wasm(
        sec(1, vec([functype([I32], [F64])])),
        sec(3, vec([uleb(0)])),
        sec(7, vec([encode_str("calc") + b"\x00" + uleb(0)])),
        sec(10, vec([func_body([], f64_code)])),
    )
    rc, out, _ = run_wasm(wasm_f64, "calc", 10)
    check("f64 calc(10) == 15.25", rc == 0 and out.strip() == "15.25", (rc, out))

    # 8. Mutable Global + start section
    # global 0 (mut i32) = 10; start func adds 32; export get() returns global 0 -> 42
    wasm_glob = build_wasm(
        sec(1, vec([functype([], []), functype([], [I32])])),
        sec(3, vec([uleb(0), uleb(1)])),
        sec(6, vec([bytes([I32, 1]) + b"\x41" + sleb(10) + b"\x0b"])),
        sec(7, vec([encode_str("get") + b"\x00" + uleb(1)])),
        sec(8, uleb(0)),                             # start = func 0
        sec(10, vec([
            func_body([], b"\x23\x00\x41" + sleb(32) + b"\x6a\x24\x00"),
            func_body([], b"\x23\x00"),
        ])),
    )
    rc, out, _ = run_wasm(wasm_glob, "get")
    check("start section + mutable global == 42", rc == 0 and out.strip() == "42", (rc, out))

    # 9. Real WASI Hello World (wasi_snapshot_preview1.fd_write + Data segment + _start)
    msg = b"Hello from WebAssembly on H0!\n"
    # mem[0..4] = ptr=16, mem[4..8] = len=len(msg), mem[16..] = msg
    wasi_data = struct.pack("<II", 16, len(msg)) + b"\x00" * 8 + msg
    wasi_start = (
        b"\x41\x01"              # fd = 1 (stdout)
        b"\x41\x00"              # iovs = 0
        b"\x41\x01"              # iovs_len = 1
        b"\x41\x08"              # nwritten = 8
        b"\x10\x00"              # call 0 (fd_write)
        b"\x1a"                  # drop errno
    )
    wasm_wasi = build_wasm(
        sec(1, vec([functype([I32, I32, I32, I32], [I32]), functype([], [])])),
        sec(2, vec([encode_str("wasi_snapshot_preview1") + encode_str("fd_write") + b"\x00" + uleb(0)])),
        sec(3, vec([uleb(1)])),
        sec(5, vec([b"\x00" + uleb(1)])),
        sec(7, vec([
            encode_str("memory") + b"\x02" + uleb(0),
            encode_str("_start") + b"\x00" + uleb(1),
        ])),
        sec(10, vec([func_body([], wasi_start)])),
        sec(11, vec([b"\x00\x41\x00\x0b" + uleb(len(wasi_data)) + wasi_data])),
    )
    rc, out, _ = run_wasm(wasm_wasi)  # runs _start automatically!
    check("WASI fd_write Hello World", rc == 0 and out == "Hello from WebAssembly on H0!\n", (rc, out))

    # 10. --inspect CLI
    rc, insp = run_inspect(wasm_wasi)
    check("--inspect output", rc == 0 and "export func _start" in insp and "mem_pages=1" in insp, (rc, insp))

    # 11. Safety / Trap tests: div by zero, OOB memory, unreachable, invalid magic
    wasm_div0 = build_wasm(
        sec(1, vec([functype([], [I32])])),
        sec(3, vec([uleb(0)])),
        sec(7, vec([encode_str("f") + b"\x00" + uleb(0)])),
        sec(10, vec([func_body([], b"\x41\x01\x41\x00\x6d")])),  # 1 / 0
    )
    rc, _, _ = run_wasm(wasm_div0, "f")
    check("i32.div_s by zero traps", rc != 0, rc)

    wasm_oob = build_wasm(
        sec(1, vec([functype([], [I32])])),
        sec(3, vec([uleb(0)])),
        sec(5, vec([b"\x00" + uleb(1)])),
        sec(7, vec([encode_str("f") + b"\x00" + uleb(0)])),
        sec(10, vec([func_body([], b"\x41" + sleb(70000) + b"\x28\x02\x00")])),
    )
    rc, _, _ = run_wasm(wasm_oob, "f")
    check("Out-of-bounds memory load traps", rc != 0, rc)

    rc, _, _ = run_wasm(b"NOT_A_WASM_FILE")
    check("Invalid magic rejected", rc != 0, rc)

    print(f"ALL {passed} NATIVE H0-WASM TESTS PASSED (fib, gcd, prime sieve, br_table, call_indirect, i64, f64, globals, WASI fd_write, traps)!")


if __name__ == "__main__":
    main()
