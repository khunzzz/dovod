//! Tiny dense column spaces. The prime and width have fixed upper bounds.
#[derive(Clone)]
pub(super) struct Span {
    prime: u16,
    pivots: Vec<Option<Vec<u16>>>,
    rank: usize,
}
impl Span {
    pub fn new(prime: u16, width: usize) -> Self {
        debug_assert!(matches!(prime, 2 | 3 | 5 | 7) && width <= 343);
        Self {
            prime,
            pivots: vec![None; width],
            rank: 0,
        }
    }
    pub fn rank(&self) -> usize {
        self.rank
    }
    /// Returns true exactly when the rank increases. Coordinates are residues.
    pub fn insert(&mut self, mut column: Vec<u16>) -> bool {
        let p = self.prime;
        debug_assert_eq!(column.len(), self.pivots.len());
        for (i, entry) in self.pivots.iter_mut().enumerate() {
            let scale = column[i];
            if scale == 0 {
                continue;
            }
            if let Some(pivot) = entry {
                for (x, &y) in column[i..].iter_mut().zip(&pivot[i..]) {
                    *x = (*x + p * p - scale * y) % p;
                }
            } else {
                let inverse = (1..p)
                    .find(|x| scale * x % p == 1)
                    .expect("nonzero residue of a small prime");
                for x in &mut column[i..] {
                    *x = *x * inverse % p;
                }
                *entry = Some(column);
                self.rank += 1;
                return true;
            }
        }
        false
    }
}
