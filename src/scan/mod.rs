//! `scan`: the SMT uniqueness check, plus the hidden `scan-target` and
//! `refine-circuit` subcommands it re-invokes itself through for hard timeouts.

use std::collections::BTreeSet;

use acir::circuit::Opcode;
use color_eyre::eyre::Result;

use crate::cli::{CliOutputFormat, ScanArgs};
use crate::debug_info::AbiNaming;
use crate::report::{
    CircuitReport, ModelDeterminism, OutputFormat, ProgramReport, REPORT_SCHEMA_VERSION,
    ScanReport, ScanSummary, TargetReport, VariableGroupReport, VariableReport,
};
use crate::translate::{self, ModelOptions};
use crate::{analysis, artifact, report, targets};

mod annotations;
mod workers;

use annotations::{annotate_target, fixed_witness_indices, undetermined_witnesses};
use workers::{WorkerFacts, refine_out_of_process, solve_target_out_of_process};
pub(crate) use workers::{refine_one_circuit, scan_one_target};

fn model_options(args: &ScanArgs) -> ModelOptions {
    ModelOptions {
        fixed_mode: args.fixed.into(),
        max_range_bits: args.max_range_bits,
    }
}

fn target_options(args: &ScanArgs) -> Result<analysis::SolverOptions> {
    Ok(analysis::SolverOptions {
        timeout_ms: args.timeout,
        dump_smt_dir: args.dump_smt.clone(),
        engine: args.engine()?,
        certify: !args.no_certify,
    })
}

pub(crate) fn scan(args: ScanArgs) -> Result<()> {
    color_eyre::eyre::ensure!(
        !args.proof_summary || args.local_proofs || args.strong_proofs || args.coverage_proofs,
        "--proof-summary requires --local-proofs, --strong-proofs or --coverage-proofs"
    );
    let summarize = args.summary_only || args.proof_summary;
    if args.replay_composition || args.word_proof || args.carry_proof {
        crate::positive_replay::validate_mode(&args)?;
    }
    if let Some(dump_smt) = &args.dump_smt {
        std::fs::create_dir_all(dump_smt)?;
    }

    // Load once. Evidence and the static report must refer to the same bytes.
    let mut local_proofs = None;
    let mut function_proofs = None;
    let (loaded, positive_proof) = match args.positive_proof {
        Some(witness) => {
            let (bytes, proof) = crate::certificates::scan_proof(&args, witness)?;
            (artifact::load_bytes(&args.artifact, &bytes)?, Some(proof))
        }
        None if args.local_proofs || args.strong_proofs || args.coverage_proofs => {
            let (bytes, proofs, functions) = crate::certificates::ScanProofs::load(&args)?;
            function_proofs = functions;
            local_proofs = args.local_proofs.then_some(proofs);
            (artifact::load_bytes(&args.artifact, &bytes)?, None)
        }
        None => (artifact::load_programs(&args.artifact)?, None),
    };
    let carry_proof = args
        .carry_proof
        .then(|| crate::positive_replay::carry::proof(&loaded))
        .transpose()?;
    let word_proof = args
        .word_proof
        .then(|| crate::positive_replay::words::proof(&loaded))
        .transpose()?;
    let replay = args
        .replay_composition
        .then(|| crate::positive_replay::replay(&loaded))
        .transpose()?;
    let digest = loaded.digest;
    let noir_version = loaded.noir_version;
    let loaded_programs = loaded.programs;
    let solver_name = args.solver.as_str().to_owned();
    let theory_name = args.theory.as_str().to_owned();
    let solver_options = target_options(&args)?;
    let model_options = model_options(&args);
    let target_mode = args.targets.into();

    let mut program_reports = Vec::new();
    let mut summary = ScanSummary::default();
    for (program_index, loaded) in loaded_programs.into_iter().enumerate() {
        let mut circuit_reports = Vec::new();

        // Схемы разбираются от ВЫЗЫВАЕМЫХ к вызывающим. `Opcode::Call` в схеме с
        // меньшим номером ссылается на схему с бо́льшим, поэтому обратный порядок
        // гарантирует, что к моменту разбора вызывающей схемы про вызываемую уже
        // известно, детерминирована ли она. Отчёты потом возвращаются в прямой
        // порядок, чтобы вывод не зависел от порядка разбора.
        let mut facts = WorkerFacts {
            digest,
            deterministic_calls: BTreeSet::new(),
        };
        for (circuit_index, circuit) in loaded.program.functions.iter().enumerate().rev() {
            let inventory = targets::inventory(circuit);
            let discovered_targets =
                targets::discover_targets(&loaded.program, circuit, target_mode);
            let mut model = translate::build_scan_model(
                circuit,
                model_options,
                &facts.deterministic_calls,
                args.no_solve,
            );
            let mut refinement = analysis::RefinementStats::default();
            let mut refined = BTreeSet::new();
            let mut proofs = std::collections::BTreeMap::new();
            if args.quadratic_proof {
                let outputs: Vec<_> = discovered_targets
                    .iter()
                    // Explicitly requested evidence also applies to outputs
                    // already established by static propagation.
                    .filter(|t| t.category == targets::TargetCategory::Output)
                    .map(|t| t.witness)
                    .collect();
                proofs = translate::quadratic::prove(circuit, &model.input_indices, &outputs);
                for &w in proofs.keys() {
                    model.mark_determined(translate::signal_for(w));
                }
            }
            // Refinement only ever moves witnesses into the determined set, so
            // when every target is already there (or there are none) it cannot
            // change a verdict and its whole budget would be spent for nothing.
            let open_targets = discovered_targets.iter().any(|target| {
                let signal = translate::signal_for(target.witness);
                !model.fixed_known_signals.contains(&signal)
                    && !model.input_indices.contains(&signal)
            });
            if !args.no_solve && !args.no_refine && open_targets {
                for wire in refine_out_of_process(&args, program_index, circuit_index, &facts) {
                    refined.insert(wire);
                    model.mark_determined(wire);
                    refinement.proved += 1;
                }
            }
            let circuit_name = if circuit.function_name.is_empty() {
                format!("circuit_{circuit_index}")
            } else {
                circuit.function_name.clone()
            };
            // The artifact ABI describes `main` only, i.e. the entry circuit.
            let abi_naming = (circuit_index == 0)
                .then_some(loaded.abi.as_ref())
                .flatten()
                .map(|abi| {
                    let n_param_witnesses =
                        circuit.private_parameters.len() + circuit.public_parameters.0.len();
                    AbiNaming::new(abi, n_param_witnesses, inventory.outputs.len())
                });

            let mut target_reports = Vec::new();
            for target in discovered_targets {
                let witness = target.witness;
                let covered = function_proofs
                    .as_ref()
                    .is_some_and(|p| p.proves(program_index, circuit_index, witness.0));
                let annotations = (!summarize).then(|| {
                    annotate_target(
                        &target,
                        &model.opcode_index,
                        circuit_index,
                        abi_naming.as_ref(),
                        loaded.debug.as_ref(),
                    )
                });
                let label = format!("{}_{}_{}", loaded.name, circuit_name, witness);
                let trivially_determined = model.is_trivially_determined(witness);
                let issues = model.unsupported_for_target(witness);
                let mut target_report = if let Some(issue) =
                    issues.iter().find(|i| i.blocks(circuit))
                {
                    TargetReport::unsupported(target, issue.reason.clone())
                } else if !trivially_determined
                    && (covered
                        || target.category == targets::TargetCategory::Output
                            && local_proofs
                                .as_ref()
                                .is_some_and(|p| p.proves(program_index, circuit_index, witness.0)))
                {
                    TargetReport::from_solver(
                        target,
                        report::SolverOutcome {
                            status: report::TargetStatus::Verified,
                            decided_by: if covered && args.coverage_proofs {
                                report::DecidedBy::CoverageProof
                            } else if covered {
                                report::DecidedBy::StrongProof
                            } else {
                                report::DecidedBy::LocalProof
                            },
                            query_orig_constraint_count: Some(0),
                            query_alt_constraint_count: Some(0),
                            reason: Some("uniqueness checked by local ACIR replay".into()),
                            counterexample: None,
                            certificate: None,
                        },
                    )
                } else if let Some(factors) = proofs.remove(&witness) {
                    let mut result = TargetReport::from_solver(
                        target,
                        report::SolverOutcome {
                            status: report::TargetStatus::Verified,
                            decided_by: report::DecidedBy::QuadraticProof,
                            query_orig_constraint_count: Some(0),
                            query_alt_constraint_count: Some(0),
                            reason: Some(
                                "output is a polynomial in fixed inputs (degree at most two)"
                                    .into(),
                            ),
                            counterexample: None,
                            certificate: None,
                        },
                    );
                    result.quadratic_proof = factors;
                    result
                } else if args.no_solve && !trivially_determined {
                    TargetReport::not_solved(target)
                } else {
                    // A solver failure is confined to its own target: a batch
                    // scan must not lose every other verdict because one query
                    // blew up. With `--target-timeout` the isolation is a real
                    // process boundary, so a solver that overruns its own time
                    // limit cannot hang the run either.
                    // cvc5 NIA can overrun its advisory timeout even on small
                    // relaxed equations. Bound the new fallback in a worker.
                    let budget = args.target_timeout.or_else(|| {
                        (!issues.is_empty()
                            && solver_options.engine == crate::backend::Engine::Cvc5Nia
                            && args.timeout > 0)
                            .then_some(args.timeout)
                    });
                    let solved = match budget {
                        Some(budget_ms) if !trivially_determined => solve_target_out_of_process(
                            &args,
                            program_index,
                            circuit_index,
                            &target,
                            budget_ms,
                            &facts,
                        ),
                        _ => analysis::solve_target(
                            &model,
                            circuit,
                            &target,
                            &solver_options,
                            &label,
                            !issues.is_empty(),
                        ),
                    };
                    match solved {
                        Ok(report) => report,
                        Err(error) => TargetReport::failed(target, format!("{error:#}")),
                    }
                };
                // Attribute local UNSAT to the window, not linear propagation.
                if target_report.status != report::TargetStatus::Unsupported {
                    if !issues.is_empty()
                        && refined.contains(&translate::signal_for(witness))
                        && matches!(
                            target_report.decided_by,
                            report::DecidedBy::LinearPropagation
                        )
                    {
                        target_report.decided_by = report::DecidedBy::Solver;
                        target_report.reason =
                            Some("unique on a relaxed local refinement window".to_owned());
                    }
                    target_report.record_omissions(&issues);
                }
                if matches!(
                    target_report.decided_by,
                    report::DecidedBy::LocalProof
                        | report::DecidedBy::StrongProof
                        | report::DecidedBy::CoverageProof
                ) {
                    model.mark_determined(translate::signal_for(witness));
                }
                summary.record(target_report.status);
                if let Some(a) = annotations {
                    target_report.abi_name = a.abi_name;
                    target_report.source_locations = a.source_locations;
                }
                target_reports.push(target_report);
            }

            // Схема считается детерминированной, только если КАЖДОЕ её
            // возвращаемое значение доказано однозначным при её параметрах.
            // Именно это свойство и утверждает абстракция вызова, поэтому более
            // слабого условия здесь быть не может: одного недоказанного возврата
            // достаточно, чтобы не связывать выходы вызова между копиями.
            let return_witnesses: BTreeSet<u32> = inventory
                .outputs
                .iter()
                .map(|witness| witness.witness_index())
                .collect();
            let returns_all_verified = !return_witnesses.is_empty()
                && return_witnesses.iter().all(|index| {
                    target_reports.iter().any(|report| {
                        report.witness_index == *index
                            && matches!(report.status, report::TargetStatus::Verified)
                    })
                });
            if returns_all_verified {
                facts.deterministic_calls.insert(circuit_index as u32);
            }

            let checkable_opcodes = circuit
                .opcodes
                .iter()
                .filter(|opcode| !matches!(opcode, Opcode::BrilligCall { .. }))
                .count();
            let outputs = VariableGroupReport::new(
                inventory.outputs.len(),
                targets::TargetCategory::Output,
                &target_reports,
                checkable_opcodes,
            );
            let intermediates = VariableGroupReport::new(
                inventory.intermediates.len(),
                targets::TargetCategory::Intermediate,
                &target_reports,
                checkable_opcodes,
            );
            let classification = ModelDeterminism::classify(outputs.status, intermediates.status);
            let variables = VariableReport {
                acir_witnesses: inventory.witnesses.len(),
                input_parameters: inventory.inputs.len(),
                auxiliary_smt_wires: model.n_wires.saturating_sub(model.witness_wire_limit),
                outputs,
                intermediates,
            };

            let abstraction_groups = if summarize {
                target_reports.clear();
                Vec::new()
            } else {
                attach_notes(&model, &mut target_reports)
            };
            circuit_reports.push(CircuitReport {
                abstraction_groups,
                name: circuit_name,
                index: circuit_index,
                private_parameters: circuit
                    .private_parameters
                    .iter()
                    .map(|witness| witness.witness_index())
                    .collect(),
                public_parameters: circuit.public_parameters.indices(),
                return_values: circuit.return_values.indices(),
                fixed_witnesses: fixed_witness_indices(&model),
                witness_wires: inventory.witnesses.len(),
                refined_wires: refinement.proved,
                refinement_queries: refinement.queries,
                determined_wires: inventory
                    .witnesses
                    .iter()
                    .filter(|witness| {
                        model
                            .fixed_known_signals
                            .contains(&translate::signal_for(**witness))
                    })
                    .count(),
                undetermined_witnesses: undetermined_witnesses(&model, &inventory.witnesses),
                constant_wires: model.constant_signals.len(),
                n_wires: model.n_wires,
                orig_constraint_count: model.orig_constraints.len()
                    + model.report_memory_constraints,
                alt_constraint_count: model.alt_constraints.len() + model.report_memory_constraints,
                unsupported_reasons: model.unsupported_reasons,
                abstracted_reasons: model.abstracted_reasons,
                variables,
                classification,
                targets: target_reports,
            });
        }

        // обратно в прямой порядок номеров схем
        circuit_reports.sort_by_key(|report| report.index);
        program_reports.push(ProgramReport {
            name: loaded.name,
            circuits: circuit_reports,
        });
    }

    if let Some(receipt) = &replay {
        receipt.bind(&program_reports)?;
    }
    if let Some(word) = &word_proof {
        word.bind(&program_reports)?;
    }
    if let Some(proof) = &carry_proof {
        proof.bind(&program_reports)?;
    }
    let (strong_proofs, coverage_proofs) = if args.coverage_proofs {
        (None, function_proofs)
    } else {
        (function_proofs, None)
    };
    let report = ScanReport {
        schema_version: if coverage_proofs.is_some() {
            report::COVERAGE_SCHEMA_VERSION
        } else if strong_proofs.is_some() {
            report::STRONG_SCHEMA_VERSION
        } else if local_proofs.is_some() {
            report::LOCAL_SCHEMA_VERSION
        } else if positive_proof.is_some() {
            report::POSITIVE_SCHEMA_VERSION
        } else if carry_proof.is_some() {
            report::CARRY_SCHEMA_VERSION
        } else if word_proof.is_some() {
            report::WORD_SCHEMA_VERSION
        } else if replay.is_some() {
            report::REPLAY_SCHEMA_VERSION
        } else if args.quadratic_proof {
            report::QUADRATIC_SCHEMA_VERSION
        } else {
            REPORT_SCHEMA_VERSION
        },
        tool_version: env!("CARGO_PKG_VERSION"),
        artifact: args.artifact.display().to_string(),
        noir_version,
        summary,
        solver: solver_name,
        theory: theory_name,
        timeout_ms: solver_options.timeout_ms,
        fixed_mode: args.fixed.as_str().to_owned(),
        target_mode: args.targets.as_str().to_owned(),
        dump_smt_dir: solver_options
            .dump_smt_dir
            .as_ref()
            .map(|path| path.display().to_string()),
        programs: program_reports,
        composition_replay: replay,
        word_proof,
        carry_proof,
        positive_proof,
        local_proofs,
        strong_proofs,
        coverage_proofs,
    };
    if summarize {
        report.print_summary(args.format)?;
    } else {
        match args.format {
            CliOutputFormat::Human => report.print_human(args.verbose),
            CliOutputFormat::Json => report.print(OutputFormat::Json)?,
        }
    }

    let exit_code = report.exit_code();
    if exit_code != 0 && args.exit_code_on_finding {
        std::process::exit(exit_code);
    }

    Ok(())
}
// Bound copies across the circuit. Retain a visible caveat for old readers.
fn attach_notes(model: &translate::AcirModel, reports: &mut [TargetReport]) -> Vec<Vec<usize>> {
    if model.abstracted_reasons.is_empty() {
        return vec![];
    }
    let open = reports
        .iter_mut()
        .filter(|t| !model.is_trivially_determined(acir::native_types::Witness(t.witness_index)))
        .collect::<Vec<_>>();
    let signals = open.iter().map(|t| t.target_signal).collect::<Vec<_>>();
    let (groups, ids) = model.abstraction_groups(&signals);
    let refs = ids
        .iter()
        .flatten()
        .fold(0usize, |n, &id| n.saturating_add(groups[id].len()));
    for (t, id) in open.into_iter().zip(ids) {
        if let Some(g) = id {
            if refs > 4096 {
                t.abstraction_group = Some(g);
                t.abstraction_notes =
                    vec![format!("see abstraction_groups[{g}] -> abstracted_reasons")];
            } else {
                t.abstraction_notes = groups[g]
                    .iter()
                    .map(|&i| model.abstracted_reasons[i].clone())
                    .collect();
            }
        }
    }
    if refs > 4096 { groups } else { vec![] }
}
