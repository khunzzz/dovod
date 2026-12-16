//! CLI worker entry points and parent-side process supervision.
use std::process::{Command, Stdio};

use acir::{FieldElement, circuit::Circuit};
use color_eyre::eyre::{Result, eyre};

use crate::artifact::{LoadedArtifact, LoadedProgram};
use crate::cli::{RefineCircuitArgs, ScanArgs, ScanTargetArgs};
use crate::report::TargetReport;
use crate::targets::Target;
use crate::{analysis, artifact, targets, translate};

fn select_circuit(
    loaded: &LoadedArtifact,
    program_index: usize,
    circuit_index: usize,
) -> Result<(&LoadedProgram, &Circuit<FieldElement>)> {
    let program = loaded
        .programs
        .get(program_index)
        .ok_or_else(|| eyre!("program index {program_index} is out of range"))?;
    let circuit = program
        .program
        .functions
        .get(circuit_index)
        .ok_or_else(|| eyre!("circuit index {circuit_index} is out of range"))?;
    Ok((program, circuit))
}

// Only the flags common to both protocols belong here. Time limits, outputs
// and the failure policy stay with each worker.
fn worker_command(
    subcommand: &str,
    args: &ScanArgs,
    program_index: usize,
    circuit_index: usize,
) -> std::io::Result<Command> {
    let mut cmd = Command::new(std::env::current_exe()?);
    cmd.arg(subcommand)
        .arg(&args.artifact)
        .args(["--program-index", &program_index.to_string()])
        .args(["--circuit-index", &circuit_index.to_string()])
        .args(["--fixed", args.fixed.as_str()])
        .args(["--targets", args.targets.as_str()])
        .args(["--solver", args.solver.as_str()])
        .args(["--theory", args.theory.as_str()])
        .args(["--max-range-bits", &args.max_range_bits.to_string()]);
    Ok(cmd)
}

/// Run refinement for one circuit, streaming each proven wire. The
/// `refine-circuit` subcommand.
pub(crate) fn refine_one_circuit(args: RefineCircuitArgs) -> Result<()> {
    use std::io::Write;

    let loaded = artifact::load_programs(&args.scan.artifact)?;
    let (_, circuit) = select_circuit(&loaded, args.program_index, args.circuit_index)?;

    let mut model = translate::build_model(circuit, super::model_options(&args.scan));
    let engine = args.scan.engine()?;
    let radii = (1..=args.scan.refine_radius).collect::<Vec<_>>();
    // Each result is flushed as it is found, so a parent that kills this
    // process on a deadline still keeps every wire proved before the cut.
    analysis::refine(
        &mut model,
        engine.window(),
        &radii,
        args.scan.refine_timeout,
        args.scan.refine_budget,
        &mut |wire| {
            let mut stdout = std::io::stdout();
            let _ = writeln!(stdout, "{wire}");
            let _ = stdout.flush();
        },
    );
    Ok(())
}

/// Run the refinement pass for one circuit in a child process, killed on a
/// hard wall clock. Returns the wires it managed to prove unique.
pub(super) fn refine_out_of_process(
    args: &ScanArgs,
    program_index: usize,
    circuit_index: usize,
) -> Vec<usize> {
    let Ok(output_file) = tempfile() else {
        return Vec::new();
    };
    let Ok(handle) = output_file.try_clone() else {
        return Vec::new();
    };
    let Ok(mut cmd) = worker_command("refine-circuit", args, program_index, circuit_index) else {
        return Vec::new();
    };
    let Ok(mut child) = cmd
        .args(["--refine-timeout", &args.refine_timeout.to_string()])
        .args(["--refine-radius", &args.refine_radius.to_string()])
        .args(["--refine-budget", &args.refine_budget.to_string()])
        .stdout(Stdio::from(handle))
        .stderr(Stdio::null())
        .spawn()
    else {
        return Vec::new();
    };

    // A little slack over the child's own budget: cvc5 can overrun the time
    // limit it was given, and this is the brake that actually holds.
    let grace = std::time::Duration::from_millis(args.refine_budget / 2 + 2000);
    let deadline =
        std::time::Instant::now() + std::time::Duration::from_millis(args.refine_budget) + grace;
    loop {
        match child.try_wait() {
            Ok(Some(_)) => break,
            Ok(None) if std::time::Instant::now() >= deadline => {
                let _ = child.kill();
                let _ = child.wait();
                break;
            }
            Ok(None) => std::thread::sleep(std::time::Duration::from_millis(20)),
            Err(_) => break,
        }
    }

    read_wire_list(output_file)
}

fn tempfile() -> std::io::Result<std::fs::File> {
    let path = std::env::temp_dir().join(format!(
        "dovod-refine-{}-{}",
        std::process::id(),
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|elapsed| elapsed.as_nanos())
            .unwrap_or_default()
    ));
    let file = std::fs::File::options()
        .create(true)
        .read(true)
        .write(true)
        .truncate(true)
        .open(&path)?;
    // Unlink immediately: the handle keeps it alive, and nothing is left behind
    // however the process exits.
    let _ = std::fs::remove_file(&path);
    Ok(file)
}

fn read_wire_list(mut file: std::fs::File) -> Vec<usize> {
    use std::io::{Read, Seek};

    let mut contents = String::new();
    if file.rewind().is_err() || file.read_to_string(&mut contents).is_err() {
        return Vec::new();
    }
    contents
        .lines()
        .filter_map(|line| line.trim().parse().ok())
        .collect()
}

/// Solve one target, in this process. The `scan-target` subcommand.
pub(crate) fn scan_one_target(args: ScanTargetArgs) -> Result<()> {
    let loaded = artifact::load_programs(&args.scan.artifact)?;
    let (program, circuit) = select_circuit(&loaded, args.program_index, args.circuit_index)?;

    let target = targets::discover_targets(&program.program, circuit, args.scan.targets.into())
        .into_iter()
        .find(|target| target.witness.witness_index() == args.witness)
        .ok_or_else(|| eyre!("witness {} is not a target of this circuit", args.witness))?;

    let model = translate::build_model(circuit, super::model_options(&args.scan));
    let options = super::target_options(&args.scan)?;
    let label = format!("{}_{}", program.name, args.witness);
    let report = analysis::solve_target(&model, circuit, &target, &options, &label)?;
    serde_json::to_writer(std::io::stdout(), &report)?;
    Ok(())
}

/// Solve one target in a child process, killed if it overruns `budget_ms`.
///
/// Returns `None` when the child could not be launched at all, so the caller
/// can fall back to solving in-process.
pub(super) fn solve_target_out_of_process(
    args: &ScanArgs,
    program_index: usize,
    circuit_index: usize,
    target: &Target,
    budget_ms: u64,
) -> Option<Result<TargetReport>> {
    let witness = target.witness.witness_index();
    let mut child = worker_command("scan-target", args, program_index, circuit_index)
        .ok()?
        .args(["--witness", &witness.to_string()])
        .args(["--timeout", &args.timeout.to_string()])
        .args(args.no_certify.then_some("--no-certify"))
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .ok()?;

    let deadline = std::time::Instant::now() + std::time::Duration::from_millis(budget_ms);
    loop {
        match child.try_wait() {
            Ok(Some(_)) => break,
            Ok(None) => {
                if std::time::Instant::now() >= deadline {
                    let _ = child.kill();
                    let _ = child.wait();
                    return Some(Ok(TargetReport::timed_out(target.clone(), budget_ms)));
                }
                std::thread::sleep(std::time::Duration::from_millis(20));
            }
            Err(error) => return Some(Err(error.into())),
        }
    }

    let output = match child.wait_with_output() {
        Ok(output) => output,
        Err(error) => return Some(Err(error.into())),
    };
    if !output.status.success() {
        let message = String::from_utf8_lossy(&output.stderr).trim().to_owned();
        return Some(Ok(TargetReport::failed(
            target.clone(),
            if message.is_empty() {
                "target subprocess failed".to_owned()
            } else {
                message
            },
        )));
    }
    Some(serde_json::from_slice(&output.stdout).map_err(Into::into))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::cli::{Cli, Command as Subcommand};
    use clap::Parser;

    #[test]
    fn workers_round_trip_shared_arguments() {
        let Subcommand::Scan(scan) = Cli::try_parse_from([
            "dovod",
            "scan",
            "sum example.json",
            "--solver",
            "z3",
            "--theory",
            "nia",
            "--fixed",
            "public",
            "--targets",
            "intermediates",
            "--max-range-bits",
            "16",
        ])
        .unwrap()
        .command
        else {
            unreachable!()
        };
        for name in ["scan-target", "refine-circuit"] {
            let mut cmd = worker_command(name, &scan, 3, 5).unwrap();
            if name == "scan-target" {
                cmd.args(["--witness", "7"]);
            }
            let parsed =
                Cli::try_parse_from(std::iter::once(cmd.get_program()).chain(cmd.get_args()))
                    .unwrap();
            let (args, p, c) = match parsed.command {
                Subcommand::ScanTarget(a) => (a.scan, a.program_index, a.circuit_index),
                Subcommand::RefineCircuit(a) => (a.scan, a.program_index, a.circuit_index),
                _ => unreachable!(),
            };
            assert_eq!((p, c), (3, 5));
            assert_eq!(args.artifact, scan.artifact);
            assert_eq!(args.engine().unwrap(), scan.engine().unwrap());
            assert_eq!(args.fixed.as_str(), "public");
            assert_eq!(args.targets.as_str(), "intermediates");
            assert_eq!(args.max_range_bits, 16);
        }
    }
}
