// A column is packed into N little-endian words. Pivots are highest bits.
pub(super) struct Basis<const N: usize> {
    pivots: Vec<Option<[u32; N]>>,
    rank: usize,
}

pub(super) fn bits(mut x: u32) -> impl Iterator<Item = usize> {
    std::iter::from_fn(move || {
        if x == 0 {
            return None;
        }
        let i = x.trailing_zeros() as usize;
        x &= x - 1;
        Some(i)
    })
}

pub(super) fn dot(x: u32, y: u32) -> u32 {
    (x & y).count_ones() & 1
}

impl<const N: usize> Basis<N> {
    pub(super) fn new() -> Self {
        Self {
            pivots: vec![None; 32 * N],
            rank: 0,
        }
    }
    pub(super) fn rank(&self) -> usize {
        self.rank
    }
    /// All other pivots contain a higher, distinct leading bit. No nonzero
    /// combination involving one of them can lie in the coordinate prefix.
    pub(super) fn intersect_prefix(&self, length: usize) -> Self {
        let mut subspace = Self::new();
        for &column in self.pivots[..length].iter().flatten() {
            subspace.insert(column);
        }
        subspace
    }
    pub(super) fn is_subspace_of(&self, other: &Self) -> bool {
        self.pivots
            .iter()
            .flatten()
            .all(|&column| other.contains(column))
    }
    fn reduce(&self, row: &mut [u32; N]) -> Option<usize> {
        for j in (0..N).rev() {
            while row[j] != 0 {
                let lead = 32 * j + 31 - row[j].leading_zeros() as usize;
                let Some(p) = &self.pivots[lead] else {
                    return Some(lead);
                };
                for (entry, v) in row[..=j].iter_mut().zip(p) {
                    *entry ^= v;
                }
            }
        }
        None
    }
    pub(super) fn insert(&mut self, mut row: [u32; N]) {
        if let Some(i) = self.reduce(&mut row) {
            self.pivots[i] = Some(row);
            self.rank += 1;
        }
    }
    pub(super) fn contains(&self, mut row: [u32; N]) -> bool {
        self.reduce(&mut row).is_none()
    }
}

pub(super) type Layer = Basis<1>;
impl Layer {
    pub(super) fn span(vectors: impl IntoIterator<Item = u32>) -> Self {
        let mut basis = Self::new();
        for x in vectors {
            basis.insert([x]);
        }
        basis
    }
    pub(super) fn rows(&self) -> impl Iterator<Item = u32> + '_ {
        self.pivots.iter().flatten().map(|v| v[0])
    }
    pub(super) fn equal(&self, other: &Self) -> bool {
        self.rank == other.rank && self.rows().all(|x| other.contains([x]))
    }
    pub(super) fn annihilator(&self, dim: usize) -> Result<Vec<u32>, String> {
        let mut out = Vec::new();
        for j in 0..dim {
            if self.pivots[j].is_some() {
                continue;
            }
            let mut u = 1 << j;
            for (k, pivot) in self.pivots.iter().enumerate() {
                if let Some([v]) = pivot {
                    u |= dot(*v, u) << k;
                }
            }
            if self.rows().any(|v| dot(u, v) != 0) {
                return Err("non-orthogonal annihilator".into());
            }
            out.push(u);
        }
        if out.len() + self.rank != dim || Self::span(out.iter().copied()).rank != out.len() {
            return Err("incomplete annihilator".into());
        }
        Ok(out)
    }
}
