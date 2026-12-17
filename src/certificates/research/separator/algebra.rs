use color_eyre::eyre::{Result, ensure};
pub(super) fn bits(mut p: u128) -> impl Iterator<Item = usize> {
    std::iter::from_fn(move || {
        if p == 0 {
            return None;
        }
        let i = p.trailing_zeros() as usize;
        p &= p - 1;
        Some(i)
    })
}

pub(super) fn polynomial(masks: &[usize], n: usize) -> Result<u128> {
    let mut p = 0;
    for &m in masks {
        ensure!(
            m < 1 << n && p & (1u128 << m) == 0,
            "invalid or duplicate monomial mask"
        );
        p |= 1u128 << m;
    }
    Ok(p)
}

pub(super) fn rows(list: &[Vec<usize>], n: usize) -> Result<Vec<u128>> {
    ensure!(list.len() <= 32, "at most 32 non-field rows");
    list.iter()
        .map(|row| {
            ensure!(!row.is_empty(), "zero row");
            polynomial(row, n)
        })
        .collect()
}

// Product in the function ring, only AFTER charging the original shift.
pub(super) fn shift(p: u128, m: usize) -> u128 {
    bits(p).fold(0, |v, i| v ^ (1u128 << (i | m)))
}

pub(super) fn value(p: u128, x: usize) -> bool {
    bits(p).filter(|m| m & !x == 0).count() % 2 == 1
}

#[derive(Clone)]
pub(super) struct Basis([u128; 128]);
impl Basis {
    pub fn new() -> Self {
        Self([0; 128])
    }
    pub fn vectors(&self) -> impl Iterator<Item = u128> + '_ {
        self.0.iter().copied().filter(|&p| p != 0)
    }
    pub fn rank(&self) -> usize {
        self.vectors().count()
    }
    pub fn contains(&self, p: u128) -> bool {
        self.reduce(p, u128::MAX) == 0
    }
    fn reduce(&self, mut p: u128, mask: u128) -> u128 {
        while p & mask != 0 {
            let pivot = self.0[(p & mask).trailing_zeros() as usize];
            if pivot == 0 {
                break;
            }
            p ^= pivot;
        }
        p
    }
    pub fn insert(&mut self, p: u128) {
        self.split(p, u128::MAX);
    }
    // Pivot on forbidden coordinates first. Dependencies span the intersection.
    fn split(&mut self, p: u128, mask: u128) -> Option<u128> {
        let r = self.reduce(p, mask);
        if r & mask == 0 {
            return Some(r);
        }
        self.0[(r & mask).trailing_zeros() as usize] = r;
        None
    }
    pub fn intersection(&self, allowed: u128) -> impl Iterator<Item = u128> + '_ {
        let mut projected = Self::new();
        self.vectors()
            .filter_map(move |p| projected.split(p, !allowed))
    }
}
