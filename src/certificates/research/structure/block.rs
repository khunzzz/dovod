//! T024-gap: least paid degree on a complete Boolean cube. Work by
//! evaluations, so the matrix dimensions do not depend on the field size.
use super::super::prime::Span;
use color_eyre::eyre::{Result, ensure};
use serde_json::{Value, json};

pub(super) fn evaluate(p: u16, n: usize, patterns: &[[usize; 2]]) -> Result<Value> {
    ensure!(
        matches!(p, 2 | 3 | 5 | 7) && (1..=6).contains(&n),
        "unsupported field or cube"
    );
    let end = 1 << n;
    ensure!(
        (1..=64).contains(&patterns.len())
            && patterns
                .iter()
                .all(|&[mask, val]| mask != 0 && mask < end && val & !mask == 0),
        "invalid literal patterns"
    );
    let minimum = (0..end)
        .map(|x| {
            patterns
                .iter()
                .filter(|&&[mask, val]| x & mask == val)
                .count()
        })
        .min()
        .unwrap();
    let mut span = Span::new(p, end);
    let mut ranks = vec![];
    let mut degree = None;
    for d in 1..=n {
        for &[mask, val] in patterns {
            for shift in 0..end {
                // A repeated literal either vanishes or gives the old column.
                if shift & mask != 0 || (mask | shift).count_ones() as usize != d {
                    continue;
                }
                span.insert(
                    (0..end)
                        .map(|x| u16::from(x & mask == val && x & shift == shift))
                        .collect(),
                );
            }
        }
        let mut extended = span.clone();
        let independent = extended.insert(vec![1; end]);
        ranks.push([span.rank(), extended.rank()]);
        if !independent {
            degree = Some(d);
            break;
        }
    }
    ensure!(degree.is_some() == (minimum > 0), "rank and table disagree");
    Ok(json!({"minimum_violations":minimum,"degree":degree,"ranks":ranks}))
}
