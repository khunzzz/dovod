"""Read the BN254 MsgpackCompact subset used by the independent checker."""

import base64
import gzip
import io
import json
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path

import msgpack

P = 21888242871839275222246405745257275088548364400416034343698204186575808495617
MIB = 1024 * 1024


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def distinct(pairs):
    result = {}
    for key, value in pairs:
        require(isinstance(key, str) and key not in result, "invalid or repeated key")
        result[key] = value
    return result


def read(path, size):
    with Path(path).open("rb") as stream:
        raw = stream.read(size + 1)
    require(len(raw) <= size, "input too large")
    obj = json.loads(raw, object_pairs_hook=distinct)
    require(isinstance(obj, dict), "expected a JSON object")
    return obj, sha256(raw).hexdigest()


def seq(x, size=None):
    require(type(x) is list and (size is None or len(x) == size), "invalid ACIR tuple")
    return x


def tag(x):
    require(type(x) is dict and len(x) == 1, "invalid ACIR variant")
    return next(iter(x.items()))


def number(x):
    require(type(x) is int and 0 <= x < 2**32, "invalid u32")
    return x


def scalar(x):
    require(type(x) is bytes and len(x) == 32, "invalid coefficient")
    n = int.from_bytes(x, "big")
    require(n < P, "noncanonical scalar")
    return n


@dataclass
class Circuit:
    digest: str
    inputs: set
    outputs: set
    wires: set = field(default_factory=set)
    rows: list = field(default_factory=list)
    bounds: dict = field(default_factory=dict)
    functions: list = field(default_factory=list)

    def wire(self, w):
        self.wires.add(number(w))
        return w

    def arg(self, arg):
        kind, x = tag(arg)
        if kind == "Constant":
            scalar(x)
            return None
        require(kind == "Witness", "invalid function input")
        return self.wire(x)

    def polynomial(self, expr):
        # A monomial is a sorted tuple. The empty tuple stands for one.
        quadratic, linear, constant = seq(expr, 3)
        terms = {(): scalar(constant)}
        for degree, group in [(2, quadratic), (1, linear)]:
            for term in seq(group):
                k, *wires = seq(term, degree + 1)
                m = tuple(sorted(self.wire(w) for w in wires))
                terms[m] = (terms.get(m, 0) + scalar(k)) % P
        return {m: k for m, k in terms.items() if k}

    def hint(self, body):
        # Keep the inventory. No hint values or constraints enter the proof.
        _, args, out, predicate = seq(body, 4)
        self.polynomial(predicate)
        for arg in seq(args):
            kind, value = tag(arg)
            if kind == "Single":
                self.polynomial(value)
            elif kind == "Array":
                for expr in seq(value):
                    self.polynomial(expr)
            else:
                require(kind == "MemoryArray", "unknown Brillig input")
        for item in seq(out):
            kind, value = tag(item)
            require(kind in ("Simple", "Array"), "unknown Brillig output")
            for w in [value] if kind == "Simple" else seq(value):
                self.wire(w)

    def opcode(self, op, memories):
        kind, body = tag(op)
        if kind == "AssertZero":
            self.rows.append(self.polynomial(body))
        elif kind == "BlackBoxFuncCall":
            name, args = tag(body)
            if name == "RANGE":
                arg, bits = seq(args, 2)
                w = self.arg(arg)
                require(number(bits) <= 254, "unsupported range")
                if w is not None:
                    self.bounds[w] = min(self.bounds.get(w, P - 1), (1 << bits) - 1)
            elif name in ("AND", "XOR"):
                left, right, bits, out = seq(args, 4)
                require(1 <= number(bits) < 254, "invalid bitwise width")
                inputs = {self.arg(left), self.arg(right)} - {None}
                outputs = {self.wire(out)}
                self.functions.append((inputs, outputs))
                # The word width constrains both operands even when the
                # compiler omits a separate RANGE after an integer cast.
                for w in inputs | outputs:
                    self.bounds[w] = min(self.bounds.get(w, P - 1), (1 << bits) - 1)
            elif name == "EcdsaSecp256r1":
                # Inventory only. In particular the flag can disable a relation.
                x, y, signature, message, flag, out = seq(args, 6)
                for values, size in [(x, 32), (y, 32), (signature, 64), (message, 32)]:
                    for v in seq(values, size):
                        self.arg(v)
                self.arg(flag)
                self.wire(out)
            elif name == "RecursiveAggregation":
                # Inventory only. Dropping this constraint enlarges the
                # solution set. No equality follows from the proof or flag.
                key, proof, public, digest, kind, predicate = seq(args, 6)
                for group in (key, proof, public):
                    for v in seq(group):
                        self.arg(v)
                self.arg(digest)
                number(kind)
                self.arg(predicate)
            elif name == "Sha256Compression":
                # Congruence of an opaque total function, with BOTH groups.
                block, state, dst = seq(args, 3)
                inputs = {self.arg(v) for v in seq(block, 16) + seq(state, 8)} - {None}
                outputs = {self.wire(w) for w in seq(dst, 8)}
                self.functions.append((inputs, outputs))
            else:
                require(name == "Poseidon2Permutation", "unsupported built-in function")
                src, dst = seq(args, 2)
                inputs = {self.arg(v) for v in seq(src, 4)} - {None}
                outputs = {self.wire(w) for w in seq(dst, 4)}
                self.functions.append((inputs, outputs))
        elif kind == "BrilligCall":
            self.hint(body)
        elif kind == "MemoryInit":
            block, slots, mode = seq(body, 3)
            require(
                number(block) not in memories and mode in ("Memory", "ReturnData"),
                "unsupported memory block",
            )
            contents = {self.wire(w) for w in seq(slots)}
            # Negative IDs denote equality of immutable block versions.
            # ACIR witness IDs are u32, so versions never become targets.
            version = -1 - len(self.functions)
            memories[block] = version if contents else None
            self.functions.append((contents, {version}))
            if mode == "ReturnData":
                self.outputs.update(contents)
        elif kind == "MemoryOp":
            block, access = seq(body, 2)
            write, index, result = seq(access, 3)
            version = memories.get(number(block))
            require(type(write) is bool and version is not None, "invalid memory operation")
            src = {version, self.wire(index)}
            value = self.wire(result)
            if write:
                # Both the address and the stored value must agree.
                new = -1 - len(self.functions)
                self.functions.append((src | {value}, {new}))
                memories[block] = new
            else:
                self.functions.append((src, {value}))
        else:
            raise ValueError("unsupported ACIR opcode")


def load(path, large=False):
    scale = 2 if large else 1
    art, digest = read(path, scale * 8 * MIB)
    require("bytecode" in art and "functions" not in art, "expected standalone artifact")
    compressed = base64.b64decode(art["bytecode"], validate=True)
    with gzip.GzipFile(fileobj=io.BytesIO(compressed)) as stream:
        raw = stream.read(scale * 48 * MIB + 1)
    require(len(raw) <= scale * 48 * MIB and raw[:1] == b"\x03", "expected MsgpackCompact ACIR")
    program = msgpack.unpackb(
        raw[1:], raw=False, object_pairs_hook=distinct, max_array_len=1_000_000, max_map_len=4096
    )
    definitions, _ = seq(program, 2)
    name, ops, private, public, returns, _ = seq(seq(definitions, 1)[0], 6)
    require(isinstance(name, str) and len(seq(ops)) <= scale * 300_000, "unsupported circuit")
    priv, pub, outputs = [{number(w) for w in seq(values)} for values in (private, public, returns)]
    require(priv.isdisjoint(pub), "overlapping inputs")
    c = Circuit(digest, priv | pub, outputs)
    memories = {}
    for op in ops:
        c.opcode(op, memories)
    c.wires.update(c.inputs | c.outputs)
    return c
