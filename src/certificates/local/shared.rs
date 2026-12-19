//! Compact transport only. Reconstruct one ordinary claim, then replay it.
use super::*;
use crate::certificates::auto::Output;
mod pack;
use pack::{Dependencies, Dictionaries};
const PACKED: &str = "dovod-prove-shared-v2";
pub(super) const LIMIT: usize = 16 * MAX_BYTES;
const SCHEMA: &str = "dovod-prove-shared-v1";

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(in crate::certificates) struct LocalRef {
    schema: String,
    end: usize,
    dependencies: Dependencies,
}
impl LocalRef {
    pub(in crate::certificates) fn new(proof: &LocalProof<&[Vec<usize>]>) -> Self {
        Self {
            schema: proof.schema.clone(),
            end: proof.steps.len(),
            dependencies: Dependencies::Plain(proof.dependencies.iter().map(|(i, _)| *i).collect()),
        }
    }
}

#[derive(Serialize)]
pub(in crate::certificates) struct Report {
    pub(in crate::certificates) artifact_sha256: String,
    pub(in crate::certificates) outputs: Vec<Output>,
    pub(in crate::certificates) nodes: Vec<(usize, usize, Steps)>,
    pub(in crate::certificates) status: &'static str,
    pub(in crate::certificates) verified: usize,
    pub(in crate::certificates) total: usize,
}
impl Report {
    fn encode(&self, dictionaries: &Dictionaries) -> Result<String> {
        #[derive(Serialize)]
        struct Envelope<'a> {
            schema: &'static str,
            scope: &'static str,
            fixed: &'static str,
            #[serde(skip_serializing_if = "Vec::is_empty")]
            dictionaries: &'a Dictionaries,
            #[serde(flatten)]
            report: &'a Report,
        }
        Ok(serde_json::to_string(&Envelope {
            schema: if dictionaries.is_empty() {
                SCHEMA
            } else {
                PACKED
            },
            scope: "returns",
            fixed: "all-params",
            dictionaries,
            report: self,
        })?)
    }
    pub(in crate::certificates) fn print(mut self, pack_deps: Option<u8>) -> Result<()> {
        let mut out = self.encode(&vec![])?;
        if let Some(k) = pack_deps {
            let dictionaries = pack::pack(&mut self.outputs, k)?;
            if !dictionaries.is_empty() {
                let candidate = self.encode(&dictionaries)?;
                if candidate.len() < out.len() {
                    out = candidate;
                }
            }
        }
        ensure!(out.len() < LIMIT, "shared report exceeds output limit");
        println!("{out}");
        Ok(())
    }
}

#[derive(Deserialize)]
struct Selection {
    program: usize,
    circuit: usize,
    witness: u32,
    local_ref: Option<LocalRef>,
}
#[derive(Deserialize)]
struct Input {
    schema: String,
    scope: String,
    fixed: String,
    artifact_sha256: String,
    nodes: Vec<(usize, usize, Steps)>,
    outputs: Vec<Selection>,
    #[serde(default)]
    dictionaries: Dictionaries,
}

pub(super) fn extract(raw: &[u8], claim: &Claim) -> Result<LocalProof> {
    let r: Input = serde_json::from_slice(raw)?;
    ensure!(
        ((r.schema == SCHEMA && r.dictionaries.is_empty())
            || (r.schema == PACKED && !r.dictionaries.is_empty()))
            && r.scope == "returns"
            && r.fixed == "all-params",
        "wrong shared envelope"
    );
    let mut hits = r.outputs.into_iter().filter(|o| {
        o.program == claim.program && o.circuit == claim.circuit && o.witness == claim.witness
    });
    let reference = hits
        .next()
        .and_then(|o| o.local_ref)
        .ok_or_else(|| eyre!("missing local reference"))?;
    ensure!(hits.next().is_none(), "ambiguous local reference");
    let ids = reference
        .dependencies
        .expand(claim.program, &r.dictionaries, &r.nodes)?;
    let mut nodes = BTreeMap::new();
    for (program, id, steps) in r.nodes {
        ensure!(
            nodes.insert((program, id), steps).is_none(),
            "duplicate local node"
        );
    }
    let mut take = |id| {
        nodes
            .remove(&(claim.program, id))
            .ok_or_else(|| eyre!("missing local node"))
    };
    let mut steps = take(claim.circuit)?;
    ensure!(reference.end <= steps.len(), "invalid local prefix");
    steps.truncate(reference.end);
    let mut dependencies = vec![];
    for id in ids {
        dependencies.push((id, take(id)?));
    }
    Ok(LocalProof {
        schema: reference.schema,
        artifact_sha256: r.artifact_sha256,
        program: claim.program,
        circuit: claim.circuit,
        witness: claim.witness,
        fixed: r.fixed,
        steps,
        dependencies,
    })
}
