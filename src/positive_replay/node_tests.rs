use super::*;
#[test]
fn fixed_projection_and_cost() {
    let prior = catalog().unwrap();
    let more = controls().unwrap();
    assert_eq!(more.len(), 12);
    let mut all = prior;
    all.extend(more);
    for (n, r) in all.iter().enumerate() {
        assert!(
            all[..n]
                .iter()
                .all(|v| v.bytecode != r.bytecode && v.sha != r.sha)
        );
        let mut trace = Vec::new();
        let mut anon = r.clone();
        anon.id.clear();
        anon.sha.clear();
        let e = nodes::build(anon, |i, w, num| trace.push((i, w, num))).unwrap();
        let receipt = verify(&e).unwrap();
        assert_eq!(receipt.checks.len(), trace.len());
        for ((i, w, m), item) in trace.iter().zip(&receipt.checks) {
            assert_eq!((*i, *w), (item.function, item.witness));
            println!("R24,{},{i},{w},{m},{}", r.id, item.coefficients.len());
        }
    }
}
#[test]
fn quartic_needs_fifth_point() {
    // The difference is T(T-1)(T-2)(T-3).
    let p = |t: u32| t.pow(4) + 11 * t * t;
    let q = |t: u32| 6 * t.pow(3) + 6 * t;
    assert!((0..4).all(|t| p(t) == q(t)));
    assert_ne!(p(4), q(4));
    assert_eq!(
        nodes::interpolate(&[0, 1, 2, 3, 4].map(|x| F::from(p(x)))).unwrap(),
        [0, 0, 11, 0, 1]
    );
}
#[test]
fn exact_small_basis() {
    let p = nodes::interpolate(&[0u32, 1, 16, 81, 256].map(F::from)).unwrap();
    assert_eq!(p, vec![0, 0, 0, 0, 1]);
    assert_eq!(nodes::interpolate(&[F::zero()]).unwrap(), [0]);
    assert!(nodes::interpolate(&[-F::one()]).is_err());
    assert!(nodes::interpolate(&[F::one(); 6]).is_err());
}
#[test]
fn all_old_coefficients() {
    for mut r in catalog().unwrap() {
        let old = make_entry(r.clone(), 256).unwrap();
        r.id.clear();
        r.sha.clear();
        let new = nodes::construct(r).unwrap();
        assert_eq!(new.trace, old.trace);
        assert_eq!(new.coefficients, old.coefficients);
        assert!(verify(&new).is_ok());
    }
}
