//! Bounded F2 models. Bit positions are square-free monomial masks.
mod algebra;
mod block;
mod cost;
mod cubic;
mod leaf;
mod moments;
mod projection;
#[cfg(test)]
mod tests;
mod visits;
use color_eyre::eyre::{Result, ensure};
use serde::Deserialize;
use serde_json::Value;

#[derive(Deserialize)]
#[serde(tag = "mode", rename_all = "snake_case", deny_unknown_fields)]
enum Request {
    Cubic(cubic::Input),
    Visits(visits::Input),
    Cost(cost::Input),
    Block(block::Input),
    Moments(moments::Input),
    Projection(projection::Input),
}

pub(super) fn evaluate(bytes: &[u8]) -> Result<Value> {
    ensure!(bytes.len() <= 65536, "separator: input exceeds 65536 bytes");
    let mut report = match serde_json::from_slice(bytes)? {
        Request::Moments(input) => input.evaluate()?,
        Request::Block(input) => input.evaluate()?,
        Request::Cost(input) => input.evaluate()?,
        Request::Visits(input) => input.evaluate()?,
        Request::Cubic(input) => input.evaluate()?,
        Request::Projection(input) => input.evaluate()?,
    };
    report["schema"] = "dovod-separator-f2-v1".into();
    Ok(report)
}
