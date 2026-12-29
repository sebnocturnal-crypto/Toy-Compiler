#!/usr/bin/env python3
"""
A tiny programming language that compiles to TRUE NATIVE machine code,
via two different backends:

  Backend 1: Transpile to C  -> gcc -> native ELF executable
  Backend 2: Emit LLVM IR    -> llvmlite (LLVM) -> native machine code (JIT)

Toy language grammar:
    program := stmt*
    stmt    := "fn" IDENT "(" [IDENT ("," IDENT)*] ")" "{" stmt* "}"
             | "let" IDENT "=" expr ";"
             | "print" "(" expr ")" ";"
             | "return" expr ";"
    expr    := term (("+" | "-") term)*
    term    := factor (("*" | "/") factor)*
    factor  := NUMBER | IDENT | IDENT "(" [expr ("," expr)*] ")"
             | "(" expr ")" | "-" factor
"""

import re
import subprocess
import ctypes
import os

HERE = os.path.dirname(os.path.abspath(__file__))

TOY_SOURCE = """
fn add(a, b) {
    return a + b;
}
fn mul(a, b) {
    return a * b;
}
let result = add(20, 22);
print(result);
print(mul(add(2, 3), 4));
"""

# ---------------- Lexer ----------------
TOKEN_RE = re.compile(r"""
    (?P<num>\d+)
  | (?P<ident>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<sym>[(){};,=+\-*/])
  | (?P<ws>\s+)
""", re.VERBOSE)

KEYWORDS = {"fn", "let", "print", "return"}

def lex(src):
    tokens = []
    for m in TOKEN_RE.finditer(src):
        kind = m.lastgroup
        if kind == "ws":
            continue
        val = m.group()
        if kind == "ident" and val in KEYWORDS:
            kind = val  # keyword token
        tokens.append((kind, val))
    tokens.append(("eof", ""))
    return tokens

# ---------------- Parser (recursive descent) ----------------
class Parser:
    def __init__(self, tokens):
        self.toks = tokens
        self.pos = 0

    def peek(self):
        return self.toks[self.pos]

    def next(self):
        t = self.toks[self.pos]
        self.pos += 1
        return t

    def expect(self, kind, val=None):
        t = self.next()
        if t[0] != kind or (val is not None and t[1] != val):
            raise SyntaxError(f"expected {kind} {val or ''}, got {t}")
        return t

    def parse_program(self):
        stmts = []
        while self.peek()[0] != "eof":
            stmts.append(self.parse_stmt())
        return stmts

    def parse_stmt(self):
        kind, val = self.peek()
        if kind == "fn":
            self.next()
            name = self.expect("ident")[1]
            self.expect("sym", "(")
            params = []
            if self.peek() != ("sym", ")"):
                params.append(self.expect("ident")[1])
                while self.peek() == ("sym", ","):
                    self.next()
                    params.append(self.expect("ident")[1])
            self.expect("sym", ")")
            self.expect("sym", "{")
            body = []
            while self.peek() != ("sym", "}"):
                body.append(self.parse_stmt())
            self.expect("sym", "}")
            return ("fn", name, params, body)
        if kind == "let":
            self.next()
            name = self.expect("ident")[1]
            self.expect("sym", "=")
            expr = self.parse_expr()
            self.expect("sym", ";")
            return ("let", name, expr)
        if kind == "print":
            self.next()
            self.expect("sym", "(")
            expr = self.parse_expr()
            self.expect("sym", ")")
            self.expect("sym", ";")
            return ("print", expr)
        if kind == "return":
            self.next()
            expr = self.parse_expr()
            self.expect("sym", ";")
            return ("return", expr)
        raise SyntaxError(f"unexpected token {self.peek()}")

    def parse_expr(self):
        node = self.parse_term()
        while self.peek() in (("sym", "+"), ("sym", "-")):
            op = self.next()[1]
            rhs = self.parse_term()
            node = ("binop", op, node, rhs)
        return node

    def parse_term(self):
        node = self.parse_factor()
        while self.peek() in (("sym", "*"), ("sym", "/")):
            op = self.next()[1]
            rhs = self.parse_factor()
            node = ("binop", op, node, rhs)
        return node

    def parse_factor(self):
        kind, val = self.peek()
        if kind == "num":
            self.next()
            return ("num", int(val))
        if kind == "ident":
            self.next()
            if self.peek() == ("sym", "("):
                self.next()
                args = []
                if self.peek() != ("sym", ")"):
                    args.append(self.parse_expr())
                    while self.peek() == ("sym", ","):
                        self.next()
                        args.append(self.parse_expr())
                self.expect("sym", ")")
                return ("call", val, args)
            return ("var", val)
        if (kind, val) == ("sym", "("):
            self.next()
            node = self.parse_expr()
            self.expect("sym", ")")
            return node
        if (kind, val) == ("sym", "-"):
            self.next()
            return ("binop", "-", ("num", 0), self.parse_factor())
        raise SyntaxError(f"unexpected token {self.peek()}")

# ---------------- Backend 1: transpile to C ----------------
def gen_c(stmts):
    fns = [s for s in stmts if s[0] == "fn"]
    top = [s for s in stmts if s[0] != "fn"]
    lines = ["#include <stdio.h>", ""]
    for _, name, params, _ in fns:  # prototypes first, so calls resolve
        sig = ", ".join(f"long {p}" for p in params) or "void"
        lines.append(f"long {name}({sig});")
    lines.append("")
    for _, name, params, body in fns:
        sig = ", ".join(f"long {p}" for p in params) or "void"
        lines.append(f"long {name}({sig}) {{")
        for s in body:
            lines.append("    " + gen_c_stmt(s))
        lines.append("}")
        lines.append("")
    lines.append("int main(void) {")
    for s in top:
        lines.append("    " + gen_c_stmt(s))
    lines.append("    return 0;")
    lines.append("}")
    return "\n".join(lines) + "\n"

def gen_c_stmt(s):
    if s[0] == "let":
        return f"long {s[1]} = {gen_c_expr(s[2])};"
    if s[0] == "print":
        return f'printf("%lld\\n", (long long)({gen_c_expr(s[1])}));'
    if s[0] == "return":
        return f"return {gen_c_expr(s[1])};"
    raise ValueError(s)

def gen_c_expr(e):
    if e[0] == "num":
        return str(e[1])
    if e[0] == "var":
        return e[1]
    if e[0] == "binop":
        return f"({gen_c_expr(e[2])} {e[1]} {gen_c_expr(e[3])})"
    if e[0] == "call":
        return f"{e[1]}({', '.join(gen_c_expr(a) for a in e[2])})"
    raise ValueError(e)

# ---------------- Backend 2: emit LLVM IR ----------------
def gen_llvm(stmts):
    from llvmlite import ir
    from llvmlite import binding as llvm

    i64 = ir.IntType(64)
    i32 = ir.IntType(32)
    i8 = ir.IntType(8)

    module = ir.Module(name="toy")
    module.triple = llvm.get_default_triple()

    # declare printf (variadic C function)
    printf_ty = ir.FunctionType(i32, [ir.PointerType(i8)], var_arg=True)
    printf = ir.Function(module, printf_ty, name="printf")

    # format string "%lld\n" as a private global constant
    fmt_bytes = bytearray(b"%lld\n\x00")
    fmt_ty = ir.ArrayType(i8, len(fmt_bytes))
    fmt = ir.GlobalVariable(module, fmt_ty, name="fmt")
    fmt.linkage = "private"
    fmt.global_constant = True
    fmt.initializer = ir.Constant(fmt_ty, fmt_bytes)

    fns = {s[1]: s for s in stmts if s[0] == "fn"}
    top = [s for s in stmts if s[0] != "fn"]

    # create function objects first so calls can resolve each other
    func_objs = {}
    for name, s in fns.items():
        ty = ir.FunctionType(i64, [i64] * len(s[2]))
        func_objs[name] = ir.Function(module, ty, name=name)
    main_fn = ir.Function(module, ir.FunctionType(i64, []), name="main")
    func_objs["main"] = main_fn

    def gen_expr(b, e, env):
        if e[0] == "num":
            return ir.Constant(i64, e[1])
        if e[0] == "var":
            return b.load(env[e[1]])
        if e[0] == "binop":
            l = gen_expr(b, e[2], env)
            r = gen_expr(b, e[3], env)
            op = e[1]
            if op == "+":
                return b.add(l, r)
            if op == "-":
                return b.sub(l, r)
            if op == "*":
                return b.mul(l, r)
            if op == "/":
                return b.sdiv(l, r)
        if e[0] == "call":
            args = [gen_expr(b, a, env) for a in e[2]]
            return b.call(func_objs[e[1]], args)
        raise ValueError(e)

    def gen_stmt(b, s, env):
        if s[0] == "let":
            v = gen_expr(b, s[2], env)
            slot = b.alloca(i64, name=s[1])
            b.store(v, slot)
            env[s[1]] = slot
        elif s[0] == "print":
            v = gen_expr(b, s[1], env)
            fmt_ptr = b.bitcast(fmt, ir.PointerType(i8))
            b.call(printf, [fmt_ptr, v])
        elif s[0] == "return":
            b.ret(gen_expr(b, s[1], env))
        else:
            raise ValueError(s)

    def gen_body(fn_obj, params, body_stmts):
        block = fn_obj.append_basic_block(name="entry")
        b = ir.IRBuilder(block)
        env = {}
        for p, arg in zip(params, fn_obj.args):  # spill params into allocas
            slot = b.alloca(i64, name=p)
            b.store(arg, slot)
            env[p] = slot
        for s in body_stmts:
            gen_stmt(b, s, env)
        if not body_stmts or body_stmts[-1][0] != "return":
            b.ret(ir.Constant(i64, 0))

    for name, s in fns.items():
        gen_body(func_objs[name], s[2], s[3])
    gen_body(main_fn, [], top)
    return module

def run_llvm(module):
    from llvmlite import binding as llvm

    # (modern LLVM/llvmlite initializes automatically, but registering native
    #  targets explicitly is still required before looking one up)
    llvm.initialize_native_target()
    llvm.initialize_native_asmprinter()
    mod = llvm.parse_assembly(str(module))
    mod.verify()
    target = llvm.Target.from_default_triple()
    tm = target.create_target_machine()
    engine = llvm.create_mcjit_compiler(mod, tm)
    engine.finalize_object()

    print("--- running JIT-compiled main() (native machine code) ---")
    main_addr = engine.get_function_address("main")
    main = ctypes.CFUNCTYPE(ctypes.c_longlong)(main_addr)
    main()

    add_addr = engine.get_function_address("add")
    add = ctypes.CFUNCTYPE(ctypes.c_longlong, ctypes.c_longlong, ctypes.c_longlong)(add_addr)
    print(f"direct call add(19, 23) = {add(19, 23)}")

# ---------------- Driver ----------------
def main():
    tokens = lex(TOY_SOURCE)
    ast = Parser(tokens).parse_program()
    print("AST:", ast)
    print()

    # ---- Backend 1: C transpilation -> gcc -> native binary ----
    c_code = gen_c(ast)
    c_path = os.path.join(HERE, "generated.c")
    exe_path = os.path.join(HERE, "toy_native")
    with open(c_path, "w") as f:
        f.write(c_code)
    subprocess.run(["gcc", "-O2", "-o", exe_path, c_path], check=True)

    print("=" * 60)
    print("BACKEND 1: transpiled to C, compiled with gcc -> native ELF")
    print("=" * 60)
    print(c_code)
    out = subprocess.run([exe_path], capture_output=True, text=True)
    print("--- output of the native binary ---")
    print(out.stdout, end="")
    file_out = subprocess.run(["file", exe_path], capture_output=True, text=True)
    print("--- what the binary actually is ---")
    print(file_out.stdout.strip())
    print()

    # ---- Backend 2: LLVM IR -> native machine code (JIT) ----
    module = gen_llvm(ast)
    print("=" * 60)
    print("BACKEND 2: LLVM IR (this is what Rust/Swift/Zig generate)")
    print("=" * 60)
    print(str(module))
    run_llvm(module)

if __name__ == "__main__":
    main()
