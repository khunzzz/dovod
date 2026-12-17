use super::*;

#[test]
fn bounded_n_before_building_the_family() {
    for n in [0, 3, u32::MAX] {
        assert!(evaluate(n).unwrap_err().contains("1..=2"));
    }
}
#[test]
fn two_copy_grids_and_transfer_match_v14() {
    let r = evaluate(2).unwrap();
    assert_eq!(r["dimension"], 32);
    assert_eq!(r["selectors"], 42);
    assert_eq!(r["grid"]["p_nodes"], 50);
    assert_eq!(r["grid"]["s_nodes"], 31);
    assert_eq!(r["grid"]["immobile_image_rank"], 3);
    assert_eq!(
        r["grid"]["p_star_numerators"],
        serde_json::json!([3, 15, 3, 3, 3, 3, 3, 3, 3])
    );
    assert_eq!(r["transfer"]["affine_dimension"], 152);
    assert_eq!(r["r_a"], 11);
}
#[test]
fn reject_free_private_products_and_unpriced_selectors() {
    let mut f = Family::build(1).unwrap();
    f.p[1].0[0] = f.budget[0] / 2;
    assert!(check(&f).unwrap_err().contains("private"));
    let mut f = Family::build(2).unwrap();
    f.s[1].0[2] -= 1;
    assert!(check(&f).unwrap_err().contains("selector"));
}
#[test]
fn shared_upper_map_checks_mixed_and_diagonal_terms() {
    for n in 1..=2 {
        let r = evaluate(n).unwrap();
        assert_eq!(r["upper"]["image_rank"], 5);
        let k = 7 * n;
        assert_eq!(r["upper"]["linear_terms"], k);
        assert_eq!(r["upper"]["mixed_terms"], k * (k - 1) / 2);
        assert_eq!(r["upper"]["paid_s_pairs"], 21 * n * n);
        assert_eq!(r["upper"]["paid_p_pairs"], 7 * n * n);
    }
}
#[test]
fn independent_v14_paid_matrix_histograms() {
    let r = evaluate(2).unwrap();
    let lower = &r["lower"];
    assert_eq!(lower["killed_c_directions"], 6);
    assert_eq!(lower["systems"][0]["histogram"], json!([[241, false, 1]]));
    assert_eq!(
        lower["systems"][1]["histogram"],
        json!([[224, false, 7], [226, false, 8]])
    );
    assert_eq!(
        lower["systems"][2]["histogram"],
        json!([[207, false, 21], [209, false, 7], [210, true, 7]])
    );
    for n in 1..=2 {
        let r = evaluate(n).unwrap();
        assert_eq!(r["rho"], 5);
        assert_eq!(r["gap"], 4 * n - 2);
        assert_eq!(r["lower"]["systems"][2]["compatible"], 7);
    }
}
#[test]
fn paired_price_checks_cover_every_h_not_just_the_first() {
    let mut f = Family::build(2).unwrap();
    f.p[f.h[1] + 1].0[3] -= 1;
    assert!(check(&f).unwrap_err().contains("copy"));
}
#[test]
fn reject_mismatched_auxiliary_pair_even_if_span_is_unchanged() {
    let mut f = Family::build(1).unwrap();
    f.split.swap(2, 3);
    assert!(check(&f).unwrap_err().contains("pair"));
}
#[test]
fn bind_sigma_and_t_in_both_copies() {
    for (bit, reason) in [(8 << 21, "sigma"), (1, "diagonal")] {
        let mut f = Family::build(2).unwrap();
        f.s[29].1 ^= bit;
        f.split[29].1 ^= bit;
        assert!(upper::check(&f).unwrap_err().contains(reason));
        assert!(check(&f).is_err());
    }
}

#[test]
fn removing_an_h_coordinate_breaks_the_projector() {
    let mut f = Family::build(1).unwrap();
    f.keep ^= 1 << f.h[0];
    assert!(check(&f).unwrap_err().contains("projector"));
}

#[test]
fn one_copy_normalization_and_truth_table() {
    let f = Family::build(1).unwrap();
    assert_eq!((f.p.len(), f.s.len()), (21, 28));
    for z in 0u32..128 {
        let indices: Vec<_> = linear::bits(z).map(|j| j as u32 + 1).collect();
        let m = indices.iter().fold(0, |a, &b| a ^ b);
        let mut out = model::q(m);
        for (k, &i) in indices.iter().enumerate() {
            for &j in &indices[..k] {
                out ^= (1..8)
                    .find(|&x| linear::dot(x, i) == 0 && linear::dot(x, j) == 0)
                    .unwrap();
            }
        }
        let actual = linear::bits(z).fold(0, |a, j| a ^ f.pi(f.s[15 + 2 * j].1));
        assert_eq!(actual, out ^ ((m & 6) << 2));
    }
}
