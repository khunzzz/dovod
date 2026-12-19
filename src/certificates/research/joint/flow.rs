//! Minimum-cost integral circulation for two chains of subset quotas (P97F §5).
use super::{Chain, bits};

struct Arc {
    from: usize,
    to: usize,
    residual: i32,
    cost: i32,
}
struct Network {
    edges: Vec<Arc>,
    balance: Vec<i32>,
}
impl Network {
    // Edge i and its reverse i^1 retain parallel choices as distinct bits.
    fn edge(&mut self, from: usize, to: usize, lo: i32, hi: i32, cost: i32) -> usize {
        let id = self.edges.len();
        let start = if cost < 0 { hi } else { lo };
        self.balance[from] -= start;
        self.balance[to] += start;
        self.edges.push(Arc {
            from,
            to,
            residual: hi - start,
            cost,
        });
        self.edges.push(Arc {
            from: to,
            to: from,
            residual: start - lo,
            cost: -cost,
        });
        id
    }
    // Saturating negative arcs initially leaves no negative residual cycle.
    // Successive cheapest augmentations preserve optimality at each flow value.
    fn solve(&mut self) -> bool {
        let n = self.balance.len();
        let (s, t) = (n - 2, n - 1);
        let mut need = 0;
        for i in 0..s {
            let b = self.balance[i];
            if b > 0 {
                self.edge(s, i, 0, b, 0);
                need += b;
            } else if b < 0 {
                self.edge(i, t, 0, -b, 0);
            }
        }
        while need > 0 {
            let mut dist = vec![i32::MAX; n];
            dist[s] = 0;
            let mut prev = vec![usize::MAX; n];
            for _ in 1..n {
                let mut changed = false;
                for (id, e) in self.edges.iter().enumerate() {
                    if e.residual > 0
                        && dist[e.from] != i32::MAX
                        && dist[e.to] > dist[e.from] + e.cost
                    {
                        dist[e.to] = dist[e.from] + e.cost;
                        prev[e.to] = id;
                        changed = true;
                    }
                }
                if !changed {
                    break;
                }
            }
            if prev[t] == usize::MAX {
                return false;
            }
            let mut v = t;
            let mut delta = need;
            while v != s {
                let e = &self.edges[prev[v]];
                delta = delta.min(e.residual);
                v = e.from;
            }
            v = t;
            while v != s {
                let i = prev[v];
                self.edges[i].residual -= delta;
                self.edges[i ^ 1].residual += delta;
                v = self.edges[i].from;
            }
            need -= delta;
        }
        true
    }
}

pub(super) fn select(
    universe: u64,
    a: &Chain,
    b: &Chain,
    lo: i32,
    hi: i32,
    prefer: u64,
    maximize: bool,
) -> Option<u64> {
    if lo > hi {
        return None;
    }
    let right = a.len() + 1;
    let mut net = Network {
        edges: vec![],
        balance: vec![0; right + b.len() + 3],
    };
    // Chains are increasing, with an implicit copy of the whole universe at each end.
    for (i, &(mask, min)) in a.iter().enumerate() {
        net.edge(i + 1, i, min, mask.count_ones() as i32, 0);
    }
    for (i, &(mask, min)) in b.iter().enumerate() {
        net.edge(right + i, right + i + 1, min, mask.count_ones() as i32, 0);
    }
    net.edge(right + b.len(), a.len(), lo, hi, 0);
    let mut choices = vec![];
    for bit in bits(universe) {
        let first = |c: &Chain| c.iter().position(|&(m, _)| m & bit != 0).unwrap_or(c.len());
        let cost = i32::from(prefer & bit == 0) - i32::from(maximize);
        choices.push((bit, net.edge(first(a), right + first(b), 0, 1, cost)));
    }
    if !net.solve() {
        return None;
    }
    Some(
        choices
            .into_iter()
            .filter(|&(_, i)| net.edges[i ^ 1].residual == 1)
            .fold(0, |m, (bit, _)| m | bit),
    )
}
