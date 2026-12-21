use std::collections::BTreeMap;

use color_eyre::eyre::Result;
use serde::{Deserialize, Serialize};

use crate::certify::{Certificate, CertificateStatus};
use crate::debug_info::SourceLocation;
use crate::targets::{Target, TargetCategory, TargetOrigin};

/// Bumped whenever the JSON shape changes incompatibly, so downstream
/// tooling can refuse a report it does not understand.
pub(crate) const REPORT_SCHEMA_VERSION: u32 = 3;
pub(crate) const QUADRATIC_SCHEMA_VERSION: u32 = 4;
pub(crate) const REPLAY_SCHEMA_VERSION: u32 = 5;
pub(crate) const WORD_SCHEMA_VERSION: u32 = 6;
pub(crate) const CARRY_SCHEMA_VERSION: u32 = 7;
pub(crate) const POSITIVE_SCHEMA_VERSION: u32 = 8;
pub(crate) const LOCAL_SCHEMA_VERSION: u32 = 10;
pub(crate) const STRONG_SCHEMA_VERSION: u32 = 11;
pub(crate) const COVERAGE_SCHEMA_VERSION: u32 = 12;
const PROOF_SUMMARY_VERSION: u32 = 13;

/// A compact envelope carries the same evidence as the corresponding full report.
/// A summary without proofs (schema 9) is never an import format.
pub(crate) fn proof_schema(version: u32, inner: Option<u32>) -> Option<u32> {
    match (version, inner) {
        (
            PROOF_SUMMARY_VERSION,
            Some(n @ (LOCAL_SCHEMA_VERSION | STRONG_SCHEMA_VERSION | COVERAGE_SCHEMA_VERSION)),
        ) => Some(n),
        (PROOF_SUMMARY_VERSION, _) | (_, Some(_)) => None,
        (n, None) => Some(n),
    }
}

#[derive(Debug, Serialize)]
pub(crate) struct ScanReport {
    pub(crate) schema_version: u32,
    pub(crate) tool_version: &'static str,
    pub(crate) artifact: String,
    /// `noir_version` recorded in the artifact, when it carries one. The single
    /// most useful provenance field for reproducing a finding.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) noir_version: Option<String>,
    pub(crate) summary: ScanSummary,
    pub(crate) solver: String,
    pub(crate) theory: String,
    pub(crate) timeout_ms: u64,
    pub(crate) fixed_mode: String,
    pub(crate) target_mode: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) dump_smt_dir: Option<String>,
    pub(crate) programs: Vec<ProgramReport>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) composition_replay: Option<crate::positive_replay::Receipt>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) word_proof: Option<crate::positive_replay::words::WordProof>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) carry_proof: Option<crate::positive_replay::carry::Proof>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) positive_proof: Option<crate::certificates::Proof>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) local_proofs: Option<crate::certificates::ScanProofs>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) strong_proofs: Option<crate::certificates::FunctionProofs>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) coverage_proofs: Option<crate::certificates::FunctionProofs>,
}

/// Target counts across the whole scan. Without this every consumer has to
/// re-walk the report, and the corpus runners had to shell out to `jq`.
#[derive(Debug, Default, Serialize)]
pub(crate) struct ScanSummary {
    pub(crate) targets: usize,
    pub(crate) verified: usize,
    #[serde(rename = "unsafe")]
    pub(crate) unsafe_: usize,
    pub(crate) unknown: usize,
    pub(crate) unsupported: usize,
    pub(crate) error: usize,
}

#[derive(Debug, Serialize)]
pub(crate) struct ProgramReport {
    pub(crate) name: String,
    pub(crate) circuits: Vec<CircuitReport>,
}

#[derive(Debug, Serialize)]
pub(crate) struct CircuitReport {
    pub(crate) name: String,
    pub(crate) index: usize,
    pub(crate) private_parameters: Vec<u32>,
    pub(crate) public_parameters: Vec<u32>,
    pub(crate) return_values: Vec<u32>,
    pub(crate) fixed_witnesses: Vec<u32>,
    /// ACIR witnesses in this circuit. `n_wires` also counts the bit,
    /// selector and memory wires this crate invents, which can outnumber the
    /// witnesses by an order of magnitude, so coverage ratios belong against
    /// this number.
    pub(crate) witness_wires: usize,
    /// Wires the refinement pass proved unique with a small local query, and
    /// how many queries that took.
    pub(crate) refined_wires: usize,
    pub(crate) refinement_queries: usize,
    /// How many ACIR witnesses uniqueness propagation settled without a solver
    /// call. The ratio against `witness_wires` is the headline number for the
    /// propagation layer: everything it settles never reaches the SMT.
    pub(crate) determined_wires: usize,
    pub(crate) constant_wires: usize,
    /// Witnesses propagation could not settle. These are what the solver has
    /// to reason about, so this list is where to look when a scan is slow.
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub(crate) undetermined_witnesses: Vec<u32>,
    pub(crate) n_wires: usize,
    pub(crate) orig_constraint_count: usize,
    pub(crate) alt_constraint_count: usize,
    pub(crate) unsupported_reasons: Vec<String>,
    pub(crate) abstracted_reasons: Vec<String>,
    /// Ordered indices into abstracted_reasons for each shared component.
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub(crate) abstraction_groups: Vec<Vec<usize>>,
    pub(crate) variables: VariableReport,
    pub(crate) classification: ModelDeterminism,
    pub(crate) targets: Vec<TargetReport>,
}

#[derive(Debug, Serialize)]
pub(crate) struct VariableReport {
    /// Distinct witnesses present in the original ACIR circuit.
    pub(crate) acir_witnesses: usize,
    pub(crate) input_parameters: usize,
    /// Wires introduced by the SMT translation for bits, selectors and memory.
    /// They are deliberately absent from the two groups below.
    pub(crate) auxiliary_smt_wires: usize,
    pub(crate) outputs: VariableGroupReport,
    pub(crate) intermediates: VariableGroupReport,
}

#[derive(Debug, Serialize)]
pub(crate) struct VariableGroupReport {
    pub(crate) total: usize,
    /// Targets selected by `--targets`. A group can contain variables even when
    /// none of them was selected, in which case its verdict is `unknown`.
    pub(crate) checked: usize,
    pub(crate) verified: usize,
    /// All solver candidates, including candidates not accepted as evidence
    /// about the complete circuit.
    #[serde(rename = "unsafe")]
    pub(crate) unsafe_: usize,
    /// Certified candidates whose certificate covers every constraining opcode.
    pub(crate) nondeterministic: usize,
    pub(crate) unresolved: usize,
    pub(crate) status: GroupDeterminism,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum GroupDeterminism {
    Deterministic,
    Nondeterministic,
    Unknown,
    NotApplicable,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum ModelDeterminism {
    StrongDeterminism,
    WeakDeterminismOnly,
    OutputNondeterminism,
    Indeterminate,
}

impl VariableGroupReport {
    pub(crate) fn new(
        total: usize,
        category: TargetCategory,
        targets: &[TargetReport],
        checkable_opcodes: usize,
    ) -> Self {
        let selected = targets
            .iter()
            .filter(|target| target.category == category)
            .collect::<Vec<_>>();
        let checked = selected.len();
        let verified = selected
            .iter()
            .filter(|target| matches!(target.status, TargetStatus::Verified))
            .count();
        let unsafe_ = selected
            .iter()
            .filter(|target| matches!(target.status, TargetStatus::Unsafe))
            .count();
        let nondeterministic = selected
            .iter()
            .filter(|target| {
                matches!(target.status, TargetStatus::Unsafe)
                    && target.certificate.as_ref().is_some_and(|certificate| {
                        matches!(certificate.status, CertificateStatus::Certified)
                            && checkable_opcodes > 0
                            && certificate.checked_opcodes == checkable_opcodes
                    })
            })
            .count();
        let unresolved = total.saturating_sub(verified + nondeterministic);
        let status = if total == 0 {
            GroupDeterminism::NotApplicable
        } else if nondeterministic > 0 {
            GroupDeterminism::Nondeterministic
        } else if checked == total && verified == total {
            GroupDeterminism::Deterministic
        } else {
            GroupDeterminism::Unknown
        };

        Self {
            total,
            checked,
            verified,
            unsafe_,
            nondeterministic,
            unresolved,
            status,
        }
    }
}

impl ModelDeterminism {
    pub(crate) fn classify(outputs: GroupDeterminism, intermediates: GroupDeterminism) -> Self {
        use GroupDeterminism::{Deterministic, Nondeterministic, NotApplicable};

        if outputs == Nondeterministic {
            return Self::OutputNondeterminism;
        }
        let outputs_unique = matches!(outputs, Deterministic | NotApplicable);
        let intermediates_unique = matches!(intermediates, Deterministic | NotApplicable);
        match (outputs_unique, intermediates_unique, intermediates) {
            (true, true, _) => Self::StrongDeterminism,
            (true, false, Nondeterministic) => Self::WeakDeterminismOnly,
            _ => Self::Indeterminate,
        }
    }
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum TargetModel {
    Overapproximation,
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum RelaxedProof {
    UnsatUnderRelaxation,
}

#[derive(Debug, Deserialize, Serialize)]
pub(crate) struct TargetReport {
    pub(crate) witness: String,
    pub(crate) witness_index: u32,
    pub(crate) target_signal: usize,
    pub(crate) original_var: String,
    pub(crate) alternative_var: String,
    pub(crate) origins: Vec<TargetOrigin>,
    pub(crate) category: TargetCategory,
    pub(crate) status: TargetStatus,
    /// Which stage produced the verdict. `verified` from the solver and
    /// `verified` from a propagation short-circuit are very different claims,
    /// and benchmarks must not mix them.
    pub(crate) decided_by: DecidedBy,
    /// Optional metadata, independent of the verdict. Absence does not
    /// guarantee an exact model (see also abstraction_notes).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) model: Option<TargetModel>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) unsupported_opcodes: Vec<usize>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) proof: Option<RelaxedProof>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) quadratic_proof: Vec<crate::translate::quadratic::Factor>,
    #[serde(skip_serializing_if = "Option::is_none")]
    // Number of constraints sent to the per-target SMT query after slicing.
    // Compare with CircuitReport::*_constraint_count to see how much was cut.
    pub(crate) query_orig_constraint_count: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) query_alt_constraint_count: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) reason: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub(crate) counterexample: Option<Counterexample>,
    /// Independent re-check of the counterexample against ACIR semantics.
    /// `certified` means the finding holds even if the translation is wrong.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) certificate: Option<Certificate>,
    // Determinism-abstraction issues in this target's cone. When non-empty the
    // verdict was computed under the abstraction: `verified` is sound, `unsafe`
    // may be spurious. Empty for fully-translated targets.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) abstraction_notes: Vec<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) abstraction_group: Option<usize>,
    // ABI-derived name of this witness (parameter path or return slot), when
    // the artifact carries an ABI. Best-effort display sugar.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) abi_name: Option<String>,
    // Source positions tied to this target, resolved from artifact debug
    // symbols: where the witness is produced (Brillig call site) and where it
    // is constrained/used. Empty for sanitized artifacts.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) source_locations: Vec<TargetSourceLocation>,
}

#[derive(Debug, Deserialize, Serialize)]
pub(crate) struct TargetSourceLocation {
    /// What this location is: e.g. `brillig call`, `constrained at`.
    pub(crate) role: String,
    #[serde(flatten)]
    pub(crate) location: SourceLocation,
}

#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum TargetStatus {
    Verified,
    Unsafe,
    Unknown,
    Unsupported,
    /// The scan of this target failed. Recorded per target so one solver
    /// failure cannot discard the verdicts of every other target.
    Error,
}

#[derive(Clone, Copy, Debug, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum DecidedBy {
    /// A Picus/SMT call.
    Solver,
    /// The target is itself a fixed circuit input.
    FixedInput,
    /// Linear propagation proved the target determined, no solver call.
    LinearPropagation,
    /// Positive polynomial identity over the original AssertZero rows.
    QuadraticProof,
    /// A replayed local ACIR proof for this return.
    LocalProof,
    /// A replayed proof for every target in this ACIR function.
    StrongProof,
    CoverageProof,
    /// No verdict was computed (unsupported opcode, or an error).
    NotDecided,
}

#[derive(Debug, Deserialize, Serialize)]
pub(crate) struct WitnessPair {
    pub(crate) original: String,
    pub(crate) alternative: String,
}

/// A full description of the divergence the solver found, keyed by ACIR witness
/// index. `fixed_inputs` is the shared input assignment; feeding it to
/// `nargo execute` reproduces the honest run that `diverging_witnesses`
/// contradicts.
#[derive(Debug, Deserialize, Serialize)]
pub(crate) struct Counterexample {
    pub(crate) original: Option<String>,
    pub(crate) alternative: Option<String>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub(crate) fixed_inputs: BTreeMap<u32, String>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub(crate) diverging_witnesses: BTreeMap<u32, WitnessPair>,
}

#[derive(Debug)]
pub(crate) struct SolverOutcome {
    pub(crate) status: TargetStatus,
    pub(crate) decided_by: DecidedBy,
    pub(crate) query_orig_constraint_count: Option<usize>,
    pub(crate) query_alt_constraint_count: Option<usize>,
    pub(crate) reason: Option<String>,
    pub(crate) counterexample: Option<Counterexample>,
    pub(crate) certificate: Option<Certificate>,
}

pub(crate) enum OutputFormat {
    Json,
}

impl TargetReport {
    pub(crate) fn record_omissions(&mut self, issues: &[&crate::translate::UnsupportedIssue]) {
        if issues.is_empty() {
            return;
        }
        self.model = Some(TargetModel::Overapproximation);
        self.unsupported_opcodes = issues.iter().map(|issue| issue.index).collect();
        if self.status == TargetStatus::Verified && matches!(self.decided_by, DecidedBy::Solver) {
            self.proof = Some(RelaxedProof::UnsatUnderRelaxation);
        }
    }

    pub(crate) fn from_solver(target: Target, outcome: SolverOutcome) -> Self {
        let target_signal = crate::translate::signal_for(target.witness);
        Self {
            witness: target.witness.to_string(),
            witness_index: target.witness.witness_index(),
            target_signal,
            original_var: format!("x{target_signal}"),
            alternative_var: format!("y{target_signal}"),
            origins: target.origins,
            category: target.category,
            status: outcome.status,
            decided_by: outcome.decided_by,
            model: None,
            unsupported_opcodes: Vec::new(),
            proof: None,
            quadratic_proof: Vec::new(),
            query_orig_constraint_count: outcome.query_orig_constraint_count,
            query_alt_constraint_count: outcome.query_alt_constraint_count,
            reason: outcome.reason,
            counterexample: outcome.counterexample,
            certificate: outcome.certificate,
            abstraction_notes: Vec::new(),
            abstraction_group: None,
            abi_name: None,
            source_locations: Vec::new(),
        }
    }

    /// A target left undecided because solving was switched off.
    pub(crate) fn not_solved(target: Target) -> Self {
        let mut report = Self::unsupported(target, "solver skipped (--no-solve)".to_owned());
        report.status = TargetStatus::Unknown;
        report
    }

    /// A target abandoned because it overran its wall-clock budget.
    pub(crate) fn timed_out(target: Target, budget_ms: u64) -> Self {
        let mut report = Self::unsupported(
            target,
            format!("target exceeded its {budget_ms} ms wall-clock budget"),
        );
        report.status = TargetStatus::Unknown;
        report
    }

    /// A target whose scan failed. Keeping the failure in the report rather
    /// than aborting the run means a long batch scan still returns every
    /// verdict it did compute.
    pub(crate) fn failed(target: Target, reason: String) -> Self {
        let mut report = Self::unsupported(target, reason);
        report.status = TargetStatus::Error;
        report
    }

    pub(crate) fn unsupported(target: Target, reason: String) -> Self {
        let target_signal = crate::translate::signal_for(target.witness);
        Self {
            witness: target.witness.to_string(),
            witness_index: target.witness.witness_index(),
            target_signal,
            original_var: format!("x{target_signal}"),
            alternative_var: format!("y{target_signal}"),
            origins: target.origins,
            category: target.category,
            status: TargetStatus::Unsupported,
            decided_by: DecidedBy::NotDecided,
            model: None,
            unsupported_opcodes: Vec::new(),
            proof: None,
            quadratic_proof: Vec::new(),
            query_orig_constraint_count: None,
            query_alt_constraint_count: None,
            reason: Some(reason),
            counterexample: None,
            certificate: None,
            abstraction_notes: Vec::new(),
            abstraction_group: None,
            abi_name: None,
            source_locations: Vec::new(),
        }
    }
}

impl ScanReport {
    fn write_replayable(out: &mut impl std::io::Write, report: &impl Serialize) -> Result<()> {
        let bytes = serde_json::to_vec(report)?;
        color_eyre::eyre::ensure!(
            bytes.len() < crate::certificates::SCAN_LIMIT,
            "local scan report exceeds replay limit (16 MiB). Try --proof-summary or a standalone proof"
        );
        out.write_all(&bytes)?;
        Ok(())
    }

    pub(crate) fn print_summary(&self, format: crate::cli::CliOutputFormat) -> Result<()> {
        if matches!(format, crate::cli::CliOutputFormat::Human) {
            println!(
                "{} targets: {} verified, {} unsafe, {} unknown, {} unsupported, {} errors",
                self.summary.targets,
                self.summary.verified,
                self.summary.unsafe_,
                self.summary.unknown,
                self.summary.unsupported,
                self.summary.error
            );
            for p in &self.programs {
                for c in &p.circuits {
                    println!(
                        "{}::{}: {:?} ({} abstractions, {} unsupported; see full report for evidence)",
                        p.name,
                        c.name,
                        c.classification,
                        c.abstracted_reasons.len(),
                        c.unsupported_reasons.len()
                    );
                }
            }
            return Ok(());
        }
        let programs = self
            .programs
            .iter()
            .map(|p| {
                let circuits=p.circuits.iter().map(|c|serde_json::json!({
                "index":c.index,"name":c.name,"classification":c.classification,
                "variables":c.variables,"refined_wires":c.refined_wires,
                "abstracted":c.abstracted_reasons.len(),"unsupported":c.unsupported_reasons.len()
            })).collect::<Vec<_>>();
                serde_json::json!({"name":p.name,"circuits":circuits})
            })
            .collect::<Vec<_>>();
        if self.local_proofs.is_some()
            || self.strong_proofs.is_some()
            || self.coverage_proofs.is_some()
        {
            use std::io::Write;
            #[derive(Serialize)]
            struct ProofSummary<'a> {
                schema_version: u32,
                proof_schema_version: u32,
                artifact: &'a str,
                fixed_mode: &'a str,
                target_mode: &'a str,
                summary: &'a ScanSummary,
                programs: Vec<serde_json::Value>,
                #[serde(skip_serializing_if = "Option::is_none")]
                local_proofs: Option<&'a crate::certificates::ScanProofs>,
                #[serde(skip_serializing_if = "Option::is_none")]
                strong_proofs: Option<&'a crate::certificates::FunctionProofs>,
                #[serde(skip_serializing_if = "Option::is_none")]
                coverage_proofs: Option<&'a crate::certificates::FunctionProofs>,
            }
            let report = ProofSummary {
                schema_version: PROOF_SUMMARY_VERSION,
                proof_schema_version: self.schema_version,
                artifact: &self.artifact,
                fixed_mode: &self.fixed_mode,
                target_mode: &self.target_mode,
                summary: &self.summary,
                programs,
                local_proofs: self.local_proofs.as_ref(),
                strong_proofs: self.strong_proofs.as_ref(),
                coverage_proofs: self.coverage_proofs.as_ref(),
            };
            let mut out = std::io::stdout().lock();
            Self::write_replayable(&mut out, &report)?;
            writeln!(out)?;
            out.flush()?;
            return Ok(());
        }
        println!(
            "{}",
            serde_json::json!({"schema_version":9,"summary_only":true,"artifact":self.artifact,
            "fixed_mode":self.fixed_mode,"target_mode":self.target_mode,"summary":self.summary,"programs":programs})
        );
        Ok(())
    }

    pub(crate) fn print(&self, format: OutputFormat) -> Result<()> {
        match format {
            OutputFormat::Json => {
                use std::io::Write;
                let mut out = std::io::BufWriter::new(std::io::stdout().lock());
                if self.local_proofs.is_some()
                    || self.strong_proofs.is_some()
                    || self.coverage_proofs.is_some()
                {
                    Self::write_replayable(&mut out, self)?;
                } else {
                    serde_json::to_writer_pretty(&mut out, self)?;
                }
                writeln!(out)?;
                out.flush()?;
            }
        }
        Ok(())
    }

    /// Let CI distinguish errors and reported differences without parsing JSON.
    pub(crate) fn exit_code(&self) -> i32 {
        if self.summary.error > 0 {
            return 2;
        }
        i32::from(self.summary.unsafe_ > 0)
    }

    pub(crate) fn print_human(&self, verbose: bool) {
        println!("{} scan: {}", env!("CARGO_PKG_NAME"), self.artifact);
        println!(
            "summary: {} target(s) — {} verified, {} unsafe, {} unknown, {} unsupported, {} error",
            self.summary.targets,
            self.summary.verified,
            self.summary.unsafe_,
            self.summary.unknown,
            self.summary.unsupported,
            self.summary.error
        );
        if verbose {
            println!(
                "config: solver={} theory={} timeout={}ms fixed={} targets={}",
                self.solver, self.theory, self.timeout_ms, self.fixed_mode, self.target_mode
            );
            if let Some(dump_smt_dir) = &self.dump_smt_dir {
                println!("smt dumps: {dump_smt_dir}");
            }
        }
        for program in &self.programs {
            println!();
            println!("Program: {}", program.name);
            for circuit in &program.circuits {
                println!(
                    "  Circuit #{} {}: {} target(s), {} fixed witness(es), {} unsupported issue(s), {} abstracted",
                    circuit.index,
                    circuit.name,
                    circuit.targets.len(),
                    circuit.fixed_witnesses.len(),
                    circuit.unsupported_reasons.len(),
                    circuit.abstracted_reasons.len()
                );
                println!(
                    "    variables: {} ACIR ({} input, {} output, {} intermediate), {} auxiliary SMT",
                    circuit.variables.acir_witnesses,
                    circuit.variables.input_parameters,
                    circuit.variables.outputs.total,
                    circuit.variables.intermediates.total,
                    circuit.variables.auxiliary_smt_wires
                );
                println!(
                    "    outputs: {} — {}/{} checked, {} verified, {} unresolved",
                    circuit.variables.outputs.status.as_str(),
                    circuit.variables.outputs.checked,
                    circuit.variables.outputs.total,
                    circuit.variables.outputs.verified,
                    circuit.variables.outputs.unresolved
                );
                println!(
                    "    intermediates: {} — {}/{} checked, {} verified, {} unresolved",
                    circuit.variables.intermediates.status.as_str(),
                    circuit.variables.intermediates.checked,
                    circuit.variables.intermediates.total,
                    circuit.variables.intermediates.verified,
                    circuit.variables.intermediates.unresolved
                );
                println!("    classification: {}", circuit.classification.as_str());
                if verbose {
                    println!(
                        "    witnesses: private={}, public={}, returns={}, fixed={}",
                        format_witness_list(&circuit.private_parameters),
                        format_witness_list(&circuit.public_parameters),
                        format_witness_list(&circuit.return_values),
                        format_witness_list(&circuit.fixed_witnesses)
                    );
                    println!(
                        "    picus ir: n_wires={}, orig_constraints={}, alt_constraints={}",
                        circuit.n_wires,
                        circuit.orig_constraint_count,
                        circuit.alt_constraint_count
                    );
                    println!(
                        "    propagation: {} of {} witness(es) determined, {} constant",
                        circuit.determined_wires, circuit.witness_wires, circuit.constant_wires
                    );
                    println!(
                        "    refinement: {} wire(s) proved unique in {} local query(ies)",
                        circuit.refined_wires, circuit.refinement_queries
                    );
                    if !circuit.undetermined_witnesses.is_empty() {
                        println!(
                            "    undetermined: {}",
                            format_witness_list(&circuit.undetermined_witnesses)
                        );
                    }
                    println!("    self-composition: first copy uses x*, second copy uses y*");
                    println!("    fixed witnesses stay x* in both copies");
                }

                if circuit.targets.is_empty() {
                    println!("    no variables selected for uniqueness checks");
                    continue;
                }

                for target in &circuit.targets {
                    let reason = target
                        .reason
                        .as_ref()
                        .map(|reason| format!(" ({reason})"))
                        .unwrap_or_default();
                    let abi_name = target
                        .abi_name
                        .as_ref()
                        .map(|name| format!(" [{name}]"))
                        .unwrap_or_default();
                    println!(
                        "    {}{}: {}{}",
                        target.witness,
                        abi_name,
                        target.status.as_str(),
                        reason
                    );
                    if !target.unsupported_opcodes.is_empty() {
                        println!(
                            "      model: overapproximation; omitted ACIR opcode(s): {:?}",
                            target.unsupported_opcodes
                        );
                        if target.proof.is_some() {
                            println!("      proof: unsat_under_relaxation");
                        }
                    }
                    for source_location in &target.source_locations {
                        println!(
                            "      {}: {}",
                            source_location.role,
                            source_location.location.display()
                        );
                    }
                    if let Some(counterexample) = &target.counterexample {
                        let label = if target.status == TargetStatus::Unknown {
                            "unconfirmed candidate"
                        } else {
                            "counterexample"
                        };
                        println!(
                            "      {label}: original={}, alternative={}",
                            counterexample.original.as_deref().unwrap_or("<missing>"),
                            counterexample.alternative.as_deref().unwrap_or("<missing>")
                        );
                        if !counterexample.fixed_inputs.is_empty() {
                            let inputs = counterexample
                                .fixed_inputs
                                .iter()
                                .map(|(witness, value)| format!("w{witness}={value}"))
                                .collect::<Vec<_>>()
                                .join(", ");
                            println!("      shared inputs: {inputs}");
                        }
                        if let Some(certificate) = &target.certificate {
                            println!(
                                "      certificate: {:?} after re-checking {} ACIR opcode(s){}",
                                certificate.status,
                                certificate.checked_opcodes,
                                certificate
                                    .detail
                                    .as_ref()
                                    .map(|detail| format!(" — {detail}"))
                                    .unwrap_or_default()
                            );
                        }
                        if !counterexample.diverging_witnesses.is_empty() {
                            println!(
                                "      diverging witnesses ({}):",
                                counterexample.diverging_witnesses.len()
                            );
                            for (witness, pair) in counterexample.diverging_witnesses.iter().take(8)
                            {
                                println!(
                                    "        w{witness}: {} vs {}",
                                    pair.original, pair.alternative
                                );
                            }
                        }
                    }
                    if !target.abstraction_notes.is_empty() {
                        let caveat = if matches!(target.status, TargetStatus::Unsafe) {
                            " — unsafe may be spurious under abstraction (a verified result would be sound)"
                        } else {
                            ""
                        };
                        println!(
                            "      note: verdict computed under determinism abstraction{caveat}"
                        );
                        if verbose {
                            for abstraction_note in &target.abstraction_notes {
                                println!("        - {abstraction_note}");
                            }
                        }
                    }
                    if verbose {
                        println!(
                            "      query target: {} != {} (ACIR {} -> Picus signal {})",
                            target.original_var,
                            target.alternative_var,
                            target.witness,
                            target.target_signal
                        );
                        if let (Some(orig), Some(alt)) = (
                            target.query_orig_constraint_count,
                            target.query_alt_constraint_count,
                        ) {
                            println!("      query constraints: orig={orig}, alt={alt}");
                        }
                        println!("      origins:");
                        for origin in &target.origins {
                            println!("        - {}", format_origin(origin));
                        }
                    }
                }

                for reason in &circuit.unsupported_reasons {
                    println!("    unsupported: {reason}");
                }

                if verbose {
                    for (i, ids) in circuit
                        .abstraction_groups
                        .iter()
                        .enumerate()
                        .filter(|(_, ids)| !ids.is_empty())
                    {
                        println!(
                            "    abstraction_groups[{i}] -> abstracted_reasons indices: {ids:?}"
                        );
                    }
                }
                for reason in &circuit.abstracted_reasons {
                    println!("    abstracted: {reason}");
                }
            }
        }
    }
}

impl TargetStatus {
    fn as_str(self) -> &'static str {
        match self {
            TargetStatus::Verified => "verified",
            TargetStatus::Unsafe => "unsafe",
            TargetStatus::Unknown => "unknown",
            TargetStatus::Unsupported => "unsupported",
            TargetStatus::Error => "error",
        }
    }
}

impl GroupDeterminism {
    pub(crate) fn as_str(self) -> &'static str {
        match self {
            GroupDeterminism::Deterministic => "deterministic",
            GroupDeterminism::Nondeterministic => "nondeterministic",
            GroupDeterminism::Unknown => "unknown",
            GroupDeterminism::NotApplicable => "not_applicable",
        }
    }
}

impl ModelDeterminism {
    pub(crate) fn as_str(self) -> &'static str {
        match self {
            ModelDeterminism::StrongDeterminism => "strong_determinism",
            ModelDeterminism::WeakDeterminismOnly => "weak_determinism_only",
            ModelDeterminism::OutputNondeterminism => "output_nondeterminism",
            ModelDeterminism::Indeterminate => "indeterminate",
        }
    }
}

impl ScanSummary {
    pub(crate) fn record(&mut self, status: TargetStatus) {
        self.targets += 1;
        match status {
            TargetStatus::Verified => self.verified += 1,
            TargetStatus::Unsafe => self.unsafe_ += 1,
            TargetStatus::Unknown => self.unknown += 1,
            TargetStatus::Unsupported => self.unsupported += 1,
            TargetStatus::Error => self.error += 1,
        }
    }
}

fn format_witness_list(witnesses: &[u32]) -> String {
    if witnesses.is_empty() {
        return "[]".to_owned();
    }

    let values = witnesses
        .iter()
        .map(|witness| format!("w{witness}"))
        .collect::<Vec<_>>()
        .join(", ");
    format!("[{values}]")
}

fn format_origin(origin: &TargetOrigin) -> String {
    match origin {
        TargetOrigin::BrilligSimpleOutput {
            opcode_index,
            function_id,
            function_name,
        } => format!(
            "Brillig simple output from opcode {opcode_index}, function {}",
            format_function(*function_id, function_name)
        ),
        TargetOrigin::BrilligArrayOutput {
            opcode_index,
            function_id,
            function_name,
            array_index,
        } => format!(
            "Brillig array output #{array_index} from opcode {opcode_index}, function {}",
            format_function(*function_id, function_name)
        ),
        TargetOrigin::ReturnValue { return_index } => {
            format!("return value #{return_index}")
        }
        TargetOrigin::ReturnData {
            opcode_index,
            return_index,
        } => format!("ReturnData value #{return_index} from opcode {opcode_index}"),
        TargetOrigin::Intermediate => "intermediate ACIR witness".to_owned(),
    }
}

fn format_function(function_id: u32, function_name: &Option<String>) -> String {
    match function_name {
        Some(function_name) => format!("#{function_id} ({function_name})"),
        None => format!("#{function_id}"),
    }
}

#[cfg(test)]
mod tests {
    use acir::native_types::Witness;

    use super::*;

    #[test]
    fn model_classification_covers_empty_and_unknown_groups() {
        use GroupDeterminism::{
            Deterministic as D, Nondeterministic as N, NotApplicable as A, Unknown as U,
        };
        use ModelDeterminism::{
            Indeterminate as I, OutputNondeterminism as O, StrongDeterminism as S,
            WeakDeterminismOnly as W,
        };

        for (outputs, intermediates, expected) in [
            (D, D, S),
            (D, N, W),
            (N, U, O),
            (U, U, I),
            (A, D, S),
            (A, N, W),
            (D, A, S),
            (A, A, S),
            (U, A, I),
            (D, U, I),
        ] {
            assert_eq!(ModelDeterminism::classify(outputs, intermediates), expected);
        }
    }

    #[test]
    fn local_or_uncertified_candidate_does_not_settle_group() {
        let target = Target {
            witness: Witness(1),
            category: TargetCategory::Output,
            origins: Vec::new(),
        };
        let mut report = TargetReport::unsupported(target, String::new());
        report.status = TargetStatus::Unsafe;
        report.certificate = Some(Certificate {
            status: CertificateStatus::Certified,
            checked_opcodes: 1,
            detail: None,
        });

        let reports = [report];
        let local = VariableGroupReport::new(1, TargetCategory::Output, &reports, 2);
        assert_eq!(local.nondeterministic, 0);
        assert_eq!(local.status, GroupDeterminism::Unknown);

        let complete = VariableGroupReport::new(1, TargetCategory::Output, &reports, 1);
        assert_eq!(complete.nondeterministic, 1);
        assert_eq!(complete.status, GroupDeterminism::Nondeterministic);
    }

    #[test]
    fn existing_but_unselected_group_is_unknown() {
        let group = VariableGroupReport::new(1, TargetCategory::Intermediate, &[], 1);
        assert_eq!(group.checked, 0);
        assert_eq!(group.unresolved, 1);
        assert_eq!(group.status, GroupDeterminism::Unknown);
    }
}
