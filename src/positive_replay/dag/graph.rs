//! Presentation only. Never identify actual wire values by a shared rule ID.
use super::{Binding, Proof, Step, build, classes};
use crate::cli::{GraphArgs, GraphFormat, GraphView};
use color_eyre::eyre::{Result, ensure, eyre};
use std::collections::BTreeMap;
use std::fmt::Write as _;
use std::io::Write as _;

mod dot;
mod html;
#[cfg(test)]
mod tests;

pub(crate) fn run(args: GraphArgs) -> Result<()> {
    let proof = build(1)?;
    let bytes = if args.list {
        proof
            .programs
            .iter()
            .map(|b| format!("{}\n", b.id))
            .collect::<String>()
            .into_bytes()
    } else {
        let packet = classes::packet(&proof, 1)?;
        let scene = Scene::new(&proof, &packet, &args.program, args.view)?;
        match args.format {
            GraphFormat::Terminal => scene.terminal().into_bytes(),
            GraphFormat::Html => html::render(&scene, &packet)?.into_bytes(),
            GraphFormat::Dot => dot::source(&scene).into_bytes(),
            GraphFormat::Svg => dot::render(&scene, "svg")?,
            GraphFormat::Png => dot::render(&scene, "png")?,
            GraphFormat::Pdf => dot::render(&scene, "pdf")?,
        }
    };
    if let Some(path) = args.output {
        std::fs::write(path, bytes)?;
    } else {
        std::io::stdout().lock().write_all(&bytes)?;
    }
    Ok(())
}

fn wire(w: u32, n: u32) -> String {
    if w < n {
        ["x", "y"][w as usize].into()
    } else {
        format!("w{w}")
    }
}

fn expression(add: i32, linear: &[(i32, u32)], square: &[u32], n: u32) -> String {
    let mut terms = square
        .iter()
        .map(|&w| format!("{}²", wire(w, n)))
        .collect::<Vec<_>>();
    if add != 0 {
        terms.push(add.to_string());
    }
    for &(a, w) in linear {
        let v = wire(w, n);
        terms.push(match a {
            1 => v,
            -1 => format!("-{v}"),
            _ => format!("{a}·{v}"),
        });
    }
    if terms.is_empty() {
        return "0".into();
    }
    terms.join(" + ").replace(" + -", " − ")
}

#[derive(serde::Serialize)]
struct Frame {
    function: usize,
    // Step index -> frame. Two calls can refer to the same proof, not the same result.
    calls: BTreeMap<usize, usize>,
}

struct Scene<'a> {
    proof: &'a Proof,
    program: &'a Binding,
    view: GraphView,
    labels: BTreeMap<(usize, u32), String>,
    totals: (usize, usize),
    frames: Vec<Frame>,
}

impl<'a> Scene<'a> {
    fn new(proof: &'a Proof, packet: &classes::Packet, id: &str, view: GraphView) -> Result<Self> {
        let program = proof
            .programs
            .iter()
            .find(|b| b.id == id)
            .ok_or_else(|| eyre!("unknown program {id:?}; see dovod graph --list"))?;
        let mut scene = Self {
            proof,
            program,
            view,
            labels: packet.labels(&program.sha),
            totals: packet.totals(),
            frames: vec![],
        };
        // A binding maps each local function to a distinct proof on this corpus.
        let functions: BTreeMap<_, _> = program
            .refs
            .iter()
            .copied()
            .enumerate()
            .map(|(f, r)| (r, f))
            .collect();
        ensure!(
            functions.len() == program.refs.len(),
            "ambiguous local function"
        );
        scene.visit(program.refs[0], &functions, &mut BTreeMap::new())?;
        Ok(scene)
    }

    fn visit(
        &mut self,
        rule: usize,
        functions: &BTreeMap<usize, usize>,
        seen: &mut BTreeMap<usize, usize>,
    ) -> Result<usize> {
        if self.view == GraphView::Dag
            && let Some(&id) = seen.get(&rule)
        {
            return Ok(id);
        }
        let function = *functions
            .get(&rule)
            .ok_or_else(|| eyre!("unbound child rule"))?;
        let id = self.frames.len();
        seen.insert(rule, id);
        self.frames.push(Frame {
            function,
            calls: BTreeMap::new(),
        });
        for (j, step) in self.proof.rules[rule].steps.iter().enumerate() {
            if let Step::Call { rule: child, .. } = step {
                let target = self.visit(*child, functions, seen)?;
                self.frames[id].calls.insert(j, target);
            }
        }
        Ok(id)
    }

    fn rule_id(&self, id: usize) -> usize {
        self.program.refs[self.frames[id].function]
    }

    fn title(&self, id: usize) -> String {
        let k = self.rule_id(id);
        let f = self.frames[id].function;
        let name = if f == 0 {
            "main".into()
        } else {
            format!("f{f}")
        };
        let args = if self.proof.rules[k].arity == 1 {
            "x"
        } else {
            "x, y"
        };
        format!("{name}({args}) · R{k}")
    }

    fn step_label(&self, id: usize, j: usize) -> String {
        let frame = &self.frames[id];
        let r = &self.proof.rules[self.rule_id(id)];
        match &r.steps[j] {
            Step::Row {
                out,
                add,
                linear,
                square,
            } => format!(
                "AssertZero · w{out} = {}",
                expression(*add, linear, square, r.arity)
            ),
            Step::Call { rule, args, outs } => {
                let child = self.frames[frame.calls[&j]].function;
                let inputs = args
                    .iter()
                    .map(|&w| wire(w, r.arity))
                    .collect::<Vec<_>>()
                    .join(", ");
                let outputs = outs
                    .iter()
                    .map(|&w| match self.labels.get(&(frame.function, w)) {
                        Some(c) => format!("w{w} [{c}]"),
                        None => format!("w{w}"),
                    })
                    .collect::<Vec<_>>()
                    .join(", ");
                format!("Call f{child}({inputs}) → {outputs} · R{rule}")
            }
        }
    }

    fn terminal(&self) -> String {
        let mut text = format!(
            "DOVOD · {} · {} · {}\n",
            self.program.id,
            if self.view == GraphView::Dag {
                "DAG"
            } else {
                "Call"
            },
            self.title(0)
        );
        self.tree(0, "", &mut vec![false; self.frames.len()], &mut text);
        let (positions, classes) = self.totals;
        write!(
            text,
            "Корпус: {positions} позиций → {classes} классов · ✓ проверено"
        )
        .unwrap();
        if self.view == GraphView::Dag {
            text.push_str(" · ↩ повтор правила, не значения");
        }
        text.push('\n');
        text
    }

    fn tree(&self, id: usize, prefix: &str, seen: &mut [bool], text: &mut String) {
        seen[id] = true;
        let steps = &self.proof.rules[self.rule_id(id)].steps;
        for j in 0..steps.len() {
            let last = j + 1 == steps.len();
            let branch = if last { "└──" } else { "├──" };
            let child = self.frames[id].calls.get(&j).copied();
            let repeated = child.is_some_and(|k| seen[k]);
            let mark = if repeated { "↩" } else { "✓" };
            writeln!(text, "{prefix}{branch} {} {mark}", self.step_label(id, j)).unwrap();
            if let Some(k) = child
                && !repeated
            {
                let indent = if last { "    " } else { "│   " };
                self.tree(k, &format!("{prefix}{indent}"), seen, text);
            }
        }
    }
}
