use super::super::build;
use super::*;

#[test]
fn full_partition() {
    let p = build(1).unwrap();
    let a = packet(&p, 1).unwrap();
    assert_eq!(a, packet(&p, 2).unwrap());
    assert_eq!(a.groups[0].rows.len(), 78);
    assert_eq!(a.groups[1].rows.len(), 448);
    assert_eq!(a.groups[0].representatives.len(), 32);
    assert_eq!(a.groups[1].representatives.len(), 86);
    assert!(packet(&p, 0).is_err());
}

#[test]
fn nonseparating_point_is_not_a_certificate() {
    let p = build(1).unwrap();
    assert!(group(&p, &[0, 0]).is_err());
    assert!(group(&p, &[1, 1]).is_err());
    assert!(group(&p, &[0, 1]).is_ok());
}

#[test]
fn labels_are_not_an_oracle() {
    let mut p = build(1).unwrap();
    let a = packet(&p, 1).unwrap();
    p.programs.reverse();
    for r in &mut p.programs {
        r.id.clear();
    }
    assert_eq!(a, packet(&p, 1).unwrap());
}

#[test]
fn duplicate_position_is_an_error() {
    let mut p = build(1).unwrap();
    let item = p.programs.iter().find(|b| b.refs.len() > 2).unwrap();
    let duplicate = super::super::Binding {
        id: String::new(),
        sha: item.sha.clone(),
        refs: item.refs.clone(),
    };
    p.programs.push(duplicate);
    assert!(packet(&p, 1).is_err());
}

#[test]
fn distinct_arguments_do_not_reuse_a_value() {
    let mut algebra = Algebra::default();
    let x = Form::basis(1, F::from(3u32));
    let mut shifted = x.clone();
    shifted.add(F::one(), &Form::constant(F::one()));
    let mut y = algebra.square(&x);
    let z = algebra.square(&shifted);
    assert_ne!(y.key(), z.key());
    assert_eq!(z.value, F::from(16u32));
    y.add(-F::one(), &algebra.square(&x));
    assert_eq!(y.key(), Form::constant(F::zero()).key());
    assert_eq!(algebra.squares.len(), 2);
}

#[test]
fn reuse_keeps_entire_packet() {
    let p = build(1).unwrap();
    let mut out = with_reuse(&p, 1).unwrap();
    assert_eq!(out, with_reuse(&p, 2).unwrap());
    assert!(with_reuse(&p, 0).is_err());
    for g in &mut out.groups {
        let counts = g.reuse.take().unwrap();
        assert!(counts.hits > 0 && counts.saved > counts.hits);
        assert_eq!(counts.expanded + counts.saved, g.calls);
    }
    assert_eq!(
        serde_json::to_vec(&out).unwrap(),
        serde_json::to_vec(&packet(&p, 1).unwrap()).unwrap()
    );
}

#[test]
fn lookup_checks_arity_and_order() {
    assert!(identity(2, 2, &[0, 1]));
    for x in [&[1, 0][..], &[0, 0], &[0], &[2, 3], &[]] {
        assert!(!identity(2, 2, x));
    }
    assert!(!identity(1, 2, &[0]));
}

#[test]
fn nested_identity_wiring_cannot_use_root_values() {
    let p = build(1).unwrap();
    for point in [&[17u32][..], &[17, 31]] {
        let mut fast = compute_group(&p, point, true).unwrap();
        fast.reuse.take().unwrap();
        assert_eq!(fast, group(&p, point).unwrap());
    }
    assert!(compute_group(&p, &[0, 0], true).is_err());
}
