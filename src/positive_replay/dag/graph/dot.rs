//! Solid links are local wires. Dashed links refer to a child proof, not data.
use super::{Result, Scene, Step, ensure, wire};
use color_eyre::eyre::WrapErr;
use std::collections::{BTreeMap, BTreeSet};
use std::fmt::Write as _;
use std::io::Write as _;
use std::process::{Command, Stdio};

pub(super) fn source(scene: &Scene<'_>) -> String {
    let mut dot = format!(
        r##"digraph DOVOD {{
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.24, ranksep=0.52,
    fontname="DejaVu Sans", labelloc=t, label="DOVOD · {}  |  → провод   ⇢ правило Call"];
  node [shape=box, style="rounded,filled", fontname="DejaVu Sans", fontsize=11, color="#92a2b5", fontcolor="#13253b"];
  edge [fontname="DejaVu Sans", fontsize=9, arrowsize=0.6, color="#566577"];
"##,
        scene.program.id
    );
    let mut links = String::new();
    for (i, frame) in scene.frames.iter().enumerate() {
        let r = &scene.proof.rules[scene.rule_id(i)];
        let root = format!("f{i}");
        writeln!(dot, "  subgraph cluster_{i} {{\n    graph [label=\"\", color=\"#d4dae2\", style=rounded, margin=12];").unwrap();
        writeln!(
            dot,
            "    {root} [label=\"{}\", fillcolor=\"#e3eaf3\"];",
            scene.title(i)
        )
        .unwrap();
        let mut producers: BTreeMap<_, _> = (0..r.arity).map(|w| (w, root.clone())).collect();
        for (j, step) in r.steps.iter().enumerate() {
            let node = format!("{root}s{j}");
            let (inputs, outputs, color): (BTreeSet<_>, &[u32], _) = match step {
                Step::Row {
                    out,
                    linear,
                    square,
                    ..
                } => (
                    linear
                        .iter()
                        .map(|&(_, w)| w)
                        .chain(square.iter().copied())
                        .collect(),
                    std::slice::from_ref(out),
                    "#daf5eb",
                ),
                Step::Call { args, outs, .. } => {
                    writeln!(
                        links,
                        "  {node} -> f{} [style=dashed, color=\"#307baf\"];",
                        frame.calls[&j]
                    )
                    .unwrap();
                    (args.iter().copied().collect(), outs, "#e2f3ff")
                }
            };
            writeln!(
                dot,
                "    {node} [label=\"{}\", fillcolor=\"{color}\"];",
                scene.step_label(i, j)
            )
            .unwrap();
            for w in inputs {
                writeln!(
                    dot,
                    "    {} -> {node} [label=\"{}\"];",
                    producers[&w],
                    wire(w, r.arity)
                )
                .unwrap();
            }
            for &w in outputs {
                producers.insert(w, node.clone());
            }
        }
        dot.push_str("  }\n");
    }
    dot.push_str(&links);
    dot.push_str("}\n");
    dot
}

pub(super) fn render(scene: &Scene<'_>, format: &'static str) -> Result<Vec<u8>> {
    let mut cmd = Command::new("dot");
    if format == "png" {
        // Bound the raster canvas of fully expanded deep examples.
        cmd.arg("-Gsize=85,85").arg("-Gdpi=96");
    }
    let mut child = cmd
        .arg(format!("-T{format}"))
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .wrap_err("Graphviz: установите dot или выберите --format dot")?;
    let mut stdin = child.stdin.take().unwrap();
    let input = source(scene);
    // Read both output pipes while writing large graphs.
    let writer = std::thread::spawn(move || stdin.write_all(input.as_bytes()));
    let result = child.wait_with_output();
    let written = writer
        .join()
        .map_err(|_| color_eyre::eyre::eyre!("dot input thread failed"))?;
    let output = result?;
    ensure!(
        output.status.success() && !output.stdout.is_empty(),
        "Graphviz {}: {}",
        output.status,
        String::from_utf8_lossy(&output.stderr)
    );
    written?;
    Ok(output.stdout)
}
