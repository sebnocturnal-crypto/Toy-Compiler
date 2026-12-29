# Making a Programming Language "True Native" — The Complete Guide

> **Working demo in this workspace:** `toy-compiler/toy_compiler.py`
> Run it with `python3 toy-compiler/toy_compiler.py`. It defines a tiny language and compiles it to **true native machine code two ways** (C→gcc→ELF binary, and LLVM IR→JIT). Everything in this guide is illustrated by that file.

---

## 1. First, what does "true native" actually mean?

"Native" is overloaded. Three common meanings:

| Meaning | What it is | Examples |
|---|---|---|
| **A language that compiles to machine code** | Source → CPU instructions directly, producing an OS-native executable (ELF on Linux, PE on Windows, Mach-O on macOS) with no interpreter or VM in the hot path | C, C++, Rust, Go, Zig, Swift, Fortran, Ada |
| **Programs written in native languages** | You write software in C/Rust/C++ instead of Python/JS | any systems programming |
| **Native apps** | iOS/Android/desktop apps built with platform tooling instead of web/hybrid wrappers | SwiftUI, Kotlin, Win32, Qt |

This guide covers the first one — **building your own language that compiles to true native machine code** — which is also the deepest and most likely reading of your question. Sections 9–10 touch the other two.

---

## 2. What makes a language "true native" (technically)

A language implementation is *truly native* when the compiled artifact is:

1. **A standard OS executable** — an ELF/PE/Mach-O file that the OS loader runs directly. `file toy_native` on the demo's output says: `ELF 64-bit LSB pie executable, x86-64 ... dynamically linked`. No `python`, no `JVM`, no bytecode interpreter.
2. **Machine code for the target CPU** — x86-64, ARM64, RISC-V instructions, not an intermediate bytecode that needs a VM at runtime.
3. **Ahead-of-time compiled (AOT)** — translation happens at build time, not when the user presses Run. (A JIT compiler like V8 or PyPy produces native code too, but the *language* still needs a runtime engine shipped with it — that's "JIT native," not "true native.")
4. **Not dependent on a language runtime for basic execution** — no GC pause unless you choose one; C-like startup; the binary links only against libc/OS facilities (or nothing at all with `-nostdlib`).

Contrast with the alternatives:

| Implementation style | When compilation happens | Ship with program | Examples |
|---|---|---|---|
| **Interpreter** | never (walks the AST) | interpreter + source | Python, Ruby, early Lisp |
| **Bytecode VM** | to bytecode at build time | VM + bytecode | JVM, CPython (`.pyc`), C#/CLR, Lua |
| **Transpiler** | to another language | output language's toolchain | TypeScript→JS, early Nim→C |
| **JIT** | at run time | runtime engine + IR/bytecode | V8, PyPy, Julia, LuaJIT |
| **AOT native compiler** | at build time, to machine code | standalone executable | C, Rust, Go, Zig, Swift |

"True native" = the last row. Bonus points: *natively compiled AND self-contained AND fast startup AND predictable performance* — which is why Rust, C, and Zig feel different from Go (Go compiles to native code but embeds a GC/runtime, so binaries are ~2 MB minimum and have a scheduler thread before `main` runs).

---

## 3. The compilation pipeline

Every native compiler — gcc, rustc, your toy — is a pipeline of stages:

```
source text
   │
   ▼
┌─────────┐   tokens       ┌─────────┐   AST        ┌────────────┐
│  LEXER  │ ─────────────► │ PARSER  │ ───────────► │ SEMANTIC   │  typed AST
│         │                │         │              │ ANALYSIS   │  (name resolution,
└─────────┘                └─────────┘              └─────┬──────┘   type checking,
                                                          │          borrow checking...)
                                                          ▼
                                                   ┌────────────┐
                                                   │  IR GEN    │  intermediate representation
                                                   └─────┬──────┘  (LLVM IR, MIR, C, x86 asm...)
                                                         ▼
                                                   ┌────────────┐
                                                   │ OPTIMIZER  │  constant folding, inlining,
                                                   │            │  dead code elimination, ...
                                                   └─────┬──────┘
                                                         ▼
                                                   ┌────────────┐
                                                   │  CODEGEN   │  register allocation,
                                                   │            │  instruction selection,
                                                   └─────┬──────┘  calling conventions
                                                         ▼
                                                   ┌────────────┐
                                                   │  LINKER    │  combine objects + libc/OS
                                                   └─────┬──────┘
                                                         ▼
                                             native executable (ELF/PE/Mach-O)
```

The demo file mirrors this exactly:

- `lex()` — the lexer, ~15 lines using one regex
- `Parser` — recursive descent, produces tuples-as-AST
- `gen_c()` — "IR gen" via C transpilation
- `gen_llvm()` — "IR gen" via LLVM IR
- gcc / llvmlite — optimization + codegen + linking for you

Each stage is a well-understood, tractable problem. **The pipeline itself is not the hard part of a real language — the semantics, stdlib, and ecosystem are** (section 7).

---

## 4. Five ways to get the machine code — pick your backend

### Option A: Transpile to C, let gcc/clang do the rest
**What the demo does (Backend 1).** Your compiler emits C, then runs `gcc -O2`. You inherit: optimizations, register allocation, platform support (any target gcc supports), libc, debug info, ABI handling.
- **Used by:** Nim (original backend), Vala, early C++, Cython, many esoteric languages.
- **Pros:** by far the fastest path; weeks not years; portable for free.
- **Cons:** slow compile times; gcc's quirks leak; hard to express things C can't (tail calls, multiple returns, precise GC roots); you're at the mercy of C's UB; feels slightly less "true" — but the output *is* 100% native machine code.

### Option B: Emit LLVM IR
**What the demo does (Backend 2).** Build LLVM IR programmatically (`llvmlite` in Python, `inkwell` in Rust, C++ API in C), then LLVM optimizes and compiles to machine code.
- **Used by:** Rust, Swift, Clang, Julia, Zig (partly), Kotlin/Native.
- **Pros:** industrial-strength optimizer (the same one that makes Rust fast); get the JIT for free (demo shows it); target any LLVM backend (x86, ARM, RISC-V, WASM...); debug info via DWARF.
- **Cons:** LLVM is a huge dependency; the C++ API is notoriously unstable; you must lower your language into LLVM's typed SSA — every language construct becomes allocas, loads, stores, branches, phi nodes; LLVM IR is *strictly typed and low-level* (no closures, no GC, no exceptions — you lower them yourself).

### Option C: Emit machine code directly (your own assembler)
Write bytes or asm text for x86-64/ARM64 yourself.
- **Used by:** tinycc (asm text), Go (own assembler + SSA backend), Zig (own x86/ARM self-hosted backends), Rollie/cproc, chibicc (educational).
- **Pros:** full control; fast compiles; no giant dependency; the "real compiler engineer" experience.
- **Cons:** *lots* of work: instruction selection, register allocation (graph coloring or linear scan), calling conventions (System V AMD64 ABI: args in rdi/rsi/rdx/rcx/r8/r9, return in rax, 16-byte stack alignment), relocations, ELF/PE/Mach-O file format, unwind tables. A minimal working x86-64 backend is ~2,000–5,000 lines; a good one is 10x that.

### Option D: A lighter-weight IR library
- **Cranelift** (Rust) — used by Wasmtime; fast compiles, simpler than LLVM; now also backing some Rust backends.
- **QBE** — a tiny (~10k line) SSA backend that emits x86-64/ARM/RISC-V asm. Great middle ground: emit QBE's simple IR, get real machine code.
- **MIR** (Vladimir Makarov's project) — lightweight JIT backend.
- **tcc** as a backend — quote your code as C, call tcc.

### Option E: Compile to WASM
Native-ish, sandboxed, portable. Not "true native" on the OS, but a legitimate modern target (WASI). Out of scope here.

**Recommendation for a first language:** Option A (C) to get end-to-end quickly, then Option B (LLVM) or D (QBE) when you hit C's limits. Option C only if the compiler itself is the point.

---

## 5. Design decisions that define a native language

Native compilation forces you to answer questions interpreted languages can dodge:

### 5.1 Types
Machine code needs to know sizes. So you need static types, at minimum for expressions. Choices: elementary types + structs (C-like), nominal + generics (Rust/Swift-like), algebraic data types + inference (ML family), dependent types (Idris/Lean — extreme). **Monomorphization** (Rust/C++ templates) vs **type erasure + vtables** (Java) vs **uniform representation** (Go/Python ints as words).

### 5.2 Memory management — the big one
| Strategy | Cost | Examples |
|---|---|---|
| Manual (`malloc`/`free`) | unsafe, simple | C |
| Ownership + borrow checking (compile-time, zero runtime cost) | hard to design/implement; no runtime | Rust |
| Tracing GC | needs runtime + stops or concurrent collector; not "true native" purist | Go, Java |
| Reference counting | runtime overhead, cycles need handling | Swift (ARC), ObjC |
| Region/arena, linear types, etc. | research territory | Cyclone, Austral |

For a "true native" purist language, **manual memory + arenas** (Zig, C) or **ownership** (Rust) keeps the runtime zero.

### 5.3 Calling convention & FFI
To interoperate with the OS and libc, your functions must follow the platform ABI: System V AMD64 on Linux/macOS-x86, Windows x64 ABI on Windows, AAPCS64 on ARM. If you go through C or LLVM, this is handed to you; if you write your own backend, this is your problem. `extern "C"` declarations in your language let users call libc (`printf`, `malloc`).

### 5.4 Standard library
A native language needs at minimum: **memory allocation**, **I/O** (syscalls or libc), **strings**, **error handling** (exceptions? error codes? Result types?), **collections** (arrays, hash maps — needing your memory strategy), **file/OS access**. Everything interpreted languages get for free, you now build. The demo "cheats" by linking libc's `printf`.

### 5.5 Error handling
- Return codes (C) — native, cheap, verbose
- Exceptions — needs unwinding tables/runtime support (C++/ObjC style; LLVM has the infra)
- Panics/abort (Rust/Go) — simplest native choice
- Sum types (`Result`, `Option`) — zero-cost, monomorphized

### 5.6 Concurrency
OS threads + sync primitives is the native baseline (pthreads). Coroutines/green threads need runtime support (Go's scheduler). Async needs an event loop or state machines. Start with threads; that's what native languages did for decades.

---

## 6. What real languages actually do

| Language | Front end | IR / backend | Runtime shipped | Notes |
|---|---|---|---|---|
| **C/C++** | own parsers | GCC GIMPLE/RTL or LLVM; Clang uses LLVM | libc + crt startup | the reference point |
| **Rust** | own | **MIR → LLVM** | tiny (panic machinery, optional allocator) | ownership gives native perf + safety |
| **Go** | own | own SSA → own assembler | **yes** (GC, scheduler, goroutines) | native code but not "runtime-free" |
| **Zig** | own | **LLVM + self-hosted x86/ARM backends** | none (can target no libc) | modern C replacement; comptime |
| **Swift** | own | **SIL → LLVM** | small (ARC runtime) | ObjC interop |
| **Nim** | own | **→ C → gcc** (also LLVM, JS) | tiny | transpiler architecture in disguise |
| **Haskell (GHC)** | own | Core → STG → **C/LLVM** | yes (RTS with GC) | laziness needs runtime |
| **V** | own | **→ C** | tiny | transpile-to-C approach |
| **Fortran/Ada** | own | LLVM/GCC | small | classic AOT languages |

Notice: **LLVM and C-transpilation dominate.** Almost nobody writes their own full x86-64 backend from scratch except hobbyists, Go, and Zig (which keep both options).

---

## 7. The honest truth: what's hard (after "hello world" works)

Getting `print(1+2)` to run natively is a weekend. A *real* language is years because of:

1. **Semantics breadth** — generics, closures, modules, pattern matching, traits/interfaces, operator overloading, macros. Each feature multiplies interactions with the rest (generic closures capturing mutable references...).
2. **The standard library** — 10x the compiler's effort. Collections, strings (Unicode!), I/O, filesystem, networking, time, math, testing framework, formatter, linter.
3. **Diagnostics** — great compilers (rustc, Elm) spend enormous effort on readable errors, spans, suggestions. Users judge a language by its error messages.
4. **Incremental compilation & build system** — a package manager (`cargo`, `zig build`), dependency graph, caching, reproducible builds.
5. **Debug info & tooling** — DWARF generation to make gdb/lldb work, profilers, LSP server for editors, formatter, playground.
6. **Optimization** — either use LLVM (free) or spend years on register allocation, inlining, escape analysis.
7. **Cross-platform correctness** — ABIs differ, struct layout rules differ, stack alignment bugs are subtle.
8. **Backward compatibility** — once people use v1, every syntax choice is forever (or you break them).
9. **Community/ecosystem** — the actual reason new languages succeed or die. Libraries, docs, tutorials, jobs.

Realistic estimates: a capable hobby language that compiles a useful subset natively = **3–12 months part-time** if you use C or LLVM as backend. A language with stdlib, package manager, docs and a small community = **3–10 person-years**. A Rust/C++-class language = **decades of person-years** (Rust has had hundreds of contributors for 15 years).

So the realistic paths are: (a) treat it as a deeply educational project, (b) target a niche where language design genuinely matters, (c) build a *transpiler* to an existing native language to borrow its whole ecosystem (Nim/V route).

---

## 8. Learning path & resources

**Start here (in order):**
1. **Crafting Interpreters** (craftinginterpreters.com, free online) — Bob Nystrom. The single best book on building languages; part III is a bytecode VM, the precursor to native.
2. **The demo file in this workspace** — the whole pipeline in ~370 lines of Python: lexer, parser, C backend, LLVM backend. Tweak it: add `if`/`while`, add a type checker, add strings.
3. **chibicc / 9cc** (GitHub, Rui Ueyama) — a C compiler in ~10k lines with a real x86-64 backend; the definitive "how do I emit machine code myself" walkthrough.
4. **LLVM Kaleidoscope tutorial** (llvm.org/docs/tutorial) — official "build a language on LLVM" tutorial; `llvmlite` examples mirror it.
5. **Writing a Compiler in Go** (Thorsten Ball) and **Writing an Interpreter in Go** — incremental, practical.
6. **Cranelift/QBE docs** — when you want a lighter backend than LLVM.
7. **"Engineering a Compiler"** (Cooper & Torczon) or the Dragon Book — the theory (SSA, register allocation) when you need it.
8. Read the sources: **Zig's self-hosted backend**, **rustc's MIR**, **tinycc** — real codebases showing every tradeoff.

**A concrete project ladder** for your own language:
1. Arithmetic expressions → C → native binary *(the demo)* ✅
2. Variables, assignment, `if`/`while`, comparisons
3. Functions with recursion + a type checker (int/float/bool/string)
4. Structs/arrays, pointers or references, manual allocation
5. Strings, a minimal stdlib, an `extern "C"` FFI to libc
6. Generics via monomorphization; error handling via `Result`-style enums
7. Second backend (LLVM), compiler flags, `--emit-asm`
8. Modules, a build tool, a formatter, an LSP
9. Borrow checking or GC, whichever your memory model needs

**Good target languages on the side:** build in Python/Rust/OCaml/Go for iteration speed; compile to C first; only write a machine backend after the language is stable (because front-end changes are 10x more frequent than backend needs).

---

## 9. The two other "native" meanings, briefly

**Writing native programs** (use, don't build): C (the lingua franca; every OS exposes a C ABI), C++ (large programs/games; Qt, RAII), Rust (safe systems; cargo makes it painless), Zig (modern C with comptime; excellent cross-compilation), Go (native binaries with batteries, GC included), Swift (Apple ecosystem), Kotlin/JNI (JVM's native escape hatch). If you want "just make fast native executables," **Rust or Zig** is the 2026 default recommendation; **C** remains essential for reading the world's code.

**Native apps** (mobile/desktop): iOS → Swift/SwiftUI/UIKit; Android → Kotlin + Jetpack Compose; Windows → C#/WinUI or C++/Win32; macOS → Swift/AppKit; cross-platform native UI → **Kotlin Multiplatform**, **SwiftUI+Compose**, or Rust (egui/iced/Tauri) and *native-first* frameworks like **Flutter** (renders its own UI; not truly platform-native). The tradeoff triangle: native feel & performance vs. code sharing vs. dev speed. "True native" here = platform widgets, platform languages, platform APIs — no webview, no JS bridge.

---

## 10. The demo, annotated — what to look at in `toy-compiler/toy_compiler.py`

```
Toy language subset:
    fn name(params) { ... }      functions
    let x = expr;                variables (64-bit ints)
    print(expr);                 prints via libc printf
    return expr;
    + - * /                      arithmetic, recursion, function calls
    (recursive descent parser, precedence climbing via layered grammar)
```

Pipeline in the file:
1. **`lex()`** — regex-based tokenizer (lines ~40–55)
2. **`Parser`** — recursive descent; `parse_expr → parse_term → parse_factor` encodes precedence (lines ~58–145)
3. **`gen_c()`** — Backend 1: emits C, compiles with `gcc -O2` → native ELF (lines ~148–190)
4. **`gen_llvm()`** — Backend 2: builds LLVM IR with `llvmlite`: i64 arithmetic, `alloca`/`load`/`store` for variables, `call i32 (i8*, ...) @printf` for printing (lines ~193–290)
5. **`run_llvm()`** — JIT-compiles the module with LLVM's MCJIT and *executes the native machine code* via ctypes, including a direct ctypes call into the compiled `add()` (lines ~292–315)
6. Output artifacts in `toy-compiler/`: `generated.c` (the transpiled C) and `toy_native` (the native ELF binary, verified by `file`)

Sample run output:
```
AST: [('fn', 'add', ...), ('fn', 'mul', ...), ('let', 'result', ...), ...]
BACKEND 1: ... ELF 64-bit LSB pie executable, x86-64 ...
42
20
BACKEND 2: LLVM IR ...
--- running JIT-compiled main() ---
42
20
direct call add(19, 23) = 42
```

**Exercises to level up the demo:** add `if`/`while` conditions with comparison ops (needs LLVM `icmp` + basic blocks/phis); add `float` type (double arithmetic + `%f`); add structs (LLVM struct types); replace the C backend with QBE or your own x86-64 emitter for `add`; add a type checker pass between parser and codegen. Each exercise teaches one stage of a real compiler end-to-end.
