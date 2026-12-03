# h0-wasm

**A ~65 KB zero-dependency native WebAssembly 1.0 MVP + WASI runtime & CLI written in pure [H0](https://github.com/h0lang/h0) — executes real `.wasm` binaries (recursive calls, `call_indirect`, `br_table`, bounds-checked linear memory, `i32`/`i64`/`f64`, globals, `start`, and WASI `fd_write` stdout) with zero libc and zero external dependencies.**

[![h0-wasm CI](https://github.com/h0lang/h0-wasm/actions/workflows/ci.yml/badge.svg)](https://github.com/h0lang/h0-wasm/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/h0lang/h0-wasm?label=release)](https://github.com/h0lang/h0-wasm/releases/latest)
[![Built with H0](https://img.shields.io/badge/built%20with-H0%20Tape-ff4e7f)](https://h0lang.com)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue)](LICENSE)

`h0-wasm` compiles 2 pure-H0 source files (`src/h0-wasm.h0` + `src/wasm-exec.h0`) into a single **~60 KB static Linux ELF64 (PIE)** or **~70.5 KB Windows PE64** executable with **zero external dependencies** (no Wasmtime, no V8, no libc).

> Prebuilt Linux x64 and Windows x64 binaries are attached to [GitHub Releases](https://github.com/h0lang/h0-wasm/releases/latest).

---

## Supported WebAssembly 1.0 & WASI Features

- **Binary Parser**: All 11 standard WebAssembly 1.0 sections (`Type`, `Import`, `Function`, `Table`, `Memory`, `Global`, `Export`, `Start`, `Element`, `Code`, `Data`) + full LEB128/SLEB128 decoding
- **Control Flow**: `unreachable`, `nop`, `block`, `loop`, `if`/`else`/`end`, `br`, `br_if`, `br_table`, `return`, `call`, `call_indirect`
- **Memory & Globals**: Bounds-checked linear memory loads/stores (8/16/32/64-bit signed & unsigned), `memory.size`, `memory.grow`, mutable & immutable globals, active data & element segments
- **Numeric ALU**: Full `i32` & `i64` arithmetic, signed/unsigned division & remainder (trapping on zero/overflow), bitwise ops, shifts, rotations, `clz`/`ctz`/`popcnt`; `f64` IEEE-754 arithmetic, comparisons, and integer↔float conversions
- **WASI Preview 1**: `wasi_snapshot_preview1.fd_write` (stdout/stderr) + automatic `_start` execution, plus `env.print_i32` / `env.print_i64`
- **CLI**:
  - `h0-wasm module.wasm` — runs `_start` (WASI) or `main`
  - `h0-wasm module.wasm <export> [arg1 arg2 ...]` — invokes exported function and prints typed return value
  - `h0-wasm --inspect module.wasm` — prints module section & export summary

## Build & Run

```sh
git clone https://github.com/h0lang/h0.git
git clone https://github.com/h0lang/h0-wasm.git
cd h0-wasm

# Linux x64 (~60 KB static PIE ELF64)
../h0/h0 build "$PWD/src/h0-wasm.h0" --with "$PWD/src/wasm-exec.h0" -o h0-wasm

# Inspect a module
./h0-wasm --inspect module.wasm

# Run an exported function with arguments
./h0-wasm fib.wasm fib 20

# Run a WASI module (_start -> wasi_snapshot_preview1.fd_write)
./h0-wasm hello-wasi.wasm

# Run full WebAssembly 1.0 + WASI test suite (22 tests)
python3 -B tests/test-wasm.py ./h0-wasm
```

## License

Apache 2.0 — part of the [Project H0](https://h0lang.com) native ecosystem.
