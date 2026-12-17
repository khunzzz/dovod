use super::*;
#[test]
fn exact_chord_and_single_record_are_different_questions() {
    let run = |paths: Value| {
        report(lab(
            &["paths", "-"],
            &json!({"paths":paths,"scale":2,"queries":[0,2]}),
        ))
    };
    let tent = run(json!([[[1, 5]], [[5, 1]]]));
    assert_eq!(tent["chord"]["at"], json!([1, 2]));
    assert_eq!(tent["minimum_conflict"], json!([0, 1]));
    assert_eq!(tent["cover"], json!([0, 1]));
    assert_eq!(tent["joint"], json!([]));
    let flat = run(json!([[[2, 2]], [[3, 1]], [[1, 3]]]));
    assert!(flat["chord"].is_object());
    let valley = run(json!([[[1, 5], [5, 1]]]));
    assert_eq!(valley["joint"], json!([0]));
    assert!(valley["chord"].is_null());
    assert!(valley["minimum_conflict"].is_null());
    let tie = run(json!([[[2, 2], [1, 3]], [[2, 2], [3, 1]]]));
    assert!(tie["chord"].is_null());
    assert_eq!(tie["minimum_conflict"], json!([0, 1]));
    let bad = lab(
        &["paths", "-"],
        &json!({"paths":[[[1,2]]],"scale":2,"queries":[2,1]}),
    );
    assert!(!bad.status.success() && bad.stdout.is_empty());
}
