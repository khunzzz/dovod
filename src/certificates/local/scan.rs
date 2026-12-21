//! Compact, independently replayable return proofs for static scan.
//! A public root and the same function used as a lemma have different premises.
use super::*;
use crate::{
    certificates::statement,
    cli::{CliOutputFormat, CliTargetMode, ScanArgs},
    report::{COVERAGE_SCHEMA_VERSION, LOCAL_SCHEMA_VERSION, STRONG_SCHEMA_VERSION},
};

type Nodes = Vec<(usize, usize, Steps)>;

#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ScanProofs {
    artifact_sha256: String,
    fixed: String,
    outputs: Vec<shared::Selection>,
    nodes: Nodes,
    public_roots: Nodes,
}

impl ScanProofs {
    pub(crate) fn load(args: &ScanArgs) -> Result<(Vec<u8>, Self, Option<FunctionProofs>)> {
        if args.strong_proofs || args.coverage_proofs {
            ensure!(
                matches!(args.targets, CliTargetMode::All)
                    && matches!(args.fixed, CliFixedMode::AllParams),
                "function proofs require --targets all --fixed all-params"
            );
        }
        let mut functions =
            (args.strong_proofs || args.coverage_proofs).then(FunctionProofs::default);
        let mut total = 0usize;
        ensure!(
            matches!(args.format, CliOutputFormat::Json),
            "local proofs require --format json"
        );
        ensure!(
            matches!(args.targets, CliTargetMode::All | CliTargetMode::Returns),
            "local proofs require return targets"
        );
        let bytes = read(&args.artifact, 8 * MAX_BYTES, false)?;
        let mut report = Self {
            artifact_sha256: format!(
                "{:064x}",
                num_bigint::BigUint::from_bytes_be(&Sha256::digest(&bytes))
            ),
            fixed: args.fixed.as_str().into(),
            outputs: vec![],
            nodes: vec![],
            public_roots: vec![],
        };
        let mut links = 0usize;
        for (program, data) in statement::programs(&bytes)?.iter().enumerate() {
            let (p, _) = statement::decode_data(data, 48 * MAX_BYTES as u64)?;
            let mut graph = Graph::default();
            let mut needed = BTreeSet::new();
            for circuit in order(&p) {
                if let Some(proofs) = &mut functions {
                    total += proofs.collect(
                        &mut graph,
                        &p,
                        &report.artifact_sha256,
                        program,
                        circuit,
                        args.coverage_proofs,
                    )?;
                    ensure!(total < shared::LIMIT, "function proofs exceed replay limit");
                }
                let c = &p.functions[circuit];
                if c.return_values.0.is_empty() {
                    continue;
                }
                if !args.local_proofs {
                    // A callee with free intermediates can still provide
                    // a return lemma to a caller with a complete proof.
                    if circuit != 0 {
                        let _ = graph.build(circuit, &p, CliFixedMode::AllParams, None, None);
                    }
                    continue;
                }
                let public = matches!(args.fixed, CliFixedMode::Public);
                let mut selected = false;
                if graph.build(circuit, &p, args.fixed, None, None).is_ok() {
                    for &Witness(witness) in &c.return_values.0 {
                        let claim = Claim {
                            artifact: args.artifact.clone(),
                            program,
                            circuit,
                            witness,
                            fixed: args.fixed,
                            via: vec![],
                            compose: false,
                            degree: 2,
                            profile: vec![],
                        };
                        let Ok(proof) = graph.proof(&claim, &report.artifact_sha256, None) else {
                            continue;
                        };
                        links += 1 + proof.dependencies.len();
                        ensure!(links <= shared::LIMIT / 2, "too many local references");
                        selected = true;
                        needed.extend(proof.dependencies.iter().map(|(i, _)| *i));
                        report.outputs.push(shared::Selection::new(&proof));
                    }
                    if public {
                        let steps = graph.take_root(circuit);
                        if selected {
                            report.public_roots.push((program, circuit, steps));
                        }
                    } else if selected {
                        needed.insert(circuit);
                    }
                }
                if public && circuit != 0 {
                    // Call steps require equality of every argument. Rebuild
                    // with precisely those assumptions even if the public
                    // version failed or used a different order of steps.
                    let _ = graph.build(circuit, &p, CliFixedMode::AllParams, None, None);
                }
            }
            report.nodes.extend(
                graph
                    .into_nodes(program)
                    .into_iter()
                    .filter(|(_, i, _)| needed.contains(i)),
            );
        }
        report.outputs.sort_by_key(shared::Selection::key);
        if let Some(proofs) = &mut functions {
            proofs.sort();
        }
        Ok((bytes, report, functions))
    }

    pub(crate) fn proves(&self, program: usize, circuit: usize, witness: u32) -> bool {
        self.outputs
            .binary_search_by_key(&(program, circuit, witness), shared::Selection::key)
            .is_ok()
    }
}

pub(super) fn extract(raw: &[u8], claim: &Claim) -> Result<LocalProof> {
    #[derive(Deserialize)]
    struct Envelope {
        schema_version: u32,
        proof_schema_version: Option<u32>,
        local_proofs: ScanProofs,
        strong_proofs: Option<serde::de::IgnoredAny>,
        coverage_proofs: Option<serde::de::IgnoredAny>,
        fixed_mode: Option<String>,
        target_mode: Option<String>,
    }
    let report: Envelope = serde_json::from_slice(raw)?;
    let version = crate::report::proof_schema(report.schema_version, report.proof_schema_version);
    ensure!(
        version == Some(LOCAL_SCHEMA_VERSION)
            || (((version == Some(STRONG_SCHEMA_VERSION) && report.strong_proofs.is_some())
                || (version == Some(COVERAGE_SCHEMA_VERSION) && report.coverage_proofs.is_some()))
                && report.fixed_mode.as_deref() == Some("all-params")
                && report.target_mode.as_deref() == Some("all")
                && report.local_proofs.fixed == "all-params"),
        "expected local scan schema {LOCAL_SCHEMA_VERSION} or combined schema {STRONG_SCHEMA_VERSION} or {COVERAGE_SCHEMA_VERSION}"
    );
    let proofs = report.local_proofs;
    if report.proof_schema_version.is_some() {
        ensure!(
            report.fixed_mode.as_deref() == Some(proofs.fixed.as_str())
                && matches!(report.target_mode.as_deref(), Some("returns" | "all")),
            "compact local statement mismatch"
        );
    }
    ensure!(
        proofs.fixed == claim.fixed.as_str(),
        "local statement mismatch"
    );
    shared::assemble(
        claim,
        proofs.artifact_sha256,
        proofs.fixed,
        proofs.outputs,
        proofs.nodes,
        proofs.public_roots,
        &vec![],
    )
}
