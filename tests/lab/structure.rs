use super::*;
fn run(input: Value) -> Value {
    report(lab(&["structure", "-"], &input))
}
#[test]
fn cut_tree_is_not_a_claim_about_arbitrary_generators() {
    let x = run(json!({"kind":"cuts","labels":[[2,0],[1,1],[0,2]],"target":[[3,0],[2,2],[1,1]]}));
    assert_eq!(x["compatible"], true);
    assert_eq!(x["tree_weight"], 6);
    assert_eq!(x["owners"], json!([0, 0, 1]));
    let triangle =
        run(json!({"kind":"cuts","labels":[[1,0,0],[0,1,0],[0,0,1]],"target":[[0,0,0]]}));
    assert_eq!(triangle["compatible"], false);
    assert!(triangle["owners"][0].is_null());
}
#[test]
fn local_literals_charge_before_reduction() {
    for p in [2, 3, 5, 7] {
        let x = run(json!({"kind":"block","prime":p,"variables":2,"patterns":[[1,0],[3,1],[3,3]]}));
        assert_eq!(x["degree"], 2);
        assert_eq!(x["minimum_violations"], 1);
        let y = run(json!({"kind":"block","prime":p,"variables":2,"patterns":[[1,0],[3,1]]}));
        assert!(y["degree"].is_null());
        assert_eq!(y["minimum_violations"], 0);
    }
}
#[test]
fn tent_inverts_the_separator_bound_strictly() {
    for (slope, minimum) in [
        (1, 2),
        (18, 9),
        (19, 10),
        (32, 16),
        (33, 17),
        (46, 23),
        (47, 29),
    ] {
        let row = run(json!({"kind":"tent","prime":2,"width":6,"slope":slope}));
        assert_eq!(row["lower_bound"], minimum.to_string());
    }
}

#[test]
fn dictionary_preserves_joint_budgets_not_only_individual_ones() {
    let data = json!({"prime":3,"weights":[[1,0],[0,1]],"records":[
        {"query":[1,0],"products":[[1,3]]},
        {"query":[1,0],"products":[[3,1]]},
        {"query":[1,0],"products":[[2,2]]},
        {"query":[0,1],"products":[[2,2]]},
        {"query":[1,1],"products":[[2,2]]},
        {"query":[0,1],"products":[[1,3],[3,1]]}
    ]});
    let out = report(lab(&["dictionary", "-"], &data));
    assert_eq!(out["indices"], json!([0, 1, 2, 3]));
    assert_eq!(out["costs"][5], json!([3, 3]));
    let mut invalid = data;
    invalid["records"][2]["query"] = json!([3, 0]);
    let out = lab(&["dictionary", "-"], &invalid);
    assert!(!out.status.success() && out.stdout.is_empty());
}
#[test]
fn burnside_preserves_translations_and_both_label_sets() {
    let run = |arg| report(lab(&["conflict", "-"], &arg));
    let simple = run(json!({"kind":"orbits","bits":2,"labels":[],"fixed":[],"supports":[1,2,3]}));
    // The square has six two-colourings up to reflections and rotations.
    assert_eq!(simple["orbits"], 6);
    assert_eq!(simple["permutations"], 2);
    let reduced = run(json!({"kind":"orbits","bits":2,"labels":[1],"fixed":[],"supports":[1,2,3]}));
    assert_eq!(reduced["orbits"], 7);
    let bad = lab(
        &["conflict", "-"],
        &json!({"kind":"orbits","bits":3,"labels":[],"fixed":[],"supports":[3]}),
    );
    assert!(!bad.status.success() && bad.stdout.is_empty());
}
#[test]
fn dual_signature_screen_matches_direct_enumeration() {
    let tables: Vec<u64> = (0..16).collect();
    let accepted = report(lab(
        &["conflict", "-"],
        &json!({"kind":"signatures","bits":2,"labels":[1,2],"common":[0],"alternatives":[[],[]],"tables":tables}),
    ));
    let direct: Vec<_> = tables
        .iter()
        .enumerate()
        .filter_map(|(i, &g)| {
            let parity = |x: u64| x.count_ones() % 2;
            (0..16u64)
                .any(|h| parity(g & h) == 0 && parity(g & h & 10) == 1 && parity(g & h & 12) == 1)
                .then_some(i)
        })
        .collect();
    assert_eq!(accepted["passing_indices"], json!(direct));
    let variant = report(lab(
        &["conflict", "-"],
        &json!({"kind":"signatures","bits":2,"labels":[1,2],"common":[],"alternatives":[[0],[0]],"tables":[1,2,4,8]}),
    ));
    assert_eq!(variant["passing_indices"], json!([1, 2, 3]));
}
