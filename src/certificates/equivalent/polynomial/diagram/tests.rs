use super::*;

// Interpret the stored graph by its edge semantics, with no diagram operations.
fn value(g: &Diagram, e: Edge, point: &[F]) -> F {
    if e.id == 0 {
        return e.k;
    }
    let n = g.nodes[e.id - 1];
    e.k * (value(g, n.low, point) + point[n.var as usize] * value(g, Edge::unit(n.high), point))
}

fn direct(p: &Poly, point: &[F]) -> F {
    p.iter()
        .map(|(m, k)| m.iter().fold(*k, |v, &i| v * point[i as usize]))
        .fold(F::zero(), |a, b| a + b)
}

#[test]
fn diagram_operations_agree_with_the_complete_interpolation_grid() {
    // Individual degrees in each field variable are at most four after
    // multiplication. Five distinct points per coordinate suffice.
    let widths = [None, Some(1), None];
    let mut g = Diagram {
        fuel: 8_000_000,
        ..Default::default()
    };
    let mut polys = vec![Poly::new()];
    let terms = [
        vec![],
        vec![0],
        vec![1],
        vec![2],
        vec![0, 0],
        vec![0, 1],
        vec![1, 2],
        vec![2, 2],
        vec![0, 0, 1, 2, 2],
    ];
    for i in 0..18 {
        let p: Poly = terms
            .iter()
            .enumerate()
            .filter_map(|(j, m)| {
                let k = F::from(((i * i + j * 13 + i * j) % 11) as u32) - F::from(5u32);
                (!k.is_zero()).then(|| (m.clone(), k))
            })
            .collect();
        polys.push(p);
    }
    for p in &polys {
        let a = g.build(p, &widths).unwrap();
        for q in &polys {
            let b = g.build(q, &widths).unwrap();
            let sum = g.plus(a, b, 0).unwrap();
            let product = g.times(a, b, &widths, 0).unwrap();
            for x in 0..5u32 {
                for y in 0..5u32 {
                    for bit in 0..2u32 {
                        let point = [F::from(x), F::from(bit), F::from(y)];
                        let (u, v) = (direct(p, &point), direct(q, &point));
                        assert_eq!(value(&g, sum, &point), u + v);
                        assert_eq!(value(&g, product, &point), u * v);
                    }
                }
            }
        }
    }
}

#[test]
fn diagram_preserves_field_powers_and_respects_the_remaining_budget() {
    for bits in [None, Some(1), Some(2)] {
        let mut ring = Ring::default();
        ring.fresh(bits);
        let p = Poly::from([(vec![0, 0], F::one()), (vec![0], -F::one())]);
        assert_eq!(zero(&mut ring, &p).unwrap(), bits == Some(1));
        ring.fuel = 1;
        assert!(zero(&mut ring, &p).is_err());
    }
}

#[test]
fn diagram_never_drops_the_quotient_when_the_remainder_vanishes() {
    let mut ring = Ring::default();
    for _ in 0..65 {
        ring.fresh(None);
    }
    let sum: Poly = (0..65).map(|v| (vec![v], F::one())).collect();
    let t = ring.intern(&sum).unwrap();
    // The full expression t * sum has R=0 and Q=sum. It is not zero.
    let mut p = Poly::new();
    ring.product(&mut p, &t, &sum, F::one()).unwrap();
    assert!(!ring.identical(&p, &Poly::new()).unwrap());
    assert_eq!(ring.diagram_checks, 1);
}

#[test]
fn monic_products_agree_with_dense_long_division() {
    // All products of basis elements for small degrees, and the long
    // reductions at the degree limit. The oracle uses no diagram arithmetic.
    for d in (3..=12).chain([32, 64]) {
        let mut g = Diagram {
            fuel: 2_000_000,
            ..Default::default()
        };
        let coeff: Vec<_> = (0..d)
            .map(|i| F::from(((i * i + 3 * i + 7) % 13) as u32) - F::from(4u32))
            .collect();
        g.powers
            .insert(0, coeff.iter().copied().map(Edge::constant).collect());
        let mut basis = vec![Edge::unit(0)];
        for i in 1..d {
            basis.push(g.branch(0, Edge::zero(), basis[i - 1]).unwrap());
        }
        let cases: Vec<_> = if d <= 12 {
            (0..d).collect()
        } else {
            vec![0, 1, 2, d / 2, d - 2, d - 1]
        };
        for &i in &cases {
            for &j in &cases {
                let mut expected = vec![F::zero(); 2 * d];
                expected[i + j] = F::one();
                for k in (d..2 * d).rev() {
                    let lead = expected[k];
                    for (n, &x) in coeff.iter().enumerate() {
                        expected[k - d + n] += lead * x;
                    }
                }
                let mut got = g.times(basis[i], basis[j], &[None], 0).unwrap();
                for &e in &expected[..d] {
                    let (lo, hi) = g.split(got, 0);
                    assert_eq!(lo.id, 0);
                    assert_eq!(lo.k, e, "d={d}, i={i}, j={j}");
                    got = hi;
                }
                assert!(got.k.is_zero());
            }
        }
    }
}
