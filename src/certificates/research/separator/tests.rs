use super::evaluate;
use serde_json::{Value, json};

fn check(request: Value) -> Value {
    evaluate(&serde_json::to_vec(&request).unwrap()).unwrap()
}

#[test]
fn es03_separates_but_rejected_target_does_not() {
    // Variables a,b,x,z,u,w. The full indicator at zero contains all terms.
    for (extra, expected) in [(48, false), (49, true)] {
        let g: Vec<_> = (0..64)
            .filter(|m| ![0, 12, 13, extra].contains(m))
            .collect();
        let result = check(json!({"mode":"projection","variables":6,"d":7,"budget":9,
            "core":[g], "target":[7,19,23,51]}));
        assert_eq!(result["target"]["peak"], true);
        assert_eq!(result["target"]["long"], expected);
        assert_eq!(result["target"]["core"], false);
    }
}
#[test]
fn moments_require_joint_constraints_and_count_types() {
    let mut input = json!({"mode":"moments","leaf":{"separator":2,"weights":[[1,1],[1,1],[1,2],[2,1]],"loss":[0,0],"rows":[[3,4,8]]},"palette":[[1,1]],"nonempty":true});
    let ok = check(input.clone());
    assert_eq!(ok["joint"], false);
    assert_eq!(ok["universal"], true);
    input["palette"] = json!([[1, 1], [2, 1]]);
    let bad = check(input);
    assert_eq!(bad["universal"], false);
    assert_eq!(bad["minimum_extra"], 1);
    assert!(bad["failure"]["dual"].is_array());
}
#[test]
fn empty_palette_relaxes_each_fiber_only_for_nonempty_cores() {
    let mut r = json!({"mode":"moments","leaf":{"separator":2,"weights":[[1],[1],[1]],"loss":[0],"rows":[[4,3]]},"palette":[],"nonempty":true});
    assert_eq!(check(r.clone())["universal"], true);
    r["nonempty"] = json!(false);
    assert_eq!(check(r)["minimum_extra"], 0);
}
#[test]
fn cubic_and_block_quantifiers() {
    let mut r = json!({"mode":"block","leaf":{"separator":3,"weights":[[1],[1],[1],[1]],"rows":[[7,8]],"loss":[0]},"budget":[3],"nonempty":true,"free_h":true,"palette":[[1]]});
    assert_eq!(check(r.clone())["transfer"], true);
    r["nonempty"] = json!(false);
    assert_eq!(check(r.clone())["transfer"], false);
    r["nonempty"] = json!(true);
    r["leaf"] = json!({"separator":2,"weights":[[1],[1],[1]],"rows":[[3,4]],"loss":[0]});
    for d in 2..=4 {
        r["budget"] = json!([d]);
        assert_eq!(check(r.clone())["transfer"], d == 2);
    }
}
#[test]
fn fixed_palette_and_profile_losses() {
    let mut r = json!({"mode":"block","leaf":{"separator":2,"weights":[[1,1],[1,1],[1,2],[2,1]],"loss":[0,0],"rows":[[3,4,8]]},"palette":[[1,1],[2,1],[1,2]],"budget":[3,3],"nonempty":true,"free_h":false});
    assert_eq!(check(r.clone())["transfer"], false);
    r["leaf"]["loss"] = json!([1, 0]);
    assert_eq!(check(r.clone())["transfer"], true);
    r["leaf"]["loss"] = json!([0, 0]);
    r["palette"] = json!([[1, 1], [2, 1]]);
    r["budget"] = json!([5, 4]);
    assert_eq!(check(r)["transfer"], false);
}
#[test]
fn thresholds_and_constructed_controls() {
    for n in 2..=7 {
        for d in 7..=13 {
            let result = check(json!({"mode":"cost","variables":n,"d":d,"limit":1}));
            for w in result["controls"].as_array().unwrap() {
                let p = check(w["request"].clone());
                assert_eq!(p["target"]["peak"], true);
                assert_eq!(p["target"]["core"], false);
                if w["kind"] == "separation" {
                    assert_eq!(p["target"]["long"], false);
                }
            }
            if n == 5 && d == 7 {
                assert_eq!(result["m1"], 2);
                assert!(result["l"].is_null());
            }
            if n == 6 && d == 7 {
                assert_eq!(result["l"], 1);
                assert_eq!(result["l_plus"], 2);
                assert_eq!(result["first_budget"], 9);
            }
            if n == 3 {
                assert_eq!(result["local_price"], 3);
            }
        }
    }
}
#[test]
fn two_visits_against_full_shift_graph() {
    for d in 3..=5 {
        let result =
            check(json!({"mode":"visits","variables":3,"d":d,"budget":d+1,"core":[[4,3],[1,6]]}));
        assert_eq!(result["status"], "finite_control");
        assert_eq!(result["matches"], true);
        assert_eq!(result["essential"], true);
        assert_eq!(result["extensions"], json!([1, 1, 1, 1]));
        assert_eq!(result["local_price"], d);
        assert_eq!(result["visit_price"], d - 2);
    }
}
#[test]
fn cubic_proper_plane_required_by_r5() {
    let r = check(json!({"mode":"cubic","separator":4,"private":2,"rows":[[7,17,56]]}));
    assert_eq!(r["transfer"], false);
    assert_eq!(r["full_space_passes"], true);
    assert!(r["failure"]["plane"].as_array().unwrap().len() < 16);
}
#[test]
fn compare_independent_cubic_and_block_on_all_total_nonlinear_rows() {
    let mut counts = [0usize; 2];
    for code in 1..256 {
        let row: Vec<usize> = (0..8).filter(|m| code & (1 << m) != 0).collect();
        if !row.iter().any(|m| m.count_ones() >= 2) {
            continue;
        }
        let zero = |x: usize| row.iter().filter(|&&m| x & m == m).count() % 2 == 0;
        if !(0..4).all(|s| zero(s) || zero(s + 4)) {
            continue;
        }
        let c = check(json!({"mode":"cubic","separator":2,"private":1,"rows":[row]}));
        let b = check(
            json!({"mode":"block","leaf":{"separator":2,"weights":[[1],[1],[1]],"rows":[row],"loss":[0]},"budget":[3],"nonempty":true,"free_h":false,"palette":[[1]]}),
        );
        assert_eq!(c["transfer"], b["transfer"], "{row:?}");
        counts[usize::from(c["transfer"] == true)] += 1;
    }
    assert!(counts.iter().all(|&n| n > 0));
}
#[test]
fn invalid_models_fail_closed() {
    for r in [
        json!({"mode":"cost","variables":7,"d":7,"limit":0,"unused":1}),
        json!({"mode":"visits","variables":2,"d":6,"budget":3,"core":[]}),
        json!({"mode":"visits","variables":2,"d":3,"budget":3,"core":[[3,3]]}),
        json!({"mode":"cubic","separator":2,"private":1,"rows":[[3]]}),
        json!({"mode":"block","leaf":{"separator":1,"weights":[[1],[1]],"rows":[],"loss":[0]},"budget":[3],"nonempty":true,"free_h":true,"palette":[]}),
        json!({"mode":"moments","leaf":{"separator":1,"weights":[[0],[1]],"rows":[],"loss":[0]},"nonempty":true,"palette":[]}),
        json!({"mode":"projection","variables":7,"d":7,"budget":9,"core":[[128]],"target":[]}),
    ] {
        assert!(evaluate(&serde_json::to_vec(&r).unwrap()).is_err(), "{r}");
    }
}
