//! One replay over all ACIR targets. Strong requires every target, while
//! coverage binds the exact nonempty set established by the supplied steps.
//! Dependencies supply only return implications at equal call arguments.
use super::*;
use crate::certificates::command::FunctionArgs;
use crate::report::{COVERAGE_SCHEMA_VERSION, STRONG_SCHEMA_VERSION};

const COVERAGE_V9: &str = "dovod-coverage-bn254-v9";
const STRONG_V10: &str = "dovod-strong-bn254-v10";
const COVERAGE_V8: &str = "dovod-coverage-bn254-v8";
const STRONG_V9: &str = "dovod-strong-bn254-v9";
const COVERAGE_V7: &str = "dovod-coverage-bn254-v7";
const STRONG_V8: &str = "dovod-strong-bn254-v8";
const COVERAGE_V6: &str = "dovod-coverage-bn254-v6";
const STRONG_V7: &str = "dovod-strong-bn254-v7";
const COVERAGE_V5: &str = "dovod-coverage-bn254-v5";
const STRONG_V6: &str = "dovod-strong-bn254-v6";
const COVERAGE_V4: &str = "dovod-coverage-bn254-v4";
const STRONG_V5: &str = "dovod-strong-bn254-v5";
const COVERAGE_V3: &str = "dovod-coverage-bn254-v3";
const STRONG_V4: &str = "dovod-strong-bn254-v4";
const COVERAGE_V2: &str = "dovod-coverage-bn254-v2";
const STRONG_V3: &str = "dovod-strong-bn254-v3";
const COVERAGE: &str = "dovod-coverage-bn254-v1";

const STRONG: &str = "dovod-strong-bn254-v1";
const STRONG_V2: &str = "dovod-strong-bn254-v2";
const LIMIT: usize = 4 * MAX_BYTES;

#[derive(Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Statement {
    schema: String,
    artifact_sha256: String,
    program: usize,
    circuit: usize,
    fixed: String,
    outputs: usize,
    intermediates: usize,
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Certificate {
    statement: Statement,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    covered: Vec<u32>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    dependencies: Vec<(usize, Steps)>,
    steps: Steps,
}

// Keep the original format for proofs using only the original vocabulary.
// The caller chooses the property. The steps determine its minimum version.
impl Statement {
    fn bind_steps(&mut self, steps: &[Step], dependencies: &[(usize, Steps)]) {
        if steps.iter().any(Step::needs_v13)
            || dependencies
                .iter()
                .any(|(_, steps)| steps.iter().any(Step::needs_v13))
        {
            self.schema = if self.schema == COVERAGE {
                COVERAGE_V9
            } else {
                STRONG_V10
            }
            .into();
        } else if steps.iter().any(|s| matches!(s, Step::Functional { .. })) {
            self.schema = if self.schema == COVERAGE {
                COVERAGE_V8
            } else {
                STRONG_V9
            }
            .into();
        } else if steps.iter().any(Step::needs_v12)
            || dependencies
                .iter()
                .any(|(_, steps)| steps.iter().any(Step::needs_v12))
        {
            self.schema = if self.schema == COVERAGE {
                COVERAGE_V7
            } else {
                STRONG_V8
            }
            .into();
        } else if steps.iter().any(Step::needs_v11)
            || dependencies
                .iter()
                .any(|(_, steps)| steps.iter().any(Step::needs_v11))
        {
            self.schema = if self.schema == COVERAGE {
                COVERAGE_V6
            } else {
                STRONG_V7
            }
            .into();
        } else if steps.iter().any(Step::needs_v10)
            || dependencies
                .iter()
                .any(|(_, steps)| steps.iter().any(Step::needs_v10))
        {
            self.schema = if self.schema == COVERAGE {
                COVERAGE_V5
            } else {
                STRONG_V6
            }
            .into();
        } else if steps.iter().any(Step::needs_v9)
            || dependencies
                .iter()
                .any(|(_, steps)| steps.iter().any(Step::needs_v9))
        {
            self.schema = if self.schema == COVERAGE {
                COVERAGE_V4
            } else {
                STRONG_V5
            }
            .into();
        } else if steps.iter().any(Step::needs_v8)
            || dependencies
                .iter()
                .any(|(_, steps)| steps.iter().any(Step::needs_v8))
        {
            self.schema = if self.schema == COVERAGE {
                COVERAGE_V3
            } else {
                STRONG_V4
            }
            .into();
        } else if steps.iter().any(|s| matches!(s, Step::Pivot { .. }))
            || dependencies.iter().any(|(_, steps)| {
                steps
                    .iter()
                    .any(|s| matches!(s, Step::Pivot { .. } | Step::Indicator { .. }))
            })
        {
            self.schema = if self.schema == COVERAGE {
                COVERAGE_V2
            } else {
                STRONG_V3
            }
            .into();
        } else if self.schema == STRONG && steps.iter().any(|s| matches!(s, Step::Indicator { .. }))
        {
            self.schema = STRONG_V2.into();
        }
    }
}

fn bind(
    p: &Program<F>,
    digest: String,
    program: usize,
    circuit: usize,
    coverage: bool,
) -> Result<(Statement, BTreeSet<Witness>)> {
    let c = p
        .functions
        .get(circuit)
        .ok_or_else(|| eyre!("circuit index out of range"))?;
    // Use the same scope as scan --targets all. Never accept a selection
    // of witnesses from the proof, even if its claimed cardinality agrees.
    let inventory = crate::targets::inventory(c);
    let statement = Statement {
        schema: if coverage {
            COVERAGE
        } else if c.opcodes.iter().any(omitted_box) {
            STRONG_V3
        } else {
            STRONG
        }
        .into(),
        artifact_sha256: digest,
        program,
        circuit,
        fixed: CliFixedMode::AllParams.as_str().into(),
        outputs: inventory.outputs.len(),
        intermediates: inventory.intermediates.len(),
    };
    let mut goals = inventory.outputs;
    goals.extend(inventory.intermediates);
    ensure!(
        !goals.is_empty(),
        "function proof requires at least one target"
    );
    Ok((statement, goals))
}

fn scope<'a>(statement: &Statement, goals: &'a BTreeSet<Witness>) -> Scope<'a> {
    if matches!(
        statement.schema.as_str(),
        COVERAGE
            | COVERAGE_V2
            | COVERAGE_V3
            | COVERAGE_V4
            | COVERAGE_V5
            | COVERAGE_V6
            | COVERAGE_V7
            | COVERAGE_V8
            | COVERAGE_V9
    ) {
        Scope::Coverage(goals)
    } else {
        Scope::Strong(goals)
    }
}

fn create(
    graph: &mut Graph,
    p: &Program<F>,
    mut statement: Statement,
    goals: &BTreeSet<Witness>,
) -> Result<Certificate> {
    let circuit = statement.circuit;
    graph.build_for(circuit, p, scope(&statement, goals), None, None)?;
    let covered = if statement.schema == COVERAGE {
        graph.nodes[&circuit].cuts.keys().map(|w| w.0).collect()
    } else {
        vec![]
    };
    let end = graph.nodes[&circuit].steps.len();
    let dependencies: Vec<_> = graph
        .dependencies(circuit, end, None)
        .into_iter()
        .map(|(id, steps)| (id, steps.to_vec()))
        .collect();
    // A strong root may have steps after its last return. Never import
    // such a root as a return-only lemma in a different proof.
    let steps = graph.take_root(circuit);
    statement.bind_steps(&steps, &dependencies);
    Ok(Certificate {
        statement,
        covered,
        dependencies,
        steps,
    })
}

pub(in crate::certificates) fn run(
    args: FunctionArgs,
    coverage: bool,
    witness: Option<u32>,
) -> Result<String> {
    let FunctionArgs {
        artifact,
        program,
        circuit,
        verify,
        from_scan,
        large,
    } = args;
    let (p, digest) = load_with_limits(&artifact, program, large)?;
    let (mut statement, goals) = bind(&p, digest, program, circuit, coverage)?;
    let check_requested = |covered: &[u32]| -> Result<()> {
        if let Some(w) = witness {
            ensure!(covered.binary_search(&w).is_ok(), "w{w} is not covered");
        }
        Ok(())
    };
    let mut graph = Graph {
        large,
        ..Default::default()
    };
    if let Some(path) = verify.as_deref() {
        let raw = read(path, if from_scan { shared::LIMIT } else { LIMIT }, true)?;
        ensure!(
            raw.trim_ascii_start().starts_with(b"{"),
            "expected function proof object"
        );
        let proof: Certificate = if from_scan {
            FunctionProofs::extract(&raw, program, circuit, coverage)?
        } else {
            serde_json::from_slice(&raw)?
        };
        statement.bind_steps(&proof.steps, &proof.dependencies);
        ensure!(proof.statement == statement, "function statement mismatch");
        let count = proof.dependencies.len();
        let end = proof.steps.len();
        graph.import_dependencies(&p, circuit, proof.dependencies)?;
        graph.build_for(
            circuit,
            &p,
            scope(&statement, &goals),
            Some(proof.steps),
            None,
        )?;
        ensure!(
            graph.dependencies(circuit, end, None).len() == count,
            "unused function dependency"
        );
        let functional: BTreeSet<_> = graph.nodes[&circuit]
            .steps
            .iter()
            .filter_map(|s| match s {
                Step::Functional { functional } => Some(*functional),
                _ => None,
            })
            .collect();
        let omitted: Vec<_> = p.functions[circuit]
            .opcodes
            .iter()
            .enumerate()
            .filter_map(|(id, op)| (omitted_box(op) && !functional.contains(&id)).then_some(id))
            .collect();
        if coverage {
            let cuts = &graph.nodes[&circuit].cuts;
            ensure!(
                !cuts.is_empty() && cuts.keys().map(|w| w.0).eq(proof.covered.iter().copied()),
                "coverage mismatch"
            );
            check_requested(&proof.covered)?;
            let remaining: Vec<_> = goals
                .iter()
                .filter(|w| !cuts.contains_key(w))
                .map(|w| w.0)
                .collect();
            let mut receipt = serde_json::json!({
                "omitted_black_boxes":omitted,
                "status": "verified", "statement":statement, "targets":goals.len(),
                "covered": proof.covered, "remaining":remaining, "complete":remaining.is_empty(),
                "steps":end, "dependencies":count,
            });
            if !functional.is_empty() {
                receipt["functional_black_boxes"] = serde_json::json!(functional);
            }
            return Ok(receipt.to_string());
        }
        ensure!(proof.covered.is_empty(), "unexpected coverage list");
        let mut receipt = serde_json::json!({
            "status":"verified", "classification":"strong_determinism",
            "statement":statement, "targets":goals.len(), "steps":end, "dependencies":count,
        });
        if matches!(
            statement.schema.as_str(),
            STRONG_V3
                | STRONG_V4
                | STRONG_V5
                | STRONG_V6
                | STRONG_V7
                | STRONG_V8
                | STRONG_V9
                | STRONG_V10
        ) {
            receipt["omitted_black_boxes"] = serde_json::json!(omitted);
        }
        if !functional.is_empty() {
            receipt["functional_black_boxes"] = serde_json::json!(functional);
        }
        return Ok(receipt.to_string());
    }

    graph.prepare_dependencies(&p, circuit);
    let proof = create(&mut graph, &p, statement, &goals)?;
    check_requested(&proof.covered)?;
    let json = serde_json::to_string(&proof)?;
    ensure!(
        json.len() < LIMIT,
        "function certificate exceeds output limit"
    );
    Ok(json)
}

#[derive(Debug, Default, Serialize, Deserialize)]
#[serde(transparent)]
pub(crate) struct FunctionProofs(Vec<Certificate>);

impl FunctionProofs {
    pub(in crate::certificates::local) fn collect(
        &mut self,
        graph: &mut Graph,
        p: &Program<F>,
        digest: &str,
        program: usize,
        circuit: usize,
        coverage: bool,
    ) -> Result<usize> {
        if let Ok((statement, goals)) = bind(p, digest.to_owned(), program, circuit, coverage)
            && let Ok(proof) = create(graph, p, statement, &goals)
        {
            let len = serde_json::to_vec(&proof)?.len();
            if len < LIMIT {
                self.0.push(proof);
                return Ok(len);
            }
        }
        Ok(0)
    }

    pub(in crate::certificates::local) fn sort(&mut self) {
        self.0
            .sort_by_key(|p| (p.statement.program, p.statement.circuit));
    }

    pub(crate) fn proves(&self, program: usize, circuit: usize, witness: u32) -> bool {
        self.0
            .binary_search_by_key(&(program, circuit), |p| {
                (p.statement.program, p.statement.circuit)
            })
            .is_ok_and(|i| {
                let proof = &self.0[i];
                match proof.statement.schema.as_str() {
                    STRONG | STRONG_V2 | STRONG_V3 | STRONG_V4 | STRONG_V5 | STRONG_V6
                    | STRONG_V7 | STRONG_V8 | STRONG_V9 | STRONG_V10 => true,
                    COVERAGE | COVERAGE_V2 | COVERAGE_V3 | COVERAGE_V4 | COVERAGE_V5
                    | COVERAGE_V6 | COVERAGE_V7 | COVERAGE_V8 | COVERAGE_V9 => {
                        proof.covered.binary_search(&witness).is_ok()
                    }
                    _ => false,
                }
            })
    }

    fn extract(raw: &[u8], program: usize, circuit: usize, coverage: bool) -> Result<Certificate> {
        #[derive(Deserialize)]
        struct Envelope {
            schema_version: u32,
            proof_schema_version: Option<u32>,
            fixed_mode: String,
            target_mode: String,
            strong_proofs: Option<FunctionProofs>,
            coverage_proofs: Option<FunctionProofs>,
        }
        let report: Envelope = serde_json::from_slice(raw)?;
        let (schema, proofs) = if coverage {
            (COVERAGE_SCHEMA_VERSION, report.coverage_proofs)
        } else {
            (STRONG_SCHEMA_VERSION, report.strong_proofs)
        };
        ensure!(
            crate::report::proof_schema(report.schema_version, report.proof_schema_version)
                == Some(schema)
                && report.fixed_mode == "all-params"
                && report.target_mode == "all",
            "expected scan schema {schema} with full inputs and targets"
        );
        let mut matches = proofs
            .ok_or_else(|| eyre!("missing function proofs"))?
            .0
            .into_iter()
            .filter(|p| (p.statement.program, p.statement.circuit) == (program, circuit));
        let proof = matches
            .next()
            .ok_or_else(|| eyre!("missing function certificate"))?;
        ensure!(matches.next().is_none(), "duplicate function certificate");
        ensure!(
            serde_json::to_vec(&proof)?.len() < LIMIT,
            "function certificate exceeds input limit"
        );
        Ok(proof)
    }
}
