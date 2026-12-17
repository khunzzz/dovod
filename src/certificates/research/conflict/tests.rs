use super::*;
fn eval(input: Value) -> Value {
    evaluate(&serde_json::to_vec(&input).unwrap()).unwrap()
}

#[test]
fn product_and_induced_width() {
    let r = eval(
        json!({"kind":"width","sides":[2,3,2],"points":[[0,0,0],[1,0,0],[0,2,0],[0,1,1],[1,2,1]]}),
    );
    assert_eq!(r["rank_sizes"], json!(["1", "3", "4", "3", "1"]));
    assert_eq!(r["width"], "4");
    assert_eq!(r["induced"]["width"], 3);
    assert_eq!(r["induced"]["chains"].as_array().unwrap().len(), 3);
    assert_eq!(r["induced"]["antichain"].as_array().unwrap().len(), 3);
}
#[test]
fn width_strict_and_exact() {
    let r = eval(json!({"kind":"width","sides":vec![2;100]}));
    assert_eq!(r["width"], "100891344545564193334812497256");
    for invalid in [
        r#"{"kind":"width","sides":[2],"extra":true}"#,
        r#"{"kind":"width","sides":[0]}"#,
        r#"{"kind":"width","sides":[2],"points":[[1],[1]]}"#,
        r#"{"kind":"width","sides":[2],"points":[[2]]}"#,
    ] {
        assert!(evaluate(invalid.as_bytes()).is_err());
    }
}
#[test]
fn complex_window_and_private_prices() {
    let r = eval(json!({"kind":"p15","q":10000000,"k":2,"reference":0}));
    assert_eq!(r["n"], 51);
    assert_eq!(r["s_star"], 2);
    assert_eq!(r["s04"]["status"], "symbolic_bound");
    assert_eq!(r["s04"]["levels_lower_bound"], 49);
    assert_eq!(r["profiles"][0]["exponent"], json!([4900, 7599, 37500]));
    assert_eq!(r["profiles"][1]["deficit"], json!([74900, 200000000]));
    assert_eq!(r["min_height_gap"], 101);
    for bad in [
        json!({"kind":"p15","q":9999999,"k":1}),
        json!({"kind":"p15","q":10000000,"k":51}),
        json!({"kind":"p15","q":10000000,"k":1,"reference":51}),
    ] {
        assert!(evaluate(bad.to_string().as_bytes()).is_err());
    }
}
#[test]
fn boolean_families_are_actual_conflicts() {
    for (family, bits, length) in [
        ("layer", 6, 10),
        ("axis", 6, 6),
        ("layer", 5, 6),
        ("axis", 2, 2),
        ("layer", 7, 20),
    ] {
        let r = eval(json!({"kind":"family","family":family,"bits":bits}));
        assert_eq!(r["minimal_conflict"], true);
        assert_eq!(r["deletions"].as_array().unwrap().len(), length);
        assert_eq!(r["slack"], 1);
        assert_eq!(
            r["dual"]["private_antichain"].as_array().unwrap().len(),
            length
        );
        if bits == 6 && family == "layer" {
            assert_eq!(r["pair_regime"], true);
        }
    }
}
#[test]
fn boolean_user_data_change_the_answer() {
    let mut x =
        json!({"kind":"cube","bits":2,"row":[0,1,2],"rhs":[0,1,2,3],"weights":[[2,1],[1,2]]});
    assert_eq!(eval(x.clone())["minimal_conflict"], true);
    x["weights"] = json!([[2, 1], [2, 1]]);
    assert_eq!(eval(x.clone())["compatible"], true);
    x["row"] = json!([1]);
    assert_eq!(eval(x.clone())["unrestricted"], false);
    x["row"] = json!([1, 1]);
    assert!(evaluate(x.to_string().as_bytes()).is_err());
}
#[test]
fn farey_costs_and_field_extrema() {
    let r = eval(json!({"kind":"chain","length":4}));
    assert_eq!(r["c"], 5);
    assert_eq!(r["vertices"], json!([[0, 8], [4, 6], [6, 4], [8, 0]]));
    assert_eq!(r["slack"], 1);
    let p = eval(json!({"kind":"plane","q":5,"rows":3,"solutions":21}));
    assert_eq!(p["h2"], 4);
    assert_eq!(p["field_max"], 12);
    assert_eq!(p["essential_max"], 6);
    let p = eval(json!({"kind":"plane","q":2,"rows":2,"solutions":1}));
    assert_eq!(p["essential_max"], 3);
    assert!(evaluate(br#"{"kind":"plane","q":6,"rows":1}"#).is_err());
}
#[test]
fn transfer_kernel_and_joint_price() {
    let mut x = json!({"kind":"transfer","sides":[1,1,1],"growth":[0,0,1],"profiles":[{"weight":[1,1,1],"budget":2}]});
    let r = eval(x.clone());
    assert_eq!(r["shifted"], json!([3]));
    assert_eq!(r["kernel_dimension"], 3);
    x["profiles"]
        .as_array_mut()
        .unwrap()
        .push(json!({"weight":[2,2,1],"budget":2}));
    assert_eq!(eval(x)["kernel_dimension"], 0);
    assert!(evaluate(br#"{"kind":"transfer","sides":[1],"growth":[1],"profiles":[{"weight":[1],"budget":5,"extra":0}]}"#).is_err());
}
#[test]
fn reflected_graph_has_the_predicted_rank_increments() {
    let mut x =
        json!({"kind":"shadow","bits":6,"points":(0..32).collect::<Vec<_>>(),"reflection":32});
    let r = eval(x.clone());
    assert_eq!(r["increments"], json!([1, 5, 10, 10, 5, 1, 0]));
    assert_eq!(r["covered"], true);
    x["reflection"] = json!(4);
    assert_eq!(eval(x)["covered"], false);
}
#[test]
fn grid_charges_unreduced_rows_and_rhs() {
    let mut x = json!({"kind":"rectangle","prime":3,"axes":[[0,1,2]],"rows":[[[1,[3]]]],"rhs":[[1,[1]]],"profiles":[{"weight":[1]}]});
    let r = eval(x.clone());
    assert_eq!(r["minimal_conflict"], true);
    assert_eq!(r["common_zeros"], 1);
    assert_eq!(r["essential"], true);
    assert_eq!(r["full"]["separator"].as_array().unwrap().len(), 3);
    x["profiles"][0]["budget"] = json!(3);
    assert_eq!(eval(x.clone())["full"]["multipliers"], json!([[[1, [0]]]]));
    x["rhs"] = json!([[1, [3]], [2, [1]]]);
    x["profiles"][0]["budget"] = json!(2);
    assert_eq!(eval(x)["full"]["underpriced"], json!([0]));
}
#[test]
fn rectangle_joint_profiles_and_private_points() {
    let x = json!({"kind":"rectangle","prime":5,"axes":[[0,1],[0,1]],"rows":[[[1,[1,0]]],[[1,[0,1]]]],"rhs":[[2,[1,0]],[4,[0,1]]],"profiles":[{"weight":[0,1]},{"weight":[1,0]}]});
    let r = eval(x);
    assert_eq!(
        r["full"]["multipliers"],
        json!([[[2, [0, 0]]], [[4, [0, 0]]]])
    );
    assert_eq!(r["essential"], true);
    let r = eval(
        json!({"kind":"rectangle","prime":3,"axes":[[0,1],[0,1]],"rows":[[[1,[0,0]],[2,[1,0]],[2,[0,1]]]],"rhs":[[1,[0,0]],[2,[1,0]],[2,[0,1]],[1,[1,1]]],"profiles":[{"weight":[2,1]},{"weight":[1,2]}]}),
    );
    assert_eq!(r["minimal_conflict"], true);
}
#[test]
fn newton_ratios_are_exact_and_multi_window_is_nontrivial() {
    let r = eval(json!({"kind":"p15","q":10000000,"k":2}));
    assert_eq!(r["interpolation"]["start"], 98);
    assert_eq!(r["interpolation"]["binomial_tail"], json!(["1", "-98"]));
    let big = eval(json!({"kind":"p15","q":160000000,"k":1}));
    assert!(big["n"].as_u64().unwrap() > 201);
    assert_eq!(big["interpolation"]["binomial_tail"], json!(["1"]));
}

#[test]
fn two_bits_against_exhaustive_pointwise_multiplication() {
    let terms = |poly: u32| {
        (0..4u32)
            .filter(|i| poly & (1 << i) != 0)
            .collect::<Vec<_>>()
    };
    let table = |poly: u32, x: u32| terms(poly).into_iter().filter(|m| m & x == *m).count() % 2;
    let price = |poly: u32, i: u32| {
        terms(poly)
            .into_iter()
            .map(|m| m.count_ones() + ((m >> i) & 1))
            .max()
            .unwrap_or(0)
    };
    for g in 1..16u32 {
        for f in 0..16u32 {
            let mut best = None;
            for a in 0..16u32 {
                if (0..4).all(|x| table(f, x) == table(a, x) * table(g, x)) {
                    let gap = if a == 0 {
                        0
                    } else {
                        (0..2)
                            .map(|i| (price(a, i) + price(g, i)).saturating_sub(price(f, i)))
                            .max()
                            .unwrap()
                    };
                    best = Some(best.map_or(gap, |v: u32| v.min(gap)));
                }
            }
            let r = eval(
                json!({"kind":"cube","bits":2,"weights":[[2,1],[1,2]],"row":terms(g),"rhs":terms(f)}),
            );
            assert_eq!(r["slack"], json!(best), "row={g}, rhs={f}");
        }
    }
}
