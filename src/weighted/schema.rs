//! Shared wire types. Only the verifier interprets their algebraic meaning.
use serde::{Deserialize, Serialize};

pub(crate) const V1: &str = "dovod-weighted-bn254-v1";
pub(crate) const V2: &str = "dovod-weighted-bn254-v2";
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(untagged)]
pub(crate) enum Coefficient {
    Signed(i64),
    Residue(String),
}

pub(crate) type Terms = Vec<(Coefficient, Vec<u16>)>;

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Bundle {
    pub(crate) schema: String,
    pub(crate) variables: usize,
    pub(crate) inputs: usize,
    pub(crate) observation: Terms,
    pub(crate) generators: Vec<Terms>,
    pub(crate) certificates: Vec<Certificate>,
    pub(crate) profiles: Vec<Profile>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Certificate {
    pub(crate) h: Terms,
    pub(crate) multipliers: Vec<Terms>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Profile {
    pub(crate) weights: Vec<u32>,
    pub(crate) budget: u64,
}
