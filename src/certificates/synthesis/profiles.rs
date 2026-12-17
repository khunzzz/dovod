//! Intersect budgets on the *same* multiplier. Only dominated inequalities
//! may be dropped during search; replay always checks the entire original list.
use super::Poly;
use crate::weighted::schema::Profile;

pub(super) struct Filter<'a> {
    profiles: Vec<&'a Profile>,
    remaining: Vec<Option<Vec<u64>>>,
    total: Vec<usize>,
}

fn weight(m: &[u16], p: &Profile) -> u64 {
    m.iter()
        .zip(&p.weights)
        .map(|(&e, &w)| u64::from(e) * u64::from(w))
        .sum()
}

fn dominates(a: &Profile, b: &Profile) -> bool {
    a.budget <= b.budget && a.weights.iter().zip(&b.weights).all(|(x, y)| x >= y)
}

impl<'a> Filter<'a> {
    pub(super) fn new(profiles: &'a [Profile], rows: &[Poly]) -> Self {
        let total = rows
            .iter()
            .map(|g| {
                g.keys()
                    .map(|m| weight(m, &profiles[0]) as usize)
                    .max()
                    .unwrap_or(0)
            })
            .collect();
        // Nonnegative exponents make component-wise domination sufficient.
        // For identical profiles retain the first, never drop both.
        let profiles: Vec<_> = profiles
            .iter()
            .enumerate()
            .filter_map(|(i, p)| {
                let redundant = profiles
                    .iter()
                    .enumerate()
                    .any(|(j, q)| (q != p || j < i) && dominates(q, p));
                (!redundant).then_some(p)
            })
            .collect();
        let remaining = rows
            .iter()
            .map(|g| {
                profiles
                    .iter()
                    .map(|p| {
                        let degree = g.keys().map(|m| weight(m, p)).max().unwrap_or(0);
                        p.budget.checked_sub(degree)
                    })
                    .collect()
            })
            .collect();
        Self {
            profiles,
            remaining,
            total,
        }
    }
    pub(super) fn degree(&self, g: usize) -> usize {
        self.total[g]
    }
    pub(super) fn permits(&self, g: usize, m: &[u16]) -> bool {
        self.remaining[g].as_ref().is_some_and(|limits| {
            self.profiles
                .iter()
                .zip(limits)
                .all(|(p, &d)| weight(m, p) <= d)
        })
    }
}
