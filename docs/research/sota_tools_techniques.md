# Under-constraint detection and scaling techniques for Noir/ACIR (2023 – Sept 2026)

Research-method note: arxiv.org, eprint.iacr.org, usenix.org, ndss-symposium.org, veridise.com, zksecurity blog, hackmd and diligence.security were **blocked by the sandbox egress proxy** for full-text fetch. Only raw.githubusercontent.com and the GitHub code-search API were reachable. So most paper-level facts below come from search-engine abstracts/snippets of the primary pages (URLs cited are the primary pages). Repo facts (Circuzz BUGS.md, Picus README, zkp-security-tools README, noir-lang/noir `regression_claude_*` tests) were read directly. Per-paper numbers that only appeared in snippets are marked as such where there is doubt.

---

## Q1. Under-constrained detection tools and their scaling tricks: which ones apply to ACIR?

### Takeaway
The methods that scale for under-constraint detection are: (1) **modular / per-component determinism with pre/post-conditions** (CIVER, which already verified ZisK circuits with 1M–5M+ constraints and explicitly accepts ACIR); (2) **better finite-field solving** (cvc5 Split/BitSplit for bitsums, the 2026 "orchestral" DPLL(T) solver from the CIVER group); (3) **cheap rule-based inference before SMT** (ConsCS inference rules plus a Binary Property Graph; AC4 dispatch by degree); and (4) **fuzzing with mutated witness computation** (zkFuzz, S&P'26), which already has a Noir/Brillig prototype. NAVe (Jan 2026) is the one direct competitor on ACIR+cvc5. It reports range checks as its hardest constraint type, which is the same bottleneck the researcher hit. Its team also found a **soundness bug in cvc5's finite-field split solver** (fixed Feb 2026), so the researcher needs to pin a cvc5 version that includes the fix.

### Cited Findings

**Picus / QED² (PLDI'23) and current Picus**
- Picus implements QED²: it checks uniqueness of signals (under-constraint) in ZKP circuits. Today it supports Circom, R1CS and gnark (`.sr1cs`), not ACIR. CLI options include `--solver cvc4|cvc5|z3` (cvc5 recommended), `--precondition <json>`, `--noprop` (disable propagation), `--nosolve`, `--strong` (strong safety) and `--selector counter|first` — [Picus README (raw GitHub)](https://github.com/Veridise/Picus)
- Veridise docs describe Picus as supporting Circom and other DSLs, "extensible to additional frameworks like Zirgen", with more coverage planned through the **LLZK** framework — [Veridise ZK tool page](https://veridise.com/tools/zk-tool/); [docs.veridise.com/picus](https://docs.veridise.com/picus)
- LLZK is Veridise's open-source ZK-circuit IR ("LLVM, but for ZK"), funded by an EF grant. It sits between DSL frontends and proving backends — [Veridise LLZK announcement](https://veridise.com/blog/veridise-announcements/veridise-secures-ethereum-foundation-grant-to-develop-llzk-a-new-intermediate-representation-ir/)
- The QED² paper is "Automated Detection of Under-Constrained Circuits in Zero-Knowledge Proofs" (PLDI'23) — [ePrint 2023/512](https://eprint.iacr.org/2023/512.pdf); [ACM DL](https://dl.acm.org/doi/abs/10.1145/3591282)

**NAVe (Noir ACIR formal Verifier), arXiv:2601.09372, submitted 14 Jan 2026, The Blockhouse Technology Ltd (TBTL), Oxford**
- NAVe formalizes a subset of ACIR in SMT-LIB and uses cvc5 to check whether Noir programs are properly constrained. It offers two encodings, integer arithmetic and cvc5's finite-field theory — [arXiv abs](https://arxiv.org/abs/2601.09372); [ResearchGate](https://www.researchgate.net/publication/399776888_Formally_Verifying_Noir_Zero_Knowledge_Programs_with_NAVe)
- Evaluated on 4 sets of Noir programs. Findings: constraints induced by opcodes like **range checks can significantly increase verification time**, and the two encodings are **complementary** (some programs are faster in one, some in the other). The tool is open source and "integrated into Nargo" — [arXiv abs / search abstract](https://arxiv.org/abs/2601.09372)
- While testing NAVe, TBTL found and fixed a **soundness bug in cvc5's finite-field split solver** (a misplaced overflow check that could make a verifier wrongly report a ZK program safe). The fix is cvc5 PR #12457, reviewed by Alex Ozdemir and merged into cvc5 main on **27 Feb 2026** — [TBTL HackMD](https://hackmd.io/@tbtl/BJ8ak2W9bl)

**Finite-field SMT improvements**
- "Satisfiability Modulo Finite Fields" (Ozdemir et al., CAV'23): a Gröbner-basis and triangular-decomposition decision procedure in cvc5 — [ePrint 2023/091](https://eprint.iacr.org/2023/091)
- "Split Gröbner Bases for Satisfiability Modulo Finite Fields" (CAV'24, Stanford + Veridise) uses several simpler Gröbner bases instead of one full basis. "BitSplit" is the instantiation optimised for **bitsums**, and it solves bitsum-heavy determinism benchmarks far faster than prior solvers with little overhead elsewhere — [ePrint 2024/572](https://eprint.iacr.org/2024/572); [Veridise blog](https://veridise.com/blog/zero-knowledge/satisfiability-modulo-finite-fields-unlocking-smt-for-zk-verification/)
- An SMT-LIB theory of finite fields (FFA) has been proposed for interoperability (Hader, Ozdemir et al., SMT'24) — [arXiv 2407.21169](https://arxiv.org/html/2407.21169v1)
- "An Effective Orchestral Approach to Satisfiability Modulo Prime Fields" (Isabel, Rodríguez-Carbonell, Rodríguez-Núñez, Rubio; arXiv 2604.26709, Apr 2026) is a DPLL(T) theory solver that orchestrates several modules with different completeness/efficiency trade-offs. Its prototype beats the state of the art on existing benchmarks and on new ones from arithmetic-circuit verification — [arXiv 2604.26709](https://arxiv.org/abs/2604.26709)

**CIVER (COSTA group, UCM Madrid)**
- CIVER verifies **weak safety (determinism)**. Beyond Circom it accepts circuits "given as a constraints system (in R1CS format, PLONK, **ACIR**, …)". It analyses the circuit **modularly** to scale and to localise the faulty part — [COSTA news: CIVER on ZisK](https://costa.fdi.ucm.es/web/news/CIVER_ZisK.html)
- Applied to ZisK recursion/aggregation circuits of **1M to 5M+ constraints**, where "other tools have shown to be unable to handle circuits of this size at once". It found **2 subtle soundness bugs**, identified the problematic components and produced a buggy instance — [COSTA news](https://costa.fdi.ucm.es/web/news/CIVER_ZisK.html)
- Paper: "Scalable Verification of Zero-Knowledge Protocols" (Isabel, Rodríguez-Núñez, Rubio) describes a modular technique based on transformation and deduction rules over polynomial equations in a prime field, using pre/post-conditions per component. It was applied to circomlib — [Semantic Scholar](https://www.semanticscholar.org/paper/Scalable-Verification-of-Zero-Knowledge-Protocols-Isabel-Rodr%C3%ADguez-N%C3%BA%C3%B1ez/886f4010722dd6894d739de38750c204599ecc45); code: [costa-group/circom_civer](https://github.com/costa-group/circom_civer)

**ConsCS (ICSE'25)**
- Three pieces: circuit **inference rules** that shrink the circuit and extract facts, a **Binary Property Graph (BPG)** reasoning engine, and domain-specific guidance for SMT on non-linear constraints. The snippet says this raises the SMT-query success rate "from 2.68%" (target figure not recovered) — [ICSE'25 page](https://conf.researchr.org/details/icse-2025/icse-2025-research-track/189/ConsCS-Effective-and-Efficient-Verification-of-Circom-Circuits); [ACM DL](https://dl.acm.org/doi/10.1109/ICSE55347.2025.00200)

**AC4**
- Models circuits as polynomial systems over finite fields, **classifies them by degree** and applies a specialised method per class. It reports improvements over halo2-analyzer — [arXiv 2403.15676](https://arxiv.org/pdf/2403.15676)

**ZKAP (USENIX Security'24)**
- Uses a **Circuit Dependence Graph (CDG)** abstraction with vulnerability patterns written as queries in a DSL. 9 detectors, 258 Circom circuits, 16.4% false-positive rate, detects over 98.6% of the vulnerabilities, 32 previously unknown vulnerabilities — [USENIX'24](https://www.usenix.org/conference/usenixsecurity24/presentation/wen); [ePrint 2023/190](https://eprint.iacr.org/2023/190)

**ZEQUAL (CAV 2025; Veridise/UT Austin)**
- Verifies **consistency** of Circom templates (constraints ⇔ witness computation) by combining static analysis with deductive verification. Lightweight static reasoning infers pairwise equivalences between array elements to simplify the **product program**, then it infers quantified array invariants. It verifies templates for **any instantiation**, with no manually crafted parameters. Queries go to Z3 over integers — [Springer](https://link.springer.com/chapter/10.1007/978-3-031-98668-0_16); [ePrint 2025/916](https://eprint.iacr.org/2025/916.pdf); [search snippet on Z3/integers](https://www.cs.utexas.edu/~isil/zequal.pdf)

**Coda (refinement types)**
- Coda is a statically typed ZK language with refinement types. It re-implemented 79 Circom circuits, found 6 previously unknown vulnerabilities, and discharges hard field lemmas via Coq plus a tactic library — [arXiv 2304.07648](https://arxiv.org/pdf/2304.07648); [ePrint 2023/547](https://eprint.iacr.org/2023/547)

**Halo2 / PLONKish**
- halo2-analyzer (SMT'23 workshop) uses abstract interpretation plus SMT to find unused gates/columns, assigned-but-unconstrained cells and under-constrained circuits — [ePrint 2023/1051](https://eprint.iacr.org/2023/1051); [Aarhus pure](https://pure.au.dk/portal/da/publications/automated-analysis-of-halo2-circuits/). No source on "Korrekt" was found.

**zkVM / tabular constraint systems (2025–2026)**
- ZIVER (ePrint 2025/2204) gives a circuit-irrelevant semantic model of tabular constraints (gate/lookup/permutation) with **inductive row-indexed reasoning that avoids expanding the full circuit**. It validates SP1 chips — [ePrint 2025/2204](https://eprint.iacr.org/2025/2204)
- "Efficient Branch-and-Bound Testing and Verification of zkVMs" (arXiv 2609.15020, Sept 2026) uses branch-and-bound lattice search with interval splitting over localised constraints to find under/over-constrained bugs — [arXiv 2609.15020](https://arxiv.org/pdf/2609.15020)

**zkFuzz (IEEE S&P'26; Takahashi et al.)**
- Formalises bugs as a **Trace-Constraint Consistency Test (TCCT)**: under-constraint means an invalid trace is accepted, over-constraint means a valid trace is rejected. It mutates the **witness-computation program** (not the constraints), guided by a **min-sum fitness function**, plus tailored input heuristics — [arXiv 2504.11961](https://arxiv.org/abs/2504.11961); [GitHub](https://github.com/Koukyosyumei/zkFuzz)
- On 452 real Circom circuits it found 85 bugs (59 zero-days, 39 confirmed, 14 fixed). Baselines were Circomspect, ZKAP, Picus (Z3 and cvc5) and ConsCS. zkFuzz reports precision 1.00 on several benchmarks, versus higher false-positive rates for Circomspect/ZKAP — [zkFuzz README](https://github.com/Koukyosyumei/zkFuzz); [paper](https://arxiv.org/pdf/2504.11961)
- **Noir prototype**: works on ACIR (constraints) and Brillig (witness computation). The mutation **rewrites the source operand of Brillig `Mov` instructions to read special memory regions that return random, correctly typed values**. This mutates witness computation without touching the constraints. No target selectors are implemented for Noir yet. It re-detected a previously reported real Noir bug. The README says zkFuzz "currently supports Circom" — [paper text via search snippet](https://arxiv.org/pdf/2504.11961); [README](https://github.com/Koukyosyumei/zkFuzz)
- zkCraft (arXiv 2602.00667, 2026) builds on TCCT. It uses R1CS-aware localisation, encodes candidate constraint edits into one "Row-Vortex" polynomial, and uses a "Violation IOP" instead of repeated solver calls. LLMs serve as deterministic mutation-template oracles. Evaluated on Circom only — [arXiv 2602.00667](https://arxiv.org/pdf/2602.00667)

**Other**
- "Sound Debloating of Redundant Checks in ZKML circuits" (arXiv 2609.10149, Sept 2026): up to **48.7% of constraints** in the evaluated ZKML circuits are well-formedness checks (range checks, sign lookups, division-remainder bounds, bit-decomposition validity) — [arXiv 2609.10149](https://arxiv.org/pdf/2609.10149)

### Inferences (applicability to ACIR / noir-determinism)
- **cvc5 version hygiene (urgent).** The adapter's `verified` verdicts use cvc5's FF solver. If the pinned `picus-smt`/cvc5 predates the Feb 27 2026 fix (PR #12457), some UNSAT results may be unsound. Check the cvc5 revision, re-run the corpus's `verified` rows with a fixed cvc5, and cross-check a sample with `--theory nia` / z3. That NAVe found this is a strong signal that cross-encoding/cross-solver checks belong in a publishable pipeline.
- **Bitsum/RANGE bottleneck.** NAVe independently reports that range checks dominate time, matching the adapter's timeouts on bit decompositions. Options:
  - Make sure the cvc5 split solver (`--ff-solver split`, BitSplit) is actually used.
  - Instead of expanding `RANGE(x,n)` into n bits, encode it abstractly as "x in [0,2^n)" plus a **uniqueness lemma**: the bits are unique given x, and x is unique if the bits are. This is sound for the uniqueness query because the bits of a fixed-known x are determined when n < field bits. This generalises the adapter's existing uniqueness-propagation lemmas.
  - Run a portfolio (FF vs NIA) per target, since NAVe reports the encodings are complementary.
- **Modularity à la CIVER.** ACIR is mostly flattened, but modularity boundaries can be recovered from (a) `#[fold]` functions, which stay separate ACIR circuits linked by `Call`; (b) debug-info call stacks mapping opcodes to Noir functions (not in the sanitized artifacts, but available from `nargo compile`); (c) repeated stdlib gadgets (to_le_bits, u64 div/mod, sha/poseidon wrappers), which can be summarised once and reused. A per-gadget determinism summary ("outputs unique given inputs, under precondition P") proven once and then used as an axiom would directly address the 20k-opcode library timeouts. CIVER already claims ACIR input, so it is **both a baseline to compare against and a tool to try directly** on the researcher's large circuits.
- **Pre-SMT inference (ConsCS/AC4).** The adapter's linear fixed-known propagation skips `mul_terms`. ConsCS-style rules (e.g. `x*(x-1)=0` ⇒ boolean; `a*b = 0 ∧ a ≠ 0` patterns; `inv*x = 1` ⇒ inv unique if x fixed) and a boolean/binary property graph could settle many targets without SMT. AC4's degree split suggests sending purely linear cones to a linear-algebra rank check (exact, polynomial time) and only the non-linear remainder to cvc5.
- **Cast-guard false candidates.** Picus's `--precondition` and CIVER's pre/post-conditions are the standard remedy. Encoding Noir ABI type ranges of inputs and known guard idioms as preconditions (and reporting them) could remove false candidates in a principled way.
- **zkFuzz vs the mutation search.** zkFuzz's Noir prototype mutates Brillig `Mov` operands, which is a finer granularity than the adapter's "move hint outputs, re-derive the rest". That may reach states where the honest hint crashes: mutating an intermediate `Mov` can skip the crashing path while outputs stay well-typed. zkFuzz has no Noir target selectors yet; the adapter's static "unpinned" pass and SMT cone could serve as those selectors. That combination looks publishable (see Q5).

### Gaps
- Full NAVe evaluation numbers (circuit sizes, timeouts, which 4 program sets, exact opcode coverage, whether it does self-composition or only specific properties) could not be read because arXiv was blocked.
- The ConsCS "2.68% → X%" figure and its benchmark sizes are not recovered.
- Whether CIVER's ACIR front end is public/maintained, and which ACIR opcodes it supports, is unverified. The only source is the COSTA news page.
- No source found for a tool literally named "Korrekt" or for a later "Picus v2" paper. Whether the orchestral solver is released is unknown.
- zkFuzz's "Bug 13 found in the latest Noir release, independently fixed by developers" appears only in a search snippet. Its precise nature is unknown.

