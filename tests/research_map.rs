//! Reference integrity, not a theorem checker. Run the complete test suite separately.
use std::{collections::BTreeSet, fs, path::Path};

#[test]
fn each_result_has_a_scope_and_an_evidence_boundary() {
    let mut roster: BTreeSet<String> = (1..=45).map(|n| format!("RND-{n:03}")).collect();
    roster.extend("T001 T002 T003 T003-family T004-frontier T004-separator T005-budget T005-segment T006-flags T007-affine T008-cubic T008-cuts T009-width T010-grid T010-trace T011-field T012-block T013-essential T014-chord T015-reduced T016-profiles T016-single T017-layer T017-pebble T018-palette T018-trace T019-fibers T019-spine T020-transfer T021-dual T021-shadow T022-relay T022-width T023-repeat T024-blocks T024-gap T025-eleven T026-peak P01 P02 P07 P08 P09 P10 P11 P12R P13 P14 P15 P16 P17 S01 S02R S03 S04 ES03 W+".split_whitespace().map(String::from));
    roster.extend(["PR40A", "P55C", "P97F", "P100Y", "P174G", "P176X", "P178W"].map(String::from));
    let table = fs::read_to_string("docs/research/ports.tsv").expect("missing research register");
    let mut lines = table.lines();
    assert_eq!(
        lines.next(),
        Some("study\tresult\tkind\tstatus\tscope\tsource\ttest\tlimit")
    );
    let mut seen = BTreeSet::new();
    let mut keys = BTreeSet::new();
    for line in lines {
        let fields: Vec<_> = line.split('\t').collect();
        let [study, result, kind, status, scope, source, test, limit] = fields[..] else {
            panic!("bad record: {line}")
        };
        assert!(fields.iter().all(|s| !s.trim().is_empty()), "{line}");
        assert!(keys.insert((study, result)), "duplicate {study}/{result}");
        seen.insert(study.to_owned());
        assert!(
            matches!(
                kind,
                "theorem"
                    | "lemma"
                    | "algorithm"
                    | "construction"
                    | "optimization"
                    | "counterexample"
                    | "experiment"
            ),
            "{kind}"
        );
        assert_ne!(scope, limit);
        if matches!(status, "theory" | "archive" | "open") {
            assert_eq!(test, "-", "{line}");
            if source != "-" {
                assert!(Path::new(source).is_file(), "{source}");
            }
            continue;
        }
        assert!(matches!(status, "lab" | "partial" | "integrated"), "{line}");
        let (path, name) = test.split_once('#').expect("test path#name");
        if status == "partial" && source.starts_with("experiments/independent/") {
            assert!(source.ends_with(".py") && Path::new(source).is_file());
            assert!(path.starts_with("experiments/independent/test_") && path.ends_with(".py"));
            let text = fs::read_to_string(path).unwrap();
            let signature = format!("def {name}(self):");
            assert!(
                name.starts_with("test_") && text.lines().any(|line| line.trim() == signature),
                "missing {test}"
            );
            continue;
        }
        assert!(
            source.starts_with("src/") && Path::new(source).is_file(),
            "{source}"
        );
        assert!(path.starts_with("tests/") || path.starts_with("src/"));
        let text = fs::read_to_string(path).unwrap();
        let signature = format!("fn {name}(");
        let (before, _) = text
            .split_once(&signature)
            .unwrap_or_else(|| panic!("missing {test}"));
        assert!(before.trim_end().ends_with("#[test]"), "not a test: {test}");
    }
    assert_eq!(seen, roster);
}
