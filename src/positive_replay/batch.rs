//! Closed batch of positive math exercises. No user paths or external programs.
use super::*;
use std::time::Instant;

fn inputs() -> Result<Vec<Reference>> {
    let mut all = catalog()?;
    all.extend(controls()?);
    for (i, r) in all.iter().enumerate() {
        ensure!(
            all[..i]
                .iter()
                .all(|q| q.id != r.id && q.sha != r.sha && q.bytecode != r.bytecode),
            "duplicate control"
        );
    }
    Ok(all)
}
fn process(
    items: &[Reference],
    start: usize,
    stride: usize,
    rounds: u8,
) -> Result<Vec<(usize, Receipt)>> {
    let mut first = Vec::with_capacity(items.len() / stride);
    for pass in 0..rounds {
        for (p, i) in (start..items.len()).step_by(stride).enumerate() {
            let entry = nodes::construct(items[i].clone())?;
            let mut proof = verify_policy(&entry, false)?;
            if i >= 24 {
                proof.scope = "rnd024_fold_fixed_local_argument";
            }
            if pass == 0 {
                first.push((i, proof));
            } else {
                ensure!(first[p] == (i, proof), "non-repeatable certificate");
            }
        }
    }
    Ok(first)
}
fn execute(items: &[Reference], jobs: u8, rounds: u8) -> Result<Vec<Receipt>> {
    ensure!(
        items.len() == 36 && (1..=2).contains(&jobs) && (1..=32).contains(&rounds),
        "batch shape"
    );
    let mut out = if jobs == 1 {
        process(items, 0, 1, rounds)?
    } else {
        std::thread::scope(|s| -> Result<_> {
            let right = s.spawn(|| process(items, 1, 2, rounds));
            let left = process(items, 0, 2, rounds);
            let other = right.join().map_err(|_| eyre!("batch worker failed"))?;
            let mut result = left?;
            result.extend(other?);
            Ok(result)
        })?
    };
    out.sort_unstable_by_key(|q| q.0);
    ensure!(
        out.len() == items.len()
            && out
                .iter()
                .enumerate()
                .all(|(i, (j, r))| i == *j && r.id == items[i].id && r.sha == items[i].sha),
        "batch order"
    );
    Ok(out.into_iter().map(|(_, r)| r).collect())
}
pub(crate) fn run(jobs: u8, rounds: u8, measure: bool) -> Result<()> {
    let items = inputs()?;
    let start = Instant::now();
    let out = execute(&items, jobs, rounds)?;
    let elapsed = start.elapsed();
    let bytes = serde_json::to_string(&out)?;
    if measure {
        eprintln!("kernel_ns={}", elapsed.as_nanos());
    }
    println!("{bytes}");
    Ok(())
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn equal_order_and_scopes() {
        let work = inputs().unwrap();
        let a = execute(&work, 1, 1).unwrap();
        assert_eq!(a, execute(&work, 2, 2).unwrap());
        assert_eq!(a.len(), 36);
        assert_eq!(a.iter().map(|r| r.checks.len()).sum::<usize>(), 150);
        for (i, r) in a.iter().enumerate() {
            assert_eq!(r.id, work[i].id);
            assert_eq!(
                r.scope,
                if i < 24 {
                    "rnd009_fold_fixed_local_argument"
                } else {
                    "rnd024_fold_fixed_local_argument"
                }
            );
        }
    }
    #[test]
    fn refuse_partial_and_bad_jobs() {
        let mut work = inputs().unwrap();
        assert!(execute(&work[..35], 2, 1).is_err());
        for (j, r) in [(0, 1), (3, 1), (1, 0), (2, 33)] {
            assert!(execute(&work, j, r).is_err());
        }
        work[35].bytecode.functions.clear();
        assert!(execute(&work, 2, 1).is_err());
    }
    #[test]
    fn both_policies_reject_a_wrong_coefficient() {
        let r = inputs().unwrap().remove(0);
        let mut e = nodes::construct(r).unwrap();
        e.coefficients[0][1][0] += 1;
        for split in [true, false] {
            assert!(verify_policy(&e, split).is_err());
        }
    }
}
