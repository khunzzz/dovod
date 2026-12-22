//! Uniqueness propagation: proving that a witness is uniquely determined by the
//! fixed inputs, without calling a solver.
//!
//! This is the cheap half of the analysis, and on real Noir output it is the
//! half that does the work. A well-compiled circuit determines almost every
//! witness, and an SMT query is only worth building for the few that
//! propagation cannot settle.
//!
//! The lemmas are chosen for the idioms Noir's ACIR generator actually emits.
//! Every unconstrained hint the compiler inserts on its own — division,
//! modulo, truncation, inverse, comparison — lands in one of them:
//!
//! ```text
//! BRILLIG CALL inputs: [w0, 128], outputs: [w6, w7]   // quotient, remainder
//! RANGE w6 bits 1
//! RANGE w7 bits 7
//! ASSERT w7 = w0 - 128*w6                             // Euclidean split
//!
//! BRILLIG CALL inputs: [w9], outputs: [w10]           // inverse hint
//! ASSERT w11 = -w9*w10 + 1                            // IsZero gadget
//! ASSERT 0 = w9*w11
//! ```
//!
//! The second shape is worth spelling out, because every `==`, `!=` and
//! comparison in Noir goes through it and it is *not* solvable one constraint
//! at a time. With `A = w9`, the pair reads
//!
//! ```text
//! A * w11 = 0            // w11 is zero unless A is
//! A * w10 + w11 = 1      // and if A is zero, this pins w11 to 1
//! ```
//!
//! so `w11` is determined by a case split on `A`, while the inverse hint `w10`
//! stays genuinely free when `A = 0`. That free hint is correct behaviour, not
//! a bug — unless it reaches an output, which is precisely what the scan
//! checks.
//!
//! Handing either shape to a finite-field solver means expanding every `RANGE`
//! into one boolean unknown per bit, in both self-composition copies. A single
//! generated program can carry ninety-odd `RANGE(32)` opcodes, i.e. thousands
//! of boolean unknowns in one Groebner basis computation, which exhausts memory
//! long before it exhausts the timeout. The lemmas below settle both shapes in
//! linear time.
//!
//! Everything here is one-directional: a wire is only ever *added* to the
//! determined set, and only when it provably takes a single value. Marking a
//! genuinely free wire as determined would hide a real bug, so each lemma has
//! to carry its own uniqueness argument — recorded in the comment above it.

mod linear;
pub(crate) use linear::{RankBudget, rank_by_last_use};

use std::collections::{BTreeMap, BTreeSet};

use acir::{
    AcirField, FieldElement,
    circuit::{Circuit, Opcode, opcodes::BlackBoxFuncCall, opcodes::FunctionInput},
    native_types::Expression,
};
use num_bigint::BigUint;
use num_traits::{One, Zero};

use super::determinism::is_functional_black_box;
use super::guarded::{Facts, pair};
use super::ir::{field_modulus, signal_for, to_biguint};
use super::wires::{OpcodeIndex, Worklist};
use acir::native_types::Witness;

/// What propagation learned about the circuit.
pub(super) struct Uniqueness {
    /// Wires that take a single value once the fixed inputs are fixed.
    pub(super) determined: BTreeSet<usize>,
    /// Wires that are provably non-zero in every satisfying assignment.
    /// Needed to divide by a symbolic coefficient.
    nonzero: BTreeSet<usize>,
    /// Tightest `RANGE` width seen for a wire.
    range_bits: BTreeMap<usize, u32>,
    /// Inclusive upper bound on a wire's value, read as an integer in `[0, p)`.
    ///
    /// Bit widths alone are not enough. Noir bounds the quotient of a
    /// `Field as uN` cast not by a width but by an inequality against
    /// `floor(p / 2^N)`, emitted as `slack = floor(p/2^N) - quotient` with a
    /// range check on `slack`. Without turning that into a bound on the
    /// quotient, the Euclidean lemma cannot fire on any `Field`-to-integer
    /// cast — which is one of the most common shapes in compiled Noir.
    bounds: BTreeMap<usize, BigUint>,
    #[cfg(test)]
    visits: usize,
    changed: Vec<usize>,
    products: BTreeSet<(Witness, Witness)>,
}

#[cfg(test)]
fn infer_uniqueness(
    circuit: &Circuit<FieldElement>,
    input_indices: &BTreeSet<usize>,
) -> Uniqueness {
    propagate(circuit, input_indices, &OpcodeIndex::new(circuit))
}

fn propagate(
    circuit: &Circuit<FieldElement>,
    input_indices: &BTreeSet<usize>,
    index: &OpcodeIndex,
) -> Uniqueness {
    let mut state = Uniqueness {
        determined: input_indices.clone(),
        nonzero: BTreeSet::new(),
        range_bits: BTreeMap::new(),
        bounds: BTreeMap::new(),
        #[cfg(test)]
        visits: 0,
        changed: Vec::new(),
        products: BTreeSet::new(),
    };

    // Ranges are structural, not derived, so collect them once up front.
    for opcode in &circuit.opcodes {
        if let Opcode::AssertZero(e) = opcode {
            state.learn_nonzero(e);
        }
        if let Opcode::BlackBoxFuncCall(BlackBoxFuncCall::RANGE {
            input: FunctionInput::Witness(witness),
            num_bits,
        }) = opcode
        {
            let wire = signal_for(*witness);
            state
                .range_bits
                .entry(wire)
                .and_modify(|bits| *bits = (*bits).min(*num_bits))
                .or_insert(*num_bits);
            state.tighten_bound(wire, (BigUint::one() << *num_bits) - BigUint::one());
        }
    }

    // Both integer bounds and nonzero facts are independent of uniqueness.
    state.changed.clear();
    if !state.bounds.is_empty() {
        let mut work = Worklist::new(index, circuit.opcodes.len());
        while let Some(id) = work.pop() {
            if let Opcode::AssertZero(e) = &circuit.opcodes[id] {
                state.propagate_bounds(e);
                for wire in state.changed.drain(..) {
                    work.notify(wire);
                }
            }
        }
    }

    let mut work = Worklist::new(index, circuit.opcodes.len());
    let gated = (LemmaSet::from_env().guarded && !state.range_bits.is_empty()
        && circuit.opcodes.iter().any(|op| {
            matches!(op, Opcode::AssertZero(e) if e.mul_terms.len() == 3 && e.linear_combinations.is_empty())
        })).then(|| Facts::new(circuit, index));
    let mut guards = BTreeMap::new();
    let mut registered = vec![false; circuit.opcodes.len()];
    let mut dirty = BTreeSet::new();
    let mut fuel = 4_000_000usize;
    let mut order_fuel = RankBudget::new(2_000_000);
    let mut partition_fuel = 2_000_000;
    let mut local_fuel = 2_000_000;
    let mut packing_fuel = 2_000_000;
    let mut packing_passes = 4;
    // Bounds can rule out a zero coefficient even after all digits are
    // determined. The remaining target may have no range of its own.
    let bounded_pivots = circuit.opcodes.len() <= crate::certificates::IMAGE_OPS
        && (!state.range_bits.is_empty()
            || circuit.opcodes.iter().any(|op| {
                matches!(
                    op,
                    Opcode::BlackBoxFuncCall(
                        BlackBoxFuncCall::AND { .. } | BlackBoxFuncCall::XOR { .. }
                    )
                )
            }));
    let mut tower_pending = LemmaSet::from_env().tower;
    loop {
        while let Some(id) = work.pop() {
            let opcode = &circuit.opcodes[id];
            if let Some(facts) = &gated
                && let Opcode::AssertZero(e) = opcode
                && let Some((b, q, r)) = facts.gated(e, |w| state.is_determined(signal_for(w)))
            {
                // This is a fact about a product, never about a raw hint.
                for w in [q, r] {
                    if state.products.insert(pair(b, w)) {
                        work.notify(signal_for(w));
                    }
                }
            }
            state.apply(opcode);
            if fuel > 0
                && LemmaSet::from_env().linear
                && let Opcode::AssertZero(e) = opcode
                && state.affine_difference(e)
                && e.linear_combinations
                    .iter()
                    .any(|&(_, w)| !state.is_determined(signal_for(w)))
            {
                dirty.insert(id);
            }
            if LemmaSet::from_env().condzero
                && let Opcode::AssertZero(e) = opcode
            {
                state.conditional_zero(e, &mut guards, &mut registered[id]);
            }
            for wire in state.changed.drain(..) {
                work.notify(wire);
            }
        }
        if !dirty.is_empty() && fuel > 0 {
            linear::solve(
                &mut state,
                circuit,
                index,
                &mut dirty,
                &mut fuel,
                &mut order_fuel,
            );
        }
        // Run only at a fixed point. Each new digit goes through the
        // ordinary queue, including products and downstream definitions.
        if state.changed.is_empty()
            && packing_passes > 0
            && packing_fuel > 0
            && LemmaSet::from_env().packing
            && (bounded_pivots
                || state
                    .range_bits
                    .keys()
                    .filter(|w| !state.is_determined(**w))
                    .nth(1)
                    .is_some())
        {
            packing_passes -= 1;
            for w in crate::certificates::packing_consequences(
                circuit,
                index,
                &state.determined,
                &mut packing_fuel,
                LemmaSet::from_env().euclid,
            ) {
                state.determine(signal_for(w));
            }
        }
        if state.changed.is_empty()
            && (partition_fuel > 0 || local_fuel > 0)
            && !state.range_bits.is_empty()
            && LemmaSet::from_env().partition
        {
            for w in crate::certificates::partition_consequences(
                circuit,
                index,
                &state.determined,
                &mut partition_fuel,
                &mut local_fuel,
            ) {
                state.determine(signal_for(w));
            }
        }
        if state.changed.is_empty() && tower_pending {
            tower_pending = false;
            for w in crate::certificates::tower_consequences(circuit, index, &state.determined) {
                state.determine(signal_for(w));
            }
        }
        if state.changed.is_empty() {
            break;
        }
        for wire in state.changed.drain(..) {
            work.notify(wire);
        }
    }
    state
}

/// A linear form over wires that are already determined, plus a constant.
/// Used to reason about a coefficient symbolically, without knowing its value.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
struct Form {
    terms: BTreeMap<usize, BigUint>,
    constant: BigUint,
    /// Set when the form absorbed a product of two determined wires. Such a
    /// value is determined but not linear, so it still counts as "some fixed
    /// quantity" while every structural test below has to give up on it.
    opaque: bool,
}

impl Form {
    fn add_term(&mut self, wire: usize, coefficient: BigUint, modulus: &BigUint) {
        let entry = self.terms.entry(wire).or_insert_with(BigUint::zero);
        *entry = (&*entry + coefficient) % modulus;
        if entry.is_zero() {
            self.terms.remove(&wire);
        }
    }

    fn add_constant(&mut self, value: BigUint, modulus: &BigUint) {
        self.constant = (&self.constant + value) % modulus;
    }

    fn is_zero(&self) -> bool {
        !self.opaque && self.terms.is_empty() && self.constant.is_zero()
    }

    /// The form as a plain non-zero constant, if that is what it is.
    fn as_nonzero_constant(&self) -> Option<&BigUint> {
        (!self.opaque && self.terms.is_empty() && !self.constant.is_zero())
            .then_some(&self.constant)
    }

    /// Whether `self == lambda * other` for some non-zero `lambda`, i.e.
    /// whether `other` vanishing forces `self` to vanish too.
    fn is_multiple_of(&self, other: &Form, modulus: &BigUint) -> bool {
        if self.opaque || other.opaque || other.is_zero() {
            return false;
        }
        if self.is_zero() {
            return true;
        }
        if self.terms.len() != other.terms.len() {
            return false;
        }
        // Fix lambda from any coordinate the two share, then check the rest.
        let (lambda_num, lambda_den) = match (self.terms.iter().next(), other.terms.iter().next()) {
            (Some((self_wire, self_coeff)), Some((other_wire, other_coeff)))
                if self_wire == other_wire =>
            {
                (self_coeff.clone(), other_coeff.clone())
            }
            (None, None) => (self.constant.clone(), other.constant.clone()),
            _ => return false,
        };
        if lambda_den.is_zero() {
            return false;
        }
        let scaled = |value: &BigUint| (value * &lambda_den) % modulus;
        let target = |value: &BigUint| (value * &lambda_num) % modulus;
        if scaled(&self.constant) != target(&other.constant) {
            return false;
        }
        for (wire, coefficient) in &self.terms {
            match other.terms.get(wire) {
                Some(other_coefficient) => {
                    if scaled(coefficient) != target(other_coefficient) {
                        return false;
                    }
                }
                None => return false,
            }
        }
        true
    }
}

/// Which lemmas propagation may use, for ablation studies.
///
/// `DOVOD_LEMMAS` takes a comma-separated subset of `single` (one unknown
/// with an invertible coefficient, including symbolic non-zero ones),
/// `euclid` (division with remainder), `condzero` (the `IsZero` case split)
/// `guarded` (gated products, consumed by `single`),
/// `partition` (shared Boolean cases and variable quotients), `packing` (digits),
/// `tower` (independence of direct quadratic and implicit monic roots),
/// `linear` (joint affine systems), and `blackbox` (a black box with determined inputs), or `all` / `none`.
/// Unset means `all`. Turning a lemma off can only shrink the determined set,
/// so every setting is as sound as the default; it exists to measure what each
/// lemma contributes.
#[derive(Clone, Copy)]
struct LemmaSet {
    tower: bool,
    partition: bool,
    packing: bool,
    guarded: bool,
    linear: bool,
    single: bool,
    euclid: bool,
    condzero: bool,
    blackbox: bool,
}

impl LemmaSet {
    fn from_env() -> Self {
        static CACHE: std::sync::OnceLock<LemmaSet> = std::sync::OnceLock::new();
        *CACHE.get_or_init(|| {
            let Ok(spec) = std::env::var("DOVOD_LEMMAS") else {
                return Self::ALL;
            };
            let spec = spec.trim().to_ascii_lowercase();
            if spec == "all" || spec.is_empty() {
                return Self::ALL;
            }
            let has = |name: &str| spec.split(',').any(|part| part.trim() == name);
            Self {
                tower: has("tower"),
                partition: has("partition"),
                packing: has("packing"),
                guarded: has("guarded"),
                linear: has("linear"),
                single: has("single"),
                euclid: has("euclid"),
                condzero: has("condzero"),
                blackbox: has("blackbox"),
            }
        })
    }

    const ALL: Self = Self {
        tower: true,
        partition: true,
        packing: true,
        guarded: true,
        linear: true,
        single: true,
        euclid: true,
        condzero: true,
        blackbox: true,
    };
}

impl Uniqueness {
    // A nonlinear ACIR row can have an affine difference. Its products
    // disappear only if both factors already agree in the two solutions.
    fn affine_difference(&self, e: &Expression<FieldElement>) -> bool {
        e.mul_terms.len() + e.linear_combinations.len() <= 512
            && e.mul_terms.iter().all(|&(k, x, y)| {
                k.is_zero()
                    || (self.is_determined(signal_for(x)) && self.is_determined(signal_for(y)))
            })
    }

    fn apply(&mut self, opcode: &Opcode<FieldElement>) -> bool {
        #[cfg(test)]
        {
            self.visits += 1;
        }
        let lemmas = LemmaSet::from_env();
        match opcode {
            Opcode::AssertZero(expression) => {
                let mut changed = false;
                if lemmas.single {
                    changed |= self.solve_single_unknown(expression);
                }
                if lemmas.euclid {
                    changed |= self.solve_euclidean(expression);
                }
                changed
            }
            Opcode::BlackBoxFuncCall(black_box) if lemmas.blackbox => {
                self.apply_black_box(black_box)
            }
            _ => false,
        }
    }

    /// Record `bound` as an upper bound for `wire`, keeping the tighter of the
    /// two. Returns whether anything got tighter.
    fn tighten_bound(&mut self, wire: usize, bound: BigUint) -> bool {
        match self.bounds.get_mut(&wire) {
            Some(existing) if *existing <= bound => false,
            Some(existing) => {
                self.changed.push(wire);
                *existing = bound;
                true
            }
            None => {
                self.changed.push(wire);
                self.bounds.insert(wire, bound);
                true
            }
        }
    }

    fn bound(&self, wire: usize) -> Option<&BigUint> {
        self.bounds.get(&wire)
    }

    /// Turn a linear `AssertZero` into upper bounds on the wires it mentions.
    ///
    /// Split the relation by the sign of each coefficient, reading field
    /// elements as integers in `[0, p)` and coefficients as signed values:
    ///
    /// ```text
    ///   sum_{i in P} |c_i| * w_i  +  q_P  =  sum_{j in N} |c_j| * w_j  +  q_N
    /// ```
    ///
    /// Both sides are non-negative. If each side's maximum is below `p`, the
    /// congruence is an equation over the integers, and every term on one side
    /// is bounded by the other side's maximum. When a side's maximum cannot be
    /// computed — some wire has no bound yet — nothing is claimed.
    fn propagate_bounds(&mut self, expression: &Expression<FieldElement>) -> bool {
        if !expression.mul_terms.is_empty() {
            return false;
        }

        let modulus = field_modulus();
        let half = &modulus / BigUint::from(2u32);
        let mut positive: Vec<(usize, BigUint)> = Vec::new();
        let mut negative: Vec<(usize, BigUint)> = Vec::new();

        for (coefficient, witness) in &expression.linear_combinations {
            let coeff = to_biguint(*coefficient);
            if coeff.is_zero() {
                continue;
            }
            let wire = signal_for(*witness);
            if coeff > half {
                negative.push((wire, &modulus - coeff));
            } else {
                positive.push((wire, coeff));
            }
        }

        let constant = to_biguint(expression.q_c);
        let (positive_constant, negative_constant) = if constant > half {
            (BigUint::zero(), &modulus - constant)
        } else {
            (constant, BigUint::zero())
        };

        let side_maximum = |side: &[(usize, BigUint)], constant: &BigUint| -> Option<BigUint> {
            let mut total = constant.clone();
            for (wire, coefficient) in side {
                total += coefficient * self.bound(*wire)?;
            }
            Some(total)
        };

        let (Some(positive_max), Some(negative_max)) = (
            side_maximum(&positive, &positive_constant),
            side_maximum(&negative, &negative_constant),
        ) else {
            return false;
        };
        // Both sides must stay inside the field for the congruence to be an
        // integer equation.
        if positive_max >= modulus || negative_max >= modulus {
            return false;
        }

        let mut changed = false;
        for (side, side_constant, opposite_max) in [
            (&positive, &positive_constant, &negative_max),
            (&negative, &negative_constant, &positive_max),
        ] {
            if opposite_max < side_constant {
                continue;
            }
            for (wire, coefficient) in side {
                // Both sides are below `p`, so the equation holds over the
                // integers, and every other term on this side is non-negative:
                // `|c| * w + K <= opposite side's maximum`, so
                // `w <= (max - K) / |c|`. Dropping `K` here used to lose the
                // bound `R < 86400` that Noir encodes as `R + 44672 < 2^17`.
                changed |= self.tighten_bound(*wire, (opposite_max - side_constant) / coefficient);
            }
        }
        changed
    }

    fn is_determined(&self, wire: usize) -> bool {
        self.determined.contains(&wire)
    }

    fn determine(&mut self, wire: usize) -> bool {
        if !self.determined.insert(wire) {
            return false;
        }
        self.changed.push(wire);
        true
    }

    /// A black box on the functional allow-list is a pure function of its
    /// inputs, so determined inputs give determined outputs. Opcodes that ACIR
    /// does not constrain to be functional (the curve operations) are excluded
    /// by `is_functional_black_box`.
    fn apply_black_box(&mut self, black_box: &BlackBoxFuncCall<FieldElement>) -> bool {
        if !is_functional_black_box(black_box) {
            return false;
        }
        let inputs_determined = black_box
            .get_input_witnesses()
            .into_iter()
            .all(|witness| self.is_determined(signal_for(witness)))
            && black_box
                .get_predicate()
                .is_none_or(|witness| self.is_determined(signal_for(witness)));
        if !inputs_determined {
            return false;
        }
        let mut changed = false;
        for witness in black_box.get_outputs_vec() {
            changed |= self.determine(signal_for(witness));
        }
        changed
    }

    /// From `c * a * b + q = 0` with `c != 0` and `q != 0`: neither `a` nor `b`
    /// can be zero, since a zero factor would force `q = 0`. This is how the
    /// inverse hint proves its divisor non-zero, and knowing it is what lets
    /// `solve_single_unknown` divide by a symbolic coefficient later.
    fn learn_nonzero(&mut self, expression: &Expression<FieldElement>) -> bool {
        if expression.mul_terms.len() != 1
            || !expression.linear_combinations.is_empty()
            || expression.q_c.is_zero()
        {
            return false;
        }
        let (coefficient, lhs, rhs) = &expression.mul_terms[0];
        if to_biguint(*coefficient).is_zero() {
            return false;
        }
        let mut changed = self.nonzero.insert(signal_for(*lhs));
        changed |= self.nonzero.insert(signal_for(*rhs));
        changed
    }

    /// Solve `expression = 0` for a single unknown wire.
    ///
    /// Collect the equation as `A * u + B = 0`, where `u` is the only wire not
    /// yet determined. `u` is then determined provided `A != 0`, because over a
    /// prime field a non-zero coefficient is invertible. A nonzero constant
    /// residual B excludes A = 0 on every solution, even for an affine A.
    /// Otherwise we need an independent nonzero fact about A.
    fn solve_single_unknown(&mut self, expression: &Expression<FieldElement>) -> bool {
        let mut unknown: Option<usize> = None;
        // Coefficient of the unknown, as a list of (constant, optional wire)
        // products. Empty means the unknown does not occur.
        let mut coefficient_terms: Vec<(BigUint, Option<usize>)> = Vec::new();

        let note_unknown = |wire: usize, unknown: &mut Option<usize>| -> bool {
            match unknown {
                Some(existing) if *existing == wire => true,
                Some(_) => false,
                None => {
                    *unknown = Some(wire);
                    true
                }
            }
        };

        for (coefficient, lhs, rhs) in &expression.mul_terms {
            let coeff = to_biguint(*coefficient);
            if coeff.is_zero() {
                continue;
            }
            if self.products.contains(&pair(*lhs, *rhs)) {
                continue;
            }
            let (lhs_wire, rhs_wire) = (signal_for(*lhs), signal_for(*rhs));
            match (self.is_determined(lhs_wire), self.is_determined(rhs_wire)) {
                (true, true) => {}
                (false, true) => {
                    if !note_unknown(lhs_wire, &mut unknown) {
                        return false;
                    }
                    coefficient_terms.push((coeff, Some(rhs_wire)));
                }
                (true, false) => {
                    if !note_unknown(rhs_wire, &mut unknown) {
                        return false;
                    }
                    coefficient_terms.push((coeff, Some(lhs_wire)));
                }
                // `u * u` or `u * v` with both unknown: quadratic in the
                // unknown, which can have two roots. Never claimed.
                (false, false) => return false,
            }
        }

        for (coefficient, witness) in &expression.linear_combinations {
            let coeff = to_biguint(*coefficient);
            if coeff.is_zero() {
                continue;
            }
            let wire = signal_for(*witness);
            if self.is_determined(wire) {
                continue;
            }
            if !note_unknown(wire, &mut unknown) {
                return false;
            }
            coefficient_terms.push((coeff, None));
        }

        let Some(unknown) = unknown else {
            return false;
        };
        // Exactly one coefficient entry per nonconstant term is required:
        // a skipped shared term (even a known product) could cancel q_c.
        // Skipping a zero coefficient only makes this test conservative.
        let constant_residual = !expression.q_c.is_zero()
            && coefficient_terms.len()
                == expression.mul_terms.len() + expression.linear_combinations.len();
        if !constant_residual && !self.coefficient_is_nonzero(&coefficient_terms) {
            return false;
        }
        self.determine(unknown)
    }

    /// Whether the collected coefficient of the unknown is provably non-zero.
    fn coefficient_is_nonzero(&self, terms: &[(BigUint, Option<usize>)]) -> bool {
        match terms {
            // A single constant coefficient: non-zero by construction, zero
            // coefficients were skipped when collecting.
            [(coefficient, None)] => !coefficient.is_zero(),
            // A single `constant * wire` coefficient: non-zero exactly when the
            // wire is known non-zero.
            [(coefficient, Some(wire))] => !coefficient.is_zero() && self.nonzero.contains(wire),
            // A sum could cancel to zero; nothing is claimed.
            _ => false,
        }
    }

    /// Euclidean split: `E = c*Q + R` with `E` determined, `0 <= R < c` and `Q`
    /// bounded is the definition of division with remainder, so `Q` and `R` are
    /// unique.
    ///
    /// This is the shape every Noir integer division, modulo, truncation and
    /// bit-shift compiles to, with `Q` and `R` produced by an unconstrained
    /// hint and pinned only by their `RANGE` opcodes. Uniqueness needs the
    /// range bounds — without them the equation has one degree of freedom — and
    /// it needs the arithmetic not to wrap, which is why the widths are
    /// required to fit strictly inside the field.
    fn solve_euclidean(&mut self, expression: &Expression<FieldElement>) -> bool {
        // Products of two determined wires are fine — they are just part of the
        // dividend. Anything involving an unknown is not.
        for (coefficient, lhs, rhs) in &expression.mul_terms {
            if to_biguint(*coefficient).is_zero() {
                continue;
            }
            if !self.is_determined(signal_for(*lhs)) || !self.is_determined(signal_for(*rhs)) {
                return false;
            }
        }

        let modulus = field_modulus();
        let mut unknowns: Vec<(usize, BigUint)> = Vec::new();
        for (coefficient, witness) in &expression.linear_combinations {
            let coeff = to_biguint(*coefficient);
            if coeff.is_zero() {
                continue;
            }
            let wire = signal_for(*witness);
            if self.is_determined(wire) {
                // Determined wires contribute a fixed amount; their value is
                // irrelevant to the uniqueness argument, only their presence.
                continue;
            }
            match unknowns.iter_mut().find(|(existing, _)| *existing == wire) {
                Some((_, accumulated)) => *accumulated = (&*accumulated + coeff) % &modulus,
                None => unknowns.push((wire, coeff)),
            }
        }
        if unknowns.len() != 2 {
            return false;
        }
        let (first, second) = (unknowns[0].clone(), unknowns[1].clone());

        // One unknown must carry coefficient +/-1 (the remainder), the other
        // +/-2^k (the quotient scaled by the divisor).
        for (remainder, quotient) in [(&first, &second), (&second, &first)] {
            let (remainder_wire, remainder_coeff) = remainder;
            let (quotient_wire, quotient_coeff) = quotient;
            if !is_unit(remainder_coeff, &modulus) {
                continue;
            }
            // Any divisor, not only a power of two. Noir's `x / c` and
            // `x % c` for a constant `c` compile to this split whatever `c`
            // is (dates divide by 86400 and 365), and the argument below never
            // used the shape of `c`: if `R - R' = c(Q' - Q) (mod p)`, both
            // sides are smaller than `c + c*Qmax <= p` in absolute value, so
            // the equation holds over the integers, and `|R - R'| < c` forces
            // `Q = Q'`. The relative sign of the two coefficients does not
            // matter either, for the same reason.
            let Some(divisor) = signed_magnitude(quotient_coeff, &modulus) else {
                continue;
            };
            let (Some(remainder_bound), Some(quotient_bound)) =
                (self.bound(*remainder_wire), self.bound(*quotient_wire))
            else {
                continue;
            };
            // `R < c` puts the remainder below the divisor, and
            // `c * Qmax + Rmax < p` rules out wrap-around, so the split is the
            // integer one and therefore unique.
            if *remainder_bound < divisor && &divisor * quotient_bound + remainder_bound < modulus {
                let mut changed = self.determine(*remainder_wire);
                changed |= self.determine(*quotient_wire);
                return changed;
            }
        }

        false
    }
}

impl Uniqueness {
    /// Decompose `expression` into `sum_u Form_u * u + Form_0 = 0`, where every
    /// `Form` is linear over already-determined wires. Returns `None` when the
    /// expression does not have that shape (a product of two unknowns, or of
    /// two determined wires, neither of which is linear).
    fn decompose(
        &self,
        expression: &Expression<FieldElement>,
    ) -> Option<(Vec<(usize, Form)>, Form)> {
        let modulus = field_modulus();
        let mut unknown_forms: Vec<(usize, Form)> = Vec::new();
        let mut constant_form = Form::default();

        let form_for = |unknown_forms: &mut Vec<(usize, Form)>, wire: usize| -> usize {
            match unknown_forms.iter().position(|(known, _)| *known == wire) {
                Some(index) => index,
                None => {
                    unknown_forms.push((wire, Form::default()));
                    unknown_forms.len() - 1
                }
            }
        };

        for (coefficient, lhs, rhs) in &expression.mul_terms {
            let coeff = to_biguint(*coefficient);
            if coeff.is_zero() {
                continue;
            }
            let (lhs_wire, rhs_wire) = (signal_for(*lhs), signal_for(*rhs));
            match (self.is_determined(lhs_wire), self.is_determined(rhs_wire)) {
                (false, true) => {
                    let index = form_for(&mut unknown_forms, lhs_wire);
                    unknown_forms[index].1.add_term(rhs_wire, coeff, &modulus);
                }
                (true, false) => {
                    let index = form_for(&mut unknown_forms, rhs_wire);
                    unknown_forms[index].1.add_term(lhs_wire, coeff, &modulus);
                }
                // A product of two determined wires is a fixed quantity, but
                // not a linear one; keep it as an opaque part of the constant.
                (true, true) => constant_form.opaque = true,
                // A product of two unknowns is quadratic; no lemma here applies.
                (false, false) => return None,
            }
        }

        for (coefficient, witness) in &expression.linear_combinations {
            let coeff = to_biguint(*coefficient);
            if coeff.is_zero() {
                continue;
            }
            let wire = signal_for(*witness);
            if self.is_determined(wire) {
                constant_form.add_term(wire, coeff, &modulus);
            } else {
                let index = form_for(&mut unknown_forms, wire);
                unknown_forms[index].1.add_constant(coeff, &modulus);
            }
        }
        constant_form.add_constant(to_biguint(expression.q_c), &modulus);

        unknown_forms.retain(|(_, form)| !form.is_zero());
        Some((unknown_forms, constant_form))
    }

    /// The IsZero gadget: `A * u = 0` together with a second constraint that
    /// pins `u` whenever `A` vanishes.
    ///
    /// From `A * u = 0` alone, `u = 0` in every solution with `A != 0`. If some
    /// other constraint reads `e * u + (multiples of A) + rest = 0` with `e` a
    /// non-zero constant, then in the remaining case `A = 0` it collapses to
    /// `e * u + rest = 0`, which pins `u` because `rest` is linear over
    /// determined wires. Both branches give a single value, so `u` is
    /// determined — with no assumption about which branch is taken, and no
    /// claim about the inverse hint `v`, which really is free when `A = 0`.
    fn conditional_zero(
        &mut self,
        e: &Expression<FieldElement>,
        guards: &mut BTreeMap<usize, Vec<Form>>,
        registered: &mut bool,
    ) {
        let Some((unknowns, constant)) = self.decompose(e) else {
            return;
        };
        // A guard remains valid: its coefficients depend only on determined
        // wires. Wake earlier partners even if no wire became determined yet.
        if !*registered
            && let [(wire, form)] = unknowns.as_slice()
            && constant.is_zero()
        {
            guards.entry(*wire).or_default().push(form.clone());
            *registered = true;
            self.changed.push(*wire);
        }
        for (wire, coeff) in &unknowns {
            if coeff.as_nonzero_constant().is_none() {
                continue;
            }
            let Some(forms) = guards.get(wire) else {
                continue;
            };
            let modulus = field_modulus();
            if forms.iter().any(|guard| {
                unknowns
                    .iter()
                    .all(|(other, form)| other == wire || form.is_multiple_of(guard, &modulus))
            }) {
                self.determine(*wire);
            }
        }
    }
}

/// Whether `value` is `1` or `-1` in the field.
fn is_unit(value: &BigUint, modulus: &BigUint) -> bool {
    value == &BigUint::from(1u32) || value == &(modulus - BigUint::from(1u32))
}

/// The exponent `k` when `value` is `+/-2^k`, for `k` below the field width.
/// `|value|` for a field element read as a signed integer in `(-p/2, p/2]`,
/// when that is at least 2 (a divisor of 1 or 0 splits nothing).
fn signed_magnitude(value: &BigUint, modulus: &BigUint) -> Option<BigUint> {
    let magnitude = std::cmp::min(value.clone(), modulus - value);
    (magnitude >= BigUint::from(2u32)).then_some(magnitude)
}

/// Convenience for callers that only need the determined set.
pub(super) fn infer_fixed_known_signals(
    circuit: &Circuit<FieldElement>,
    input_indices: &BTreeSet<usize>,
    index: &OpcodeIndex,
) -> BTreeSet<usize> {
    propagate(circuit, input_indices, index).determined
}

#[cfg(test)]
mod tests;
