//! P97F applied only to transport. Never infer proof edges from the dictionary:
//! the reconstructed IDs must still pass ordinary, artifact-bound replay.
use super::*;
use crate::certificates::research::dictionary_mask;

pub(super) type Dictionaries = Vec<(usize, Vec<usize>)>;
#[derive(Debug, Serialize, Deserialize)]
#[serde(untagged)]
pub(super) enum Dependencies {
    Plain(Vec<usize>),
    Packed(String, Vec<usize>),
}

fn dictionary(outputs: &[Output], k: u8) -> Result<Vec<usize>> {
    let mut indices = BTreeMap::new();
    let mut demands = BTreeSet::new();
    for output in outputs {
        let Some(r) = &output.local_ref else { continue };
        let Dependencies::Plain(ids) = &r.dependencies else {
            bail!("already packed")
        };
        if ids.len() <= usize::from(k) {
            continue;
        }
        let mut mask = 0u64;
        for id in ids {
            let next = indices.len();
            let pos = *indices.entry(*id).or_insert(next);
            if pos >= 64 {
                return Ok(vec![]);
            }
            mask |= 1u64 << pos;
        }
        demands.insert(mask);
    }
    // Every subset automatically fits whenever its superset fits. A proper
    // superset has a larger unsigned mask, so the descending pass is final.
    let mut maximal: Vec<u64> = vec![];
    for m in demands.into_iter().rev() {
        if !maximal.iter().any(|&other| m & !other == 0) {
            maximal.push(m);
        }
        if maximal.len() > 3 {
            return Ok(vec![]);
        }
    }
    if maximal.is_empty() {
        return Ok(vec![]);
    }
    let mask = dictionary_mask(&maximal, k)?;
    Ok(indices
        .into_iter()
        .filter_map(|(id, pos)| (mask & (1u64 << pos) != 0).then_some(id))
        .collect())
}

pub(super) fn pack(outputs: &mut [Output], k: u8) -> Result<Dictionaries> {
    let mut dicts = vec![];
    for group in outputs.chunk_by_mut(|a, b| a.program == b.program) {
        let dict = dictionary(group, k)?;
        if dict.is_empty() {
            continue;
        }
        for output in group.iter_mut() {
            let Some(r) = &mut output.local_ref else {
                continue;
            };
            let Dependencies::Plain(ids) = &mut r.dependencies else {
                bail!("already packed")
            };
            let mut mask = 0u64;
            ids.retain(|id| match dict.binary_search(id) {
                Ok(pos) => {
                    mask |= 1u64 << pos;
                    false
                }
                Err(_) => true,
            });
            ensure!(ids.len() <= usize::from(k), "spill exceeds budget");
            if mask != 0 {
                r.dependencies = Dependencies::Packed(format!("{mask:x}"), std::mem::take(ids));
            }
        }
        dicts.push((group[0].program, dict));
    }
    Ok(dicts)
}
impl Dependencies {
    pub(super) fn expand(
        self,
        program: usize,
        dicts: &Dictionaries,
        nodes: &[(usize, usize, Steps)],
    ) -> Result<Vec<usize>> {
        let (text, extra) = match self {
            Self::Plain(ids) => return Ok(ids),
            Self::Packed(text, extra) => (text, extra),
        };
        let mut hit = dicts.iter().filter(|(p, _)| *p == program);
        let (_, dict) = hit
            .next()
            .ok_or_else(|| eyre!("missing dependency dictionary"))?;
        ensure!(
            hit.next().is_none()
                && (1..=64).contains(&dict.len())
                && dict.windows(2).all(|w| w[0] < w[1]),
            "invalid dependency dictionary"
        );
        ensure!(
            (1..=16).contains(&text.len()) && extra.len() <= 64,
            "invalid packed reference"
        );
        let mask = u64::from_str_radix(&text, 16)?;
        ensure!(
            mask != 0
                && text == format!("{mask:x}")
                && (dict.len() == 64 || mask >> dict.len() == 0),
            "invalid dependency mask"
        );
        let mut wanted = BTreeSet::new();
        for (i, &id) in dict.iter().enumerate() {
            if mask & (1u64 << i) != 0 {
                wanted.insert(id);
            }
        }
        for id in extra {
            ensure!(
                dict.binary_search(&id).is_err() && wanted.insert(id),
                "duplicate dependency ID"
            );
        }
        // Node order, not numeric ID, is the producer's topological replay order.
        let mut ids = Vec::with_capacity(wanted.len());
        for (p, id, _) in nodes {
            if *p == program && wanted.remove(id) {
                ids.push(*id);
            }
        }
        ensure!(wanted.is_empty(), "missing dependency node");
        Ok(ids)
    }
}
