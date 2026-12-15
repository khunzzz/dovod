use super::*;

#[test]
fn views_share_proofs_but_not_call_bindings() {
    let p = build(1).unwrap();
    let packet = classes::packet(&p, 1).unwrap();
    assert_eq!(packet.totals(), (526, 118));
    assert!(Scene::new(&p, &packet, "missing", GraphView::Dag).is_err());
    let dag = Scene::new(&p, &packet, "HK_3_3", GraphView::Dag).unwrap();
    let tree = Scene::new(&p, &packet, "HK_3_3", GraphView::Source).unwrap();
    assert_eq!(dag.frames.len(), 5);
    assert_eq!(tree.frames.len(), 15);
    assert_eq!(dag.frames[0].calls[&0], dag.frames[0].calls[&1]);
    assert_ne!(tree.frames[0].calls[&0], tree.frames[0].calls[&1]);
    let text = dag.terminal();
    assert!(text.contains("Call f1(w4, w5) → w6, w7 · R97 ↩"));
    assert!(text.contains("y² + 3 − x"));
    assert!(text.contains("[C2.23]"));
    assert!(!tree.terminal().contains('↩'));
    let dot = dot::source(&dag);
    assert!(dot.contains("f0s0 -> f0s1 [label=\"w4\"]"));
    assert!(dot.contains("f0s1 -> f1 [style=dashed"));
    assert_eq!(dot.matches("subgraph cluster_").count(), 5);
}

#[test]
fn portable_html_preserves_evidence_and_call_contexts() {
    let p = build(1).unwrap();
    let packet = classes::packet(&p, 1).unwrap();
    let scene = Scene::new(&p, &packet, "nested_11_fold", GraphView::Source).unwrap();
    let html = html::render(&scene, &packet).unwrap();
    let raw = html
        .split_once("<script id=\"data\" type=\"application/json\">")
        .unwrap()
        .1
        .split_once("</script>")
        .unwrap()
        .0;
    let data: serde_json::Value = serde_json::from_str(raw).unwrap();
    assert_eq!(data["proof"], serde_json::to_value(&p).unwrap());
    assert_eq!(data["classes"], serde_json::to_value(&packet).unwrap());
    assert_eq!(data["initial"], "nested_11_fold");
    assert_eq!(data["dag"], false);
    for (i, b) in p.programs.iter().enumerate() {
        let scene = Scene::new(&p, &packet, &b.id, GraphView::Dag).unwrap();
        assert_eq!(scene.frames.len(), b.refs.len());
        let frames = data["frames"][i].as_array().unwrap();
        let mut children = Vec::new();
        for frame in frames {
            let rule = b.refs[frame["function"].as_u64().unwrap() as usize];
            for (j, step) in p.rules[rule].steps.iter().enumerate() {
                if let Step::Call { rule: child, .. } = step {
                    let target = frame["calls"][j.to_string()].as_u64().unwrap() as usize;
                    assert_eq!(
                        b.refs[frames[target]["function"].as_u64().unwrap() as usize],
                        *child
                    );
                    children.push(target);
                }
            }
        }
        children.sort_unstable();
        assert_eq!(children, (1..frames.len()).collect::<Vec<_>>());
    }
}
