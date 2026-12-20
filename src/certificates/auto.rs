//! Positive-only portfolio. All attempts share a byte snapshot and one input policy.
use super::{command, statement::Problem, synthesis};
use super::{
    command::{Claim, read},
    local, statement,
};
use crate::{
    cli::{CliFixedMode, CliOutputFormat, ProveArgs},
    translate::{self, AcirModel, ModelOptions},
    weighted::MAX_BYTES,
};
use acir::{FieldElement as F, circuit::Program, native_types::Witness};
use color_eyre::eyre::{Result, ensure};
use serde::Serialize;
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::{collections::BTreeSet, fmt::Arguments, time::Instant};

pub(super) struct Trace {
    level: u8,
    start: Instant,
}
impl Trace {
    pub(super) fn log(&self, level: u8, stage: &str, detail: Arguments<'_>) {
        if self.level >= level {
            if self.level >= 3 {
                eprint!("+{:>7.2}ms ", self.start.elapsed().as_secs_f64() * 1000.0);
            }
            eprintln!("[{stage}] {detail}");
        }
    }
}

#[derive(Serialize)]
pub(super) struct Output {
    pub(super) program: usize,
    circuit: usize,
    witness: u32,
    status: &'static str,
    method: &'static str,
    #[serde(skip_serializing_if = "Option::is_none")]
    proof: Option<Value>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(super) local_ref: Option<local::LocalRef>,
}

fn arithmetic(
    bytes: &[u8],
    acir: &Program<F>,
    mut claim: Claim,
    trace: &Trace,
) -> Result<Option<(&'static str, super::Proof)>> {
    let w = Witness(claim.witness);
    let c = &acir.functions[claim.circuit];
    let flat = match Problem::bind(bytes, acir, &claim) {
        Ok(p) => p,
        Err(e) => {
            trace.log(3, "polynomial", format_args!("w{} skipped: {e:#}", w.0));
            return Ok(None);
        }
    };
    let inputs = c
        .circuit_arguments()
        .into_iter()
        .map(crate::translate::signal_for)
        .collect();
    trace.log(2, "quadratic", format_args!("w{}", w.0));
    if let Some(factors) = crate::translate::quadratic::prove(c, &inputs, &[w]).get(&w) {
        let step = super::scan_import::from_factors(&flat, factors)?;
        trace.log(
            3,
            "quadratic",
            format_args!("w{} factors={}", w.0, factors.len()),
        );
        return Ok(Some(("quadratic", command::checked(&flat, vec![step])?)));
    }
    trace.log(
        3,
        "quadratic",
        format_args!("w{} no identity within limits", w.0),
    );
    let order = synthesis::composition::order(&flat);
    for degree in 2..=4 {
        claim.degree = degree;
        for via in std::iter::once(order.as_slice()).chain((!order.is_empty()).then_some(&[][..])) {
            claim.via = via.to_vec();
            trace.log(
                2,
                "polynomial",
                format_args!("w{} degree={degree} via={via:?}", w.0),
            );
            let attempt = Problem::bind(bytes, acir, &claim)
                .and_then(|problem| command::checked(&problem, synthesis::prove(&problem)?));
            match attempt {
                Ok(proof) => return Ok(Some(("polynomial", proof))),
                Err(e) => trace.log(3, "polynomial", format_args!("w{}: {e:#}", w.0)),
            }
        }
    }
    Ok(None)
}

// The isolated backend requests no assignments. A slice only removes constraints:
// only UNSAT proves uniqueness, even when the slice covers the entire component.
fn prove_smt(model: &AcirModel, target: Witness, trace: &Trace) -> Result<bool> {
    let backend = crate::backend::Engine::Cvc5Ff.window();
    for (phase, timeout) in [("window", 300), ("slice", 1000), ("component", 5000)] {
        let slice = match phase {
            "window" => model.local_window(target, 2),
            "slice" => model.target_constraints_at(target, 0),
            _ => model.target_constraints_at(target, usize::MAX),
        };
        let rows = slice.orig.len();
        let exact = slice.is_exact;
        if rows > 4096 || (phase == "window" && rows > 64) || rows == 0 {
            trace.log(
                3,
                "smt",
                format_args!("w{} {phase} skipped: rows={rows}", target.0),
            );
        } else {
            trace.log(
                2,
                "smt",
                format_args!(
                    "w{} cvc5/ff {phase} rows={rows} budget={timeout}ms",
                    target.0
                ),
            );
            let query = model.query(target, slice);
            trace.log(
                4,
                "query",
                format_args!(
                    "w{}: x{} != y{} under {phase} constraints (equal inputs)",
                    target.0, query.target, query.target
                ),
            );
            if matches!(backend.solve(query, timeout)?, crate::model::Answer::Unsat) {
                trace.log(3, "smt", format_args!("w{} {phase} UNSAT", target.0));
                return Ok(true);
            }
            trace.log(3, "smt", format_args!("w{} {phase} inconclusive", target.0));
        }
        if exact && phase != "window" {
            break;
        }
    }
    Ok(false)
}

// The fallback abstraction works at function granularity. A malformed
// occurrence must not inherit the summary of a different occurrence.
fn established_calls(
    c: &acir::circuit::Circuit<F>,
    program: &Program<F>,
    proved: &BTreeSet<u32>,
) -> BTreeSet<u32> {
    let mut calls = BTreeSet::new();
    let mut invalid = BTreeSet::new();
    for op in &c.opcodes {
        let acir::circuit::Opcode::Call {
            id,
            inputs,
            outputs,
            ..
        } = op
        else {
            continue;
        };
        let key = id.as_usize() as u32;
        if !proved.contains(&key) {
            continue;
        }
        let callee = &program.functions[id.as_usize()];
        if callee.private_parameters.len() + callee.public_parameters.0.len() != inputs.len()
            || callee.return_values.0.len() != outputs.len()
        {
            invalid.insert(key);
        }
        calls.insert(key);
    }
    calls.retain(|key| !invalid.contains(key));
    calls
}

pub(crate) fn run(args: ProveArgs) -> Result<()> {
    let trace = Trace {
        level: args.verbose,
        start: Instant::now(),
    };
    trace.log(
        1,
        "load",
        format_args!(
            "{} fixed=all-params targets=returns",
            args.artifact.display()
        ),
    );
    let bytes = read(&args.artifact, 8 * MAX_BYTES, false)?;
    let digest = format!(
        "{:064x}",
        num_bigint::BigUint::from_bytes_be(&Sha256::digest(&bytes))
    );
    let mut outputs = Vec::new();
    let mut nodes = Vec::new();
    for (program, data) in statement::programs(&bytes)?.iter().enumerate() {
        let (acir, polynomial_size) = statement::decode_data(data, 48 * MAX_BYTES as u64)?;
        ensure!(
            !acir.functions.is_empty(),
            "program {program} has no circuits"
        );
        let mut graph = local::Graph::default();
        let mut proved = BTreeSet::new();
        for circuit in local::order(&acir) {
            let c = &acir.functions[circuit];
            trace.log(
                1,
                "circuit",
                format_args!(
                    "p{program}/c{circuit} opcodes={} returns={}",
                    c.opcodes.len(),
                    c.return_values.0.len()
                ),
            );
            ensure!(
                c.public_parameters.0.is_disjoint(&c.private_parameters),
                "overlapping parameter sets"
            );
            if c.return_values.0.is_empty() {
                continue;
            }
            let mut model = None;
            let mut complete = true;
            for (position, w) in c.return_values.0.iter().enumerate() {
                let witness = w.0;
                let claim = Claim {
                    artifact: args.artifact.clone(),
                    program,
                    circuit,
                    witness,
                    fixed: CliFixedMode::AllParams,
                    via: Vec::new(),
                    compose: false,
                    degree: 2,
                    profile: Vec::new(),
                };
                if trace.level >= 4 {
                    super::math::goal(&trace, &claim, c);
                }
                trace.log(2, "local", format_args!("w{witness}"));
                let mut out = Output {
                    program,
                    circuit,
                    witness,
                    status: "unknown",
                    method: "none",
                    proof: None,
                    local_ref: None,
                };
                if position == 0 {
                    trace.log(
                        3,
                        "plan",
                        format_args!(
                            "p{program}/c{circuit} shared local steps for {} returns",
                            c.return_values.0.len()
                        ),
                    );
                    if let Err(e) = graph.build(
                        circuit,
                        &acir,
                        claim.fixed,
                        None,
                        (trace.level >= 4).then_some(&trace),
                    ) {
                        trace.log(3, "local", format_args!("c{circuit}: {e:#}"));
                    }
                }
                match graph.proof(&claim, &digest, Some(&trace)) {
                    Ok(proof) => {
                        trace.log(
                            3,
                            "replay",
                            format_args!(
                                "w{witness} {} steps={} shared=c{circuit}",
                                proof.schema,
                                proof.steps.len()
                            ),
                        );
                        if args.shared {
                            out.local_ref = Some(local::LocalRef::new(&proof));
                        } else if matches!(args.format, CliOutputFormat::Json) {
                            out.proof = Some(serde_json::to_value(proof)?);
                        }
                        out.status = "verified";
                        out.method = "local";
                    }
                    Err(e) => trace.log(3, "local", format_args!("w{witness}: {e:#}")),
                }
                if out.method == "none" && !polynomial_size {
                    trace.log(
                        3,
                        "skip",
                        format_args!("w{witness} polynomial: expanded ACIR exceeds 8 MiB"),
                    );
                }
                if out.method == "none"
                    && polynomial_size
                    && let Some((method, proof)) = arithmetic(&bytes, &acir, claim, &trace)?
                {
                    trace.log(
                        3,
                        "replay",
                        format_args!("w{witness} steps={}", proof.steps.len()),
                    );
                    if trace.level >= 4 {
                        super::math::identity(&trace, c, &proof);
                    }
                    out.method = method;
                    out.proof = Some(serde_json::to_value(proof)?);
                    out.status = "verified";
                }
                if out.method == "none" {
                    let m: &mut AcirModel = model.get_or_insert_with(|| {
                        trace.log(
                            1,
                            "propagation",
                            format_args!("p{program}/c{circuit} max_range_bits=16"),
                        );
                        let calls = established_calls(c, &acir, &proved);
                        translate::build_model_with_calls(
                            c,
                            ModelOptions {
                                max_range_bits: 16,
                                ..Default::default()
                            },
                            &calls,
                        )
                    });
                    trace.log(
                        3,
                        "propagation",
                        format_args!(
                            "w{witness} known={} omitted={} abstracted={}",
                            m.fixed_known_signals.len(),
                            m.unsupported_reasons.len(),
                            m.abstracted_reasons.len()
                        ),
                    );
                    if m.unsupported_for_target(*w)
                        .iter()
                        .any(|issue| issue.blocks(c))
                    {
                        out.method = "unsupported";
                    } else if m.is_trivially_determined(*w) {
                        out.status = "verified";
                        out.method = "propagation";
                    } else if prove_smt(m, *w, &trace)? {
                        m.mark_determined(translate::signal_for(*w));
                        out.status = "verified";
                        out.method = "smt";
                    }
                }
                if out.status == "verified" {
                    let source = if out.method == "local" || out.proof.is_some() {
                        "checked certificate"
                    } else {
                        "no portable certificate"
                    };
                    trace.log(
                        4,
                        "conclusion",
                        format_args!(
                            "w{witness}(left) = w{witness}(right) for equal inputs ({}; {source})",
                            out.method
                        ),
                    );
                }
                if out.method == "local" || out.proof.is_some() {
                    trace.log(
                        3,
                        "skip",
                        format_args!("w{witness} remaining methods: checked certificate"),
                    );
                } else if out.method == "propagation" {
                    trace.log(
                        3,
                        "skip",
                        format_args!("w{witness} SMT: already determined"),
                    );
                }
                if !args.shared && matches!(args.format, CliOutputFormat::Human) {
                    out.proof = None;
                }
                trace.log(
                    2,
                    "result",
                    format_args!("w{witness} {} ({})", out.status, out.method),
                );
                complete &= out.status == "verified";
                outputs.push(out);
            }
            // Transfer only full signatures with valid positional input layout.
            if complete
                && circuit != 0
                && c.circuit_arguments()
                    .iter()
                    .enumerate()
                    .all(|(i, w)| w.0 as usize == i)
            {
                proved.insert(circuit as u32);
            }
        }
        if args.shared {
            nodes.extend(graph.into_nodes(program));
        }
    }
    outputs.sort_by_key(|o| (o.program, o.circuit, o.witness));
    let verified = outputs.iter().filter(|o| o.status == "verified").count();
    let total = outputs.len();
    let status = if total == 0 {
        "no_outputs"
    } else if verified == total {
        "verified"
    } else {
        "unknown"
    };
    trace.log(1, "summary", format_args!("{verified}/{total} {status}"));
    if args.shared {
        local::Report {
            artifact_sha256: digest,
            outputs,
            nodes,
            status,
            verified,
            total,
        }
        .print(args.pack_deps)?;
    } else {
        match args.format {
            CliOutputFormat::Human => {
                println!("returns (all-params): {verified}/{total} — {status}");
                for o in &outputs {
                    println!(
                        "  p{}/c{}/w{}: {} ({})",
                        o.program, o.circuit, o.witness, o.status, o.method
                    );
                }
            }
            CliOutputFormat::Json => println!(
                "{}",
                serde_json::json!({"schema":"dovod-prove-v1","scope":"returns","fixed":"all-params","artifact_sha256":digest,"status":status,"verified":verified,"total":total,"outputs":outputs})
            ),
        }
    }
    if status != "verified" {
        use std::io::Write;
        std::io::stdout().flush()?;
        std::process::exit(2);
    }
    Ok(())
}
