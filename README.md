# Toy-Compiler

A tiny language that compiles to **true native machine code** — no interpreter
inside the result. Built by Sebastian (SebNocturnal) as a working study for
what a native backend for [VOKADRA](https://github.com/sebnocturnal-crypto/VOKADRA)
would take.

## Run it

```
python3 toy-compiler/toy_compiler.py
```

Needs `gcc` for the C backend. The LLVM backend additionally needs
`pip install llvmlite`; without it, the C backend still runs and the
LLVM half reports the missing module.

## What it does

One tiny language (integer functions, `let`, `print`, arithmetic, calls),
compiled two ways from the same AST:

1. **C backend** — transpiles to C, compiles with gcc, produces a native
   ELF executable. Verified output: `42`, `20`. The binary is ~16 KB and
   `file` reports a standard x86-64 ELF — no Python, no VM.
2. **LLVM backend** — generates LLVM IR (the same IR Rust/Swift/Zig emit)
   and JIT-runs `main()` as native machine code.

`toy-compiler/generated.c` and `toy-compiler/run_output.txt` are the
checked-in evidence from a real run. `making-a-native-language.md` is the
full guide this demo illustrates: pipeline stages, AOT vs JIT vs
interpreter, and what "true native" actually means.

## What it proves — and what it doesn't

Proves: the pipeline works end to end. Lexer → parser → AST → C/LLVM →
machine code a CPU runs directly.

Doesn't prove: a full language compiles this easily. The toy has integers
only — no strings, arrays, closures, classes, games, or AI verbs, and no
runtime library. Those are exactly the hard parts a native VOKADRA backend
would have to carry. This repo is the seed and the map, not the finished
thing, and it doesn't claim otherwise.

## Honest labels

- The C path is a transpiler feeding gcc, not a from-scratch code generator.
- The LLVM path JITs; ahead-of-time object emission is future work.
- Speed claims: none. It's a correctness demo, not a benchmark.
