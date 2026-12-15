use super::{GraphView, Result, Scene, Step, classes, expression};
use serde_json::json;

pub(super) fn render(scene: &Scene<'_>, packet: &classes::Packet) -> Result<String> {
    let p = scene.proof;
    let expressions: Vec<Vec<_>> = p
        .rules
        .iter()
        .map(|r| {
            r.steps
                .iter()
                .map(|s| match s {
                    Step::Row {
                        add,
                        linear,
                        square,
                        ..
                    } => Some(expression(*add, linear, square, r.arity)),
                    Step::Call { .. } => None,
                })
                .collect()
        })
        .collect();
    // Keep call contexts even in DAG mode: only the projection merges rule cards.
    let frames = p
        .programs
        .iter()
        .map(|b| Ok(Scene::new(p, packet, &b.id, GraphView::Source)?.frames))
        .collect::<Result<Vec<_>>>()?;
    let data = json!({"proof":p,"classes":packet,"frames":frames,"expressions":expressions,
        "initial":scene.program.id,"dag":scene.view==GraphView::Dag});
    Ok(include_str!("view.html")
        .replace("/* STYLE */", include_str!("view.css"))
        .replace("/* SCRIPT */", include_str!("view.js"))
        .replace("/* DATA */", &data.to_string().replace('<', "\\u003c")))
}
