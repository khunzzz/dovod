use super::*;
fn run(input: Value) -> Value {
    report(lab(&["portfolio", "-"], &input))
}
#[test]
fn common_optima_can_fail_only_as_a_group() {
    for m in 2..=4 {
        let weights: Vec<Vec<_>> = (0..m)
            .map(|i| (0..=m).map(|j| 1 + u32::from(i == j)).collect())
            .collect();
        let result = run(json!({"kind":"ternary","weights":weights}));
        assert_eq!(result["minima"], json!(vec![5; m]));
        assert_eq!(result["minimum_conflict"].as_array().unwrap().len(), m);
    }
    let copy = run(json!({"kind":"copies","weights":[[1,2,2,1],[2,1,1,2]]}));
    assert_eq!(copy["minima"], json!([3, 3]));
    assert_eq!(copy["cover"], json!([0, 1]));
    let explicit = run(json!({"kind":"output","weights":[[1,10,3,1,10,15],[1,10,3,10,1,15]]}));
    assert_eq!(explicit["minima"], json!([15, 15]));
    assert_eq!(explicit["minimum_conflict"], json!([0, 1]));
    let low = run(json!({"kind":"output","prime":2,"weights":[[1,8,1,8,1]]}));
    assert_eq!(low["minima"], json!([11]));
    assert_eq!(low["joint"], json!([1]));
    let outside = lab(
        &["portfolio", "-"],
        &json!({"kind":"output","prime":3,"weights":[[5,7,2,4,3]]}),
    );
    assert!(!outside.status.success() && outside.stdout.is_empty());
}
#[test]
fn formal_budget_filter_and_free_input_residual() {
    let mut q = json!({"kind":"formal","prime":2,"inputs":2,"rows":[[[1,[1,0,0,0]],[1,[0,0,1,0]]],[[1,[0,1,0,0]],[1,[0,0,0,1]]]],"goal":[[1,[0,0,1,1]]],"field_equations":true,"weights":[[1,2,2,1],[2,1,1,2]],"budgets":[3,3]});
    assert_eq!(run(q.clone())["compatible"], false);
    q["budgets"] = json!([3, 4]);
    let ans = run(q);
    assert_eq!(ans["compatible"], true);
    assert_eq!(ans["h"], json!([[1, [1, 1, 0, 0]]]));
    let mut ternary = json!({"kind":"formal","prime":3,"inputs":1,"rows":[[[1,[0,1]],[1,[2,1]]]],"goal":[[1,[0,1]],[2,[20,0]]],"field_equations":true,"weights":[[1,1]],"budgets":[5]});
    let ok = run(ternary.clone());
    assert_eq!(ok["h"], json!([[2, [20, 0]]]));
    assert_eq!(ok["costs"], json!([5]));
    ternary["budgets"] = json!([4]);
    assert_eq!(run(ternary.clone())["compatible"], false);
    ternary["budgets"] = json!([5]);
    ternary["field_equations"] = json!(false);
    assert_eq!(run(ternary)["compatible"], false);
}
