use super::{evaluate, remaining_terms, replay};
use serde_json::json;

#[test]
fn minimum_uses_whole_differences_and_shares_coordinates() {
    // Each sum of three letters needs two fixed letters. The common pair wins.
    let report = evaluate(4, vec![vec![1, 2, 4], vec![8, 4, 2]]).unwrap();
    assert_eq!(report["t"], 2);
    assert_eq!(report["k"], 2);
    assert_eq!(report["coordinates"], json!([1, 2]));
    assert_eq!(report["mask"], 6);
    assert_eq!(evaluate(3, vec![vec![1, 2, 4]]).unwrap()["mask"], 3);
}

#[test]
fn malformed_and_oversized_models_fail_closed() {
    for (variables, rows, expected) in [
        (0, vec![vec![0]], "variables"),
        (13, vec![vec![1]], "variables"),
        (3, vec![], "row count"),
        (3, vec![vec![1]; 129], "row count"),
        (3, vec![vec![]], "monomial count"),
        (3, vec![vec![0, 1, 2, 4]], "monomial count"),
        (3, vec![vec![1, 2, 1]], "duplicate monomial"),
        (3, vec![vec![0, 0]], "duplicate monomial"),
        (2, vec![vec![0, 1], vec![1, 0]], "duplicate row"),
        (3, vec![vec![8]], "outside"),
        (12, vec![vec![u64::MAX]], "outside"),
        (3, vec![vec![7]], "degree"),
        (4, vec![vec![3, 12]], "arity"),
    ] {
        let message = evaluate(variables, rows).unwrap_err();
        assert!(message.contains(expected), "{message}");
    }
}

#[test]
fn replay_collects_over_f2_and_counts_all_branches() {
    // Each row 1+x+xy leaves either 1 or y when x is fixed.
    let report = evaluate(4, vec![vec![0, 1, 3], vec![0, 4, 12]]).unwrap();
    assert_eq!(report["mask"], 5);
    assert_eq!(report["assignments_checked"], 4);
    assert_eq!(report["max_remaining_terms"], 1);
    assert_eq!(report["smaller_subsets_rejected"], 5);
    let unchanged = evaluate(1, vec![vec![0], vec![1, 0]]).unwrap();
    assert_eq!(unchanged["assignments_checked"], 1);
    assert_eq!(unchanged["max_remaining_terms"], 2);
    assert_eq!(unchanged["coordinates"], json!([]));
}

#[test]
fn rejects_mutated_witness_and_strict_superset() {
    let rows = [vec![1, 2, 4]];
    assert!(replay(3, &rows, 1).is_err()); // all zero would hide the third term
    assert!(replay(3, &rows, 7).is_err()); // sufficient but not minimal
    assert_eq!(remaining_terms(&rows[0], 7, 7), 1); // three copies of 1
    assert_eq!(remaining_terms(&rows[0], 7, 0), 0);
}

#[test]
fn at_both_caps_each_pair_requires_a_fixed_endpoint() {
    let mut rows = Vec::new();
    for i in 0..12 {
        for j in 0..i {
            rows.push(vec![0, 1 << i, 1 << j]);
        }
    }
    rows.extend(
        (1u64..4096)
            .filter(|m| m.count_ones() <= 2)
            .take(128 - rows.len())
            .map(|m| vec![m]),
    );
    let r = evaluate(12, rows).unwrap();
    assert_eq!(r["row_count"], 128);
    assert_eq!(r["t"], 11);
    assert_eq!(r["mask"], 2047);
    assert_eq!(r["assignments_checked"], 2048);
    assert_eq!(r["smaller_subsets_rejected"], 4083);
}

// P10 §§4–6, d=3: C1 is just 1+p. P13 §6 changes U to 1+U.
fn p10(y: u64, flip: bool) -> Vec<Vec<u64>> {
    let (a, b, p, u, v) = (1, 2, 8, 16, 32);
    let mut rows = vec![
        vec![0, p],
        vec![p | u, p | a],
        vec![p | v, p | b],
        vec![y, u | v],
    ];
    if flip {
        rows[1].push(p);
        rows[3].push(v);
    }
    rows
}

#[test]
fn p10_and_p13_truth_tables_and_single_deletions() {
    for flip in [false, true] {
        let rows = p10(4, flip);
        let report = evaluate(6, rows.clone()).unwrap();
        assert_eq!(report["k"], if flip { 2 } else { 0 });
        assert_eq!(report["t"], if flip { 1 } else { 0 });
        assert_eq!(
            report["coordinates"],
            if flip { json!([4]) } else { json!([]) }
        );
        let mut extensions = [0; 4];
        let mut essential = [false; 4];
        for point in 0..64u64 {
            let violated: Vec<_> = rows
                .iter()
                .enumerate()
                .filter(|(_, row)| row.iter().filter(|&&m| point & m == m).count() % 2 == 1)
                .map(|(i, _)| i)
                .collect();
            let inputs = (point & 3) as usize;
            let correct = (point & 4 != 0) == (inputs == 3);
            if violated.is_empty() {
                extensions[inputs] += 1;
                assert!(correct);
            } else if let [i] = violated.as_slice() {
                essential[*i] |= !correct;
            }
        }
        assert_eq!(extensions, [1; 4]);
        assert_eq!(essential, [true; 4]);
        // A changed row can keep the histogram while changing the optimum.
        if flip {
            let mut changed = rows;
            changed[3] = vec![1, 2, 4];
            let altered = evaluate(6, changed).unwrap();
            assert_eq!(altered["k"], report["k"]);
            assert_ne!(altered["t"], report["t"]);
        }
    }
}

#[test]
fn s01_small_joint_core_compares_actual_external_spaces() {
    // S01 §4 first exception: a,b,t are bits 0..2. G=(t+δ0,δ1)
    // where δi=[a=1,t=0,b=i]. Common zero at the origin.
    let core = [vec![4, 1, 5, 3, 7], vec![3, 7]];
    let space = |leaf: &[Vec<u64>], d| external_space(&core, leaf, d);
    let long = [vec![64, 3, 8 | 16 | 32], vec![8]];
    let base = space(&[], 4);
    assert_eq!(base.len(), 1 << 5);
    assert_eq!(space(&long, 3), space(&[], 3));
    assert_eq!(space(&long, 4), base);
    let ab = 1 << 3;
    assert!(!base.contains(&ab));
    // P01 A, not Б: selectors x and 1+x. x stays free. The expanded
    // four-term rows are only used here, never fed to the P13 API.
    let selectors = vec![
        vec![24, 9],
        vec![16, 1, 24, 9],
        vec![40, 10],
        vec![32, 2, 40, 10],
        vec![64, 48],
    ];
    let mut expected = base.clone();
    expected.extend(base.iter().map(|&f| f ^ ab));
    assert_eq!(expected.len(), 1 << 6);
    for leaf in [p10(64, false), p10(64, true), selectors] {
        assert_eq!(space(&leaf, 3), space(&[], 3));
        assert_eq!(space(&leaf, 4), expected);
    }
}

// Only the fixed seven-letter fixture: one u128 stores the coefficients
// of its 128 square-free monomials. Charge formal degree *before* reduction
// by the Boolean field rows (S01 §1), not the degree of the resulting sum.
fn external_space(
    core: &[Vec<u64>],
    leaf: &[Vec<u64>],
    budget: u32,
) -> std::collections::BTreeSet<u128> {
    let mut pivots = [0u128; 128];
    for row in core.iter().chain(leaf) {
        let degree = row.iter().map(|m| m.count_ones()).max().unwrap();
        for shift in 0..128u64 {
            if degree + shift.count_ones() > budget {
                continue;
            }
            let mut column = row.iter().fold(0u128, |v, &m| v ^ (1u128 << (m | shift)));
            while column != 0 {
                let i = column.ilog2() as usize;
                if pivots[i] == 0 {
                    pivots[i] = column;
                    break;
                }
                column ^= pivots[i];
            }
        }
    }
    // Any hidden pivot has index >=8; the largest such index cannot
    // cancel. The first eight slots thus span exactly the intersection.
    let mut space = std::collections::BTreeSet::from([0]);
    for &v in &pivots[..8] {
        if v != 0 {
            let translated: Vec<_> = space.iter().map(|&p| p ^ v).collect();
            space.extend(translated);
        }
    }
    space
}

#[test]
fn all_local_trinomials_match_truth_table_coefficients() {
    // All supports on three coordinates except the cubic. Recover ANF
    // coefficients by summing values over each monomial's subcube.
    for a in 0..7u64 {
        for b in 0..a {
            for c in 0..b {
                let row = vec![a, b, c];
                let mut best = (4, 0);
                for mask in 0..8u64 {
                    let mut valid = true;
                    for ones in (0..8u64).filter(|v| v & mask == *v) {
                        let mut count = 0;
                        for support in (0..8u64).filter(|s| s & mask == 0) {
                            let mut coeff = false;
                            for point in (0..8u64).filter(|p| p & support == *p) {
                                for &m in &row {
                                    coeff ^= (point | ones) & m == m;
                                }
                            }
                            count += usize::from(coeff);
                        }
                        assert_eq!(remaining_terms(&row, mask, ones), count);
                        valid &= count <= 2;
                    }
                    if valid {
                        best = best.min((mask.count_ones(), mask));
                    }
                }
                let result = evaluate(3, vec![row]).unwrap();
                assert_eq!(result["mask"], best.1);
                assert_eq!(result["t"], best.0);
            }
        }
    }
}
