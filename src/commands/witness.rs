//! `feasible`, `witness-inputs`, `check-witness`: checks of a given input
//! assignment or witness file against the circuit.

use acir::FieldElement;
use color_eyre::eyre::{Context, Result, eyre};

use crate::artifact;
use crate::cli::*;
use crate::dynamic::certify;
use crate::translate;

/// Check whether a witness file satisfies the circuit, and print it.
///
/// Useful on its own — it answers "would a verifier accept this?" for any
/// witness, including one someone else claims is a forgery — and it is how a
/// published attack witness gets checked against this crate's own evaluator.
pub(crate) fn check_witness(args: WitnessInputsArgs) -> Result<()> {
    let loaded = artifact::load_programs(&args.artifact)?;
    let program = loaded
        .programs
        .first()
        .ok_or_else(|| eyre!("artifact contains no program"))?;
    let circuit = program
        .program
        .functions
        .first()
        .ok_or_else(|| eyre!("program contains no circuit"))?;

    let raw = std::fs::read(&args.witness)
        .wrap_err_with(|| format!("failed to read witness {}", args.witness.display()))?;
    let stack = acir::native_types::WitnessStack::<FieldElement>::deserialize(&raw)
        .map_err(|error| eyre!("failed to parse witness file: {error}"))?;
    let item = stack
        .peek()
        .ok_or_else(|| eyre!("witness file carries no witness map"))?;

    let assignment: certify::WitnessValues = item
        .witness
        .clone()
        .into_iter()
        .map(|(witness, value)| (witness.witness_index(), value))
        .collect();

    let component = assignment
        .keys()
        .map(|witness| *witness as usize + 1)
        .collect::<std::collections::BTreeSet<_>>();
    let certificate = certify::certify(
        circuit,
        &component,
        &std::collections::BTreeSet::new(),
        None,
        &assignment,
        &assignment,
    );

    println!(
        "{:?} after {} opcode(s)",
        certificate.status, certificate.checked_opcodes
    );
    if let Some(detail) = &certificate.detail {
        println!("  {detail}");
    }
    println!(
        "returns: {}",
        circuit
            .return_values
            .0
            .iter()
            .map(|witness| format!(
                "w{}={}",
                witness.witness_index(),
                assignment
                    .get(&witness.witness_index())
                    .map(ToString::to_string)
                    .unwrap_or_else(|| "?".to_owned())
            ))
            .collect::<Vec<_>>()
            .join(", ")
    );
    for (witness, value) in &assignment {
        println!("  w{witness} = {value}");
    }
    Ok(())
}

/// Extract the actual parameter values for `fuzz` and `label-mutant`.
pub(crate) fn witness_inputs(args: WitnessInputsArgs) -> Result<()> {
    let loaded = artifact::load_programs(&args.artifact)?;
    let program = loaded
        .programs
        .first()
        .ok_or_else(|| eyre!("artifact contains no program"))?;
    let circuit = program
        .program
        .functions
        .first()
        .ok_or_else(|| eyre!("program contains no circuit"))?;

    let raw = std::fs::read(&args.witness)
        .wrap_err_with(|| format!("failed to read witness {}", args.witness.display()))?;
    let stack = acir::native_types::WitnessStack::<FieldElement>::deserialize(&raw)
        .map_err(|error| eyre!("failed to parse witness file: {error}"))?;
    let item = stack
        .peek()
        .ok_or_else(|| eyre!("witness file carries no witness map"))?;

    let mut inputs = std::collections::BTreeMap::new();
    for witness in circuit
        .private_parameters
        .iter()
        .chain(circuit.public_parameters.0.iter())
    {
        if let Some(value) = item.witness.get(witness) {
            // Decimal, as `fuzz --inputs` and `label-mutant` parse it: the
            // field's own `Display` switches to hex for large values.
            inputs.insert(
                witness.witness_index().to_string(),
                crate::field::to_decimal(*value),
            );
        }
    }

    serde_json::to_writer(std::io::stdout(), &inputs)?;
    println!();
    Ok(())
}

/// Re-check an assignment independently of the mutation search's opcode walk.
pub(crate) fn feasible(args: FeasibleArgs) -> Result<()> {
    let loaded = artifact::load_programs(&args.artifact)?;
    let program = loaded
        .programs
        .first()
        .ok_or_else(|| eyre!("artifact contains no program"))?;
    let circuit = program
        .program
        .functions
        .first()
        .ok_or_else(|| eyre!("program contains no circuit"))?;

    let values = serde_json::from_str::<std::collections::BTreeMap<String, String>>(&args.inputs)?;

    let mut seed = std::collections::BTreeMap::new();
    for (witness, value) in values {
        let index = witness.parse::<usize>()?;
        let parsed = value
            .parse::<num_bigint::BigUint>()
            .map_err(|error| eyre!("bad value for w{index}: {error}"))?;
        seed.insert(index + 1, parsed);
    }
    let (constants, violation) = translate::evaluate_with_inputs(circuit, &seed);
    if let Some(reason) = &violation {
        println!("rejected");
        eprintln!("{reason}");
        return Ok(());
    }
    // Partial assignments may leave constraints unevaluated.
    let (evaluated, total) = translate::constraint_coverage(circuit, &constants);
    if evaluated < total {
        println!("undecided: {evaluated} of {total} constraint(s) could be evaluated");
    } else {
        println!("no-violation ({total} constraint(s) evaluated)");
    }
    Ok(())
}
