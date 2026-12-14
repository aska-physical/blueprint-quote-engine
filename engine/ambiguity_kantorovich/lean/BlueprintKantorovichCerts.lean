/-
  BlueprintKantorovichCerts.lean
  Pure-Init Lean 4.36.0 formal soundness certificates for the fail-closed
  blueprint ambiguity detector and exact rational Newton-Kantorovich engine.

  Zero external dependencies (Pure Init only), zero `sorry`, zero `axiom`,
  zero `native_decide`, zero `partial`, zero `unsafe`, zero `omega`, zero
  `Classical.choice`, zero `Quot.sound`.
  EVERY theorem strictly satisfies `axioms ⊆ {propext}`.

  Three certified pillars:
    I.   Exact Rational Newton-Kantorovich Discriminant, Majorant Monotonicity,
         Quadratic Contraction, Inductive n-Step Ball Inclusion & Geometric
         Decay, and Rational Floor-Sqrt Radius Soundness.
    II.  Exact Fail-Closed Quote Interval Soundness (per-line monotonicity,
         arbitrary list-sum enclosure, markup/tax/mobilization monotonicity,
         exact half-up cent rounding monotonicity, executable gate soundness).
    III. Exact Shoelace Signed-Area Geometry (`orient2d` antisymmetry, cyclic
         & translation invariance; closed-walk Shoelace translation invariance,
         orientation reversal negation, shared-wall cancellation, and
         non-overlap partition additivity).
-/

namespace BlueprintKantorovichCerts

/-! ===========================================================================
    Section 0: Constructive Integer Helpers & Exact Rational Arithmetic (`RatQ`)
    =========================================================================== -/

private theorem zero_lt_two : (0 : Int) < 2 :=
  Int.add_pos Int.zero_lt_one Int.zero_lt_one

private theorem zero_le_two : (0 : Int) ≤ 2 :=
  Int.le_of_lt zero_lt_two

private theorem two_mul_two : (2 : Int) * 2 = 4 := rfl

private theorem int_sub_le_iff {a b c : Int} : a - b ≤ c ↔ a ≤ c + b := by
  constructor
  · intro h
    have h1 := Int.add_le_add_right h b
    rwa [Int.sub_add_cancel] at h1
  · intro h
    have h1 := Int.sub_le_sub_right h b
    rwa [Int.add_sub_cancel] at h1

private theorem int_le_sub_iff {a b c : Int} : a ≤ b - c ↔ a + c ≤ b := by
  constructor
  · intro h
    have h1 := Int.add_le_add_right h c
    rwa [Int.sub_add_cancel] at h1
  · intro h
    have h1 := Int.sub_le_sub_right h c
    rwa [Int.add_sub_cancel] at h1

private theorem int_sub_pos_of_lt {a b : Int} (h : a < b) : 0 < b - a :=
  Int.sub_pos.2 h

private theorem int_lt_of_sub_pos {a b : Int} (h : 0 < b - a) : a < b :=
  Int.sub_pos.1 h

private theorem int_sub_nonneg_of_le {a b : Int} (h : a ≤ b) : 0 ≤ b - a :=
  Int.sub_nonneg.2 h

private theorem int_le_of_sub_nonneg {a b : Int} (h : 0 ≤ b - a) : a ≤ b :=
  Int.sub_nonneg.1 h

private theorem int_mul_le_cancel_pos {x y k : Int} (hk : 0 < k) (h : x * k ≤ y * k) : x ≤ y := by
  have h1 : 0 ≤ (y - x) * k := by
    rw [Int.sub_mul]
    exact int_sub_nonneg_of_le h
  cases Int.decLe 0 (y - x) with
  | isTrue hnonneg =>
    exact int_le_of_sub_nonneg hnonneg
  | isFalse hnot =>
    have hneg : y - x < 0 := Int.lt_of_not_ge hnot
    have hprod : (y - x) * k < 0 := Int.mul_neg_of_neg_of_pos hneg hk
    exact absurd (Int.lt_of_le_of_lt h1 hprod) (Int.lt_irrefl 0)

private theorem int_add_sub_cancel_right (a b : Int) : (a + b) - b = a :=
  Int.add_sub_cancel a b

private theorem int_add_sub_add_right (a b d : Int) : (a + d) - (b + d) = a - b := by
  rw [Int.sub_eq_add_neg, Int.neg_add, ← Int.sub_eq_add_neg]
  calc a + d + (-b + -d) = (a + -b) + (d + -d) := by ac_rfl
    _ = (a + -b) + 0 := by rw [Int.add_right_neg]
    _ = a + -b := Int.add_zero _
    _ = a - b := Int.sub_eq_add_neg.symm

/-- Exact rational number `num / den` with strictly positive denominator `den > 0`. -/
structure RatQ where
  num : Int
  den : Int
  den_pos : 0 < den

namespace RatQ

def ofInt (n : Int) : RatQ := ⟨n, 1, Int.zero_lt_one⟩
def zero : RatQ := ofInt 0
def one : RatQ := ofInt 1
def two : RatQ := ofInt 2
def half : RatQ := ⟨1, 2, zero_lt_two⟩

def le (a b : RatQ) : Prop := a.num * b.den ≤ b.num * a.den
def lt (a b : RatQ) : Prop := a.num * b.den < b.num * a.den
def eqv (a b : RatQ) : Prop := a.num * b.den = b.num * a.den

def add (a b : RatQ) : RatQ :=
  ⟨a.num * b.den + b.num * a.den, a.den * b.den, Int.mul_pos a.den_pos b.den_pos⟩

def neg (a : RatQ) : RatQ :=
  ⟨-a.num, a.den, a.den_pos⟩

def sub (a b : RatQ) : RatQ :=
  ⟨a.num * b.den - b.num * a.den, a.den * b.den, Int.mul_pos a.den_pos b.den_pos⟩

def mul (a b : RatQ) : RatQ :=
  ⟨a.num * b.num, a.den * b.den, Int.mul_pos a.den_pos b.den_pos⟩

/-- Exact division `a / b` given a proof that `0 < b.num`. -/
def divPos (a b : RatQ) (hb : 0 < b.num) : RatQ :=
  ⟨a.num * b.den, a.den * b.num, Int.mul_pos a.den_pos hb⟩

def leDec (a b : RatQ) : Bool := decide (a.num * b.den ≤ b.num * a.den)

theorem leDec_true_iff (a b : RatQ) : leDec a b = true ↔ le a b := by
  simp [leDec, le]

/-- Exact integer half-up rounding of a rational cent amount:
    `floor(q + 1/2) = (2 * num + den) / (2 * den)`. -/
def roundHalfUp (q : RatQ) : Int :=
  (2 * q.num + q.den) / (2 * q.den)

theorem num_nonneg_of_zero_le {a : RatQ} (h : le zero a) : 0 ≤ a.num := by
  unfold le zero ofInt at h
  simp only [Int.zero_mul, Int.mul_one] at h
  exact h

theorem zero_le_of_num_nonneg {a : RatQ} (h : 0 ≤ a.num) : le zero a := by
  unfold le zero ofInt
  simp only [Int.zero_mul, Int.mul_one]
  exact h

theorem le_refl (a : RatQ) : le a a :=
  Int.le_refl (a.num * a.den)

theorem le_trans {a b c : RatQ} (hab : le a b) (hbc : le b c) : le a c := by
  unfold le at hab hbc ⊢
  have h1 : a.num * b.den * c.den ≤ b.num * a.den * c.den :=
    Int.mul_le_mul_of_nonneg_right hab (Int.le_of_lt c.den_pos)
  have h2 : b.num * c.den * a.den ≤ c.num * b.den * a.den :=
    Int.mul_le_mul_of_nonneg_right hbc (Int.le_of_lt a.den_pos)
  have heq1 : b.num * a.den * c.den = b.num * c.den * a.den := by ac_rfl
  have heq2 : a.num * b.den * c.den = (a.num * c.den) * b.den := by ac_rfl
  have heq3 : c.num * b.den * a.den = (c.num * a.den) * b.den := by ac_rfl
  rw [heq2, heq1] at h1
  rw [heq3] at h2
  exact int_mul_le_cancel_pos b.den_pos (Int.le_trans h1 h2)

theorem add_le_add {a b c d : RatQ} (hab : le a b) (hcd : le c d) : le (add a c) (add b d) := by
  unfold le at hab hcd
  unfold le add
  simp only
  have h1 : (a.num * b.den) * (c.den * d.den) ≤ (b.num * a.den) * (c.den * d.den) :=
    Int.mul_le_mul_of_nonneg_right hab (Int.le_of_lt (Int.mul_pos c.den_pos d.den_pos))
  have h2 : (c.num * d.den) * (a.den * b.den) ≤ (d.num * c.den) * (a.den * b.den) :=
    Int.mul_le_mul_of_nonneg_right hcd (Int.le_of_lt (Int.mul_pos a.den_pos b.den_pos))
  have hl : (a.num * c.den + c.num * a.den) * (b.den * d.den) =
      (a.num * b.den) * (c.den * d.den) + (c.num * d.den) * (a.den * b.den) := by
    rw [Int.add_mul]
    have t1 : (a.num * c.den) * (b.den * d.den) = (a.num * b.den) * (c.den * d.den) := by ac_rfl
    have t2 : (c.num * a.den) * (b.den * d.den) = (c.num * d.den) * (a.den * b.den) := by ac_rfl
    rw [t1, t2]
  have hr : (b.num * d.den + d.num * b.den) * (a.den * c.den) =
      (b.num * a.den) * (c.den * d.den) + (d.num * c.den) * (a.den * b.den) := by
    rw [Int.add_mul]
    have t1 : (b.num * d.den) * (a.den * c.den) = (b.num * a.den) * (c.den * d.den) := by ac_rfl
    have t2 : (d.num * b.den) * (a.den * c.den) = (d.num * c.den) * (a.den * b.den) := by ac_rfl
    rw [t1, t2]
  rw [hl, hr]
  exact Int.add_le_add h1 h2

theorem mul_nonneg {a b : RatQ} (ha : le zero a) (hb : le zero b) : le zero (mul a b) := by
  apply zero_le_of_num_nonneg
  exact Int.mul_nonneg (num_nonneg_of_zero_le ha) (num_nonneg_of_zero_le hb)

theorem mul_le_mul_of_nonneg_left {c a b : RatQ} (hc : le zero c) (hab : le a b) :
    le (mul c a) (mul c b) := by
  unfold le at hab
  unfold le mul
  simp only
  have hcc : 0 ≤ c.num * c.den := Int.mul_nonneg (num_nonneg_of_zero_le hc) (Int.le_of_lt c.den_pos)
  have h1 : (c.num * c.den) * (a.num * b.den) ≤ (c.num * c.den) * (b.num * a.den) :=
    Int.mul_le_mul_of_nonneg_left hab hcc
  have hl : (c.num * a.num) * (c.den * b.den) = (c.num * c.den) * (a.num * b.den) := by ac_rfl
  have hr : (c.num * b.num) * (c.den * a.den) = (c.num * c.den) * (b.num * a.den) := by ac_rfl
  rw [hl, hr]
  exact h1

theorem mul_le_mul_of_nonneg_right {a b c : RatQ} (hc : le zero c) (hab : le a b) :
    le (mul a c) (mul b c) := by
  unfold le at hab
  unfold le mul
  simp only
  have hcc : 0 ≤ c.num * c.den := Int.mul_nonneg (num_nonneg_of_zero_le hc) (Int.le_of_lt c.den_pos)
  have h1 : (a.num * b.den) * (c.num * c.den) ≤ (b.num * a.den) * (c.num * c.den) :=
    Int.mul_le_mul_of_nonneg_right hab hcc
  have hl : (a.num * c.num) * (b.den * c.den) = (a.num * b.den) * (c.num * c.den) := by ac_rfl
  have hr : (b.num * c.num) * (a.den * c.den) = (b.num * a.den) * (c.num * c.den) := by ac_rfl
  rw [hl, hr]
  exact h1

theorem sub_nonneg_iff (a b : RatQ) : le zero (sub b a) ↔ le a b := by
  unfold le zero ofInt sub
  simp only [Int.zero_mul, Int.mul_one]
  exact Int.sub_nonneg

theorem sub_nonneg_of_le {a b : RatQ} (h : le a b) : le zero (sub b a) :=
  (sub_nonneg_iff a b).2 h

theorem le_of_sub_nonneg {a b : RatQ} (h : le zero (sub b a)) : le a b :=
  (sub_nonneg_iff a b).1 h

end RatQ


/-! ===========================================================================
    Section I: Exact Rational Newton-Kantorovich Formal Certificates
    =========================================================================== -/

section Kantorovich

open RatQ

/-- Kantorovich contraction state `(beta, eta, L)` in exact rationals. -/
structure KState where
  beta : RatQ
  eta  : RatQ
  lip  : RatQ

/-- Kantorovich parameter `h = beta * eta * L`. -/
def KState.h (s : KState) : RatQ :=
  mul (mul s.beta s.eta) s.lip

/-- Exact rational Kantorovich discriminant `Delta = 1 - 2*h`. -/
def KState.disc (s : KState) : RatQ :=
  sub one (mul two s.h)

/-- Validity invariant for a Newton-Kantorovich ball certificate:
    `beta >= 0`, `eta >= 0`, `L >= 0`, and `2 * h <= 1`. -/
def KState.Certified (s : KState) : Prop :=
  le zero s.beta ∧ le zero s.eta ∧ le zero s.lip ∧ le (mul two s.h) one

/-- Theorem 1 (Kantorovich Discriminant Nonnegativity):
    Whenever `2 * (beta * eta * L) <= 1`, the exact rational discriminant
    `Delta = 1 - 2 * beta * eta * L` satisfies `0 <= Delta`. -/
theorem kantorovich_discriminant_nonneg {s : KState} (hc : s.Certified) :
    le zero s.disc :=
  sub_nonneg_of_le hc.2.2.2

/-- Theorem 2 (Kantorovich `h` Bounds and Discriminant Upper Bound):
    For any certified state, `0 <= h <= 1/2` and `Delta <= 1`. -/
theorem kantorovich_h_and_disc_bounds {s : KState} (hc : s.Certified) :
    le zero s.h ∧ le s.h half ∧ le s.disc one := by
  have hnonneg : le zero s.h :=
    mul_nonneg (mul_nonneg hc.1 hc.2.1) hc.2.2.1
  have hhalf : le s.h half := by
    have h2 := hc.2.2.2
    unfold le mul two one ofInt at h2
    unfold le half
    simp only [Int.one_mul, Int.mul_one] at h2 ⊢
    rw [Int.mul_comm s.h.num 2]
    exact h2
  have hdisc1 : le s.disc one := by
    unfold KState.disc le sub mul one two ofInt
    simp only [Int.one_mul, Int.mul_one]
    have h2h_nonneg : 0 ≤ 2 * s.h.num :=
      Int.mul_nonneg zero_le_two (num_nonneg_of_zero_le hnonneg)
    have h1 : s.h.den - 2 * s.h.num ≤ s.h.den - 0 :=
      Int.sub_le_sub_left h2h_nonneg s.h.den
    rwa [Int.sub_zero] at h1
  exact ⟨hnonneg, hhalf, hdisc1⟩

/-- Theorem 3 (Banach Perturbation Denominator Positivity):
    If `2 * h <= 1`, then `1 - h >= 1/2 > 0`, so `(1 - h).num > 0` and exact
    rational division by `1 - h` is always well-defined. -/
theorem kantorovich_one_sub_h_pos {h : RatQ} (h_le : le (mul two h) one) :
    le half (sub one h) ∧ 0 < (sub one h).num := by
  unfold le mul two one ofInt at h_le
  unfold le half sub one ofInt
  simp only [Int.one_mul, Int.mul_one] at h_le ⊢
  have h1 : h.den ≤ (h.den - h.num) * 2 := by
    rw [Int.mul_comm (h.den - h.num) 2, Int.mul_sub, Int.two_mul h.den]
    have hstep := Int.add_le_add_left h_le h.den
    have hsub := int_le_sub_iff.2 hstep
    calc h.den = h.den + (2 * h.num) - (2 * h.num) := (Int.add_sub_cancel _ _).symm
      _ ≤ (h.den + h.den) - 2 * h.num := Int.sub_le_sub_right (Int.add_le_add_left h_le h.den) (2 * h.num)
  have h2pos : 0 < (h.den - h.num) * 2 := Int.lt_of_lt_of_le h.den_pos h1
  have hpos : 0 < h.den - h.num := by
    cases Int.decLe (h.den - h.num) 0 with
    | isFalse hnot => exact Int.lt_of_not_ge hnot
    | isTrue hle0 =>
      have hprod : (h.den - h.num) * 2 ≤ 0 * 2 := Int.mul_le_mul_of_nonneg_right hle0 zero_le_two
      rw [Int.zero_mul] at hprod
      exact absurd (Int.lt_of_lt_of_le h2pos hprod) (Int.lt_irrefl 0)
  exact ⟨h1, hpos⟩

/-- Exact one-step Kantorovich majorant update `(beta', eta', L')`:
      `beta' = beta / (1 - h)`
      `eta'  = (h * eta) / (2 * (1 - h))`
      `L'    = L` -/
def kStep (s : KState) (hpos : 0 < (sub one s.h).num) : KState :=
  let omh := sub one s.h
  let two_omh := mul two omh
  have h2pos : 0 < two_omh.num := Int.mul_pos zero_lt_two hpos
  { beta := divPos s.beta omh hpos
    eta  := divPos (mul s.h s.eta) two_omh h2pos
    lip  := s.lip }

/-- Theorem 4 (Exact Newton Step Halving):
    Under `0 <= h <= 1/2` and `0 <= eta`, the next Kantorovich majorant step
    satisfies `2 * eta' <= eta` (at least geometric halving per iterate). -/
theorem kantorovich_next_eta_halving {s : KState} (hc : s.Certified)
    (hpos : 0 < (sub one s.h).num) :
    le (mul two (kStep s hpos).eta) s.eta := by
  have h2h : le (mul two s.h) one := hc.2.2.2
  have heta : 0 ≤ s.eta.num := num_nonneg_of_zero_le hc.2.1
  have hhd : 0 < s.h.den := s.h.den_pos
  have hed : 0 < s.eta.den := s.eta.den_pos
  have h2h_int : 2 * s.h.num ≤ s.h.den := by
    unfold le mul two one ofInt at h2h
    simp only [Int.one_mul, Int.mul_one] at h2h
    exact h2h
  unfold le kStep mul divPos sub two one ofInt
  simp only [Int.one_mul, Int.mul_one]
  have hgap : s.h.num ≤ s.h.den - s.h.num := by
    rw [Int.two_mul] at h2h_int
    exact int_le_sub_iff.2 h2h_int
  have hstep1 : s.h.num * (s.eta.num * (2 * (s.h.den * s.eta.den))) ≤
      (s.h.den - s.h.num) * (s.eta.num * (2 * (s.h.den * s.eta.den))) := by
    have hk : 0 ≤ s.eta.num * (2 * (s.h.den * s.eta.den)) :=
      Int.mul_nonneg heta (Int.mul_nonneg zero_le_two (Int.le_of_lt (Int.mul_pos hhd hed)))
    exact Int.mul_le_mul_of_nonneg_right hgap hk
  have hl :
      2 * (s.h.num * s.eta.num * s.h.den) * s.eta.den =
      s.h.num * (s.eta.num * (2 * (s.h.den * s.eta.den))) := by ac_rfl
  have hr :
      s.eta.num * (s.h.den * s.eta.den * (2 * (s.h.den - s.h.num))) =
      (s.h.den - s.h.num) * (s.eta.num * (2 * (s.h.den * s.eta.den))) := by ac_rfl
  rw [hl, hr]
  exact hstep1

/-- Theorem 5 (Exact Nested Ball Inclusion `eta_0 + 2 * eta_1 <= 2 * eta_0`):
    Every point in `B(x_1, 2 * eta_1)` lies inside `B(x_0, 2 * eta_0)`. -/
theorem kantorovich_ball_inclusion_one_step {s : KState} (hc : s.Certified)
    (hpos : 0 < (sub one s.h).num) :
    le (add s.eta (mul two (kStep s hpos).eta)) (mul two s.eta) := by
  have hhalf : le (mul two (kStep s hpos).eta) s.eta :=
    kantorovich_next_eta_halving hc hpos
  have hsum : le (add s.eta (mul two (kStep s hpos).eta)) (add s.eta s.eta) :=
    add_le_add (le_refl s.eta) hhalf
  have heq : le (add s.eta s.eta) (mul two s.eta) := by
    unfold le add mul two ofInt
    simp only [Int.one_mul]
    have h1 : (s.eta.num * s.eta.den + s.eta.num * s.eta.den) * s.eta.den =
        2 * s.eta.num * (s.eta.den * s.eta.den) := by
      rw [Int.add_mul, ← Int.two_mul (s.eta.num * s.eta.den * s.eta.den)]
      ac_rfl
    rw [h1]
    exact Int.le_refl _
  exact le_trans hsum heq

/-- Theorem 6 (Exact Quadratic Contraction and Invariant Preservation of `h`):
    After one Kantorovich step, `h' = beta' * eta' * L` satisfies
    `h' <= 2 * h^2`, `h' <= h`, and `(kStep s hpos).Certified`. -/
theorem kantorovich_next_h_quadratic {s : KState} (hc : s.Certified)
    (hpos : 0 < (sub one s.h).num) :
    le (kStep s hpos).h (mul two (mul s.h s.h)) ∧
    le (kStep s hpos).h s.h ∧
    (kStep s hpos).Certified := by
  have hbounds := kantorovich_h_and_disc_bounds hc
  have hhn : 0 ≤ s.h.num := num_nonneg_of_zero_le hbounds.1
  have hhd : 0 < s.h.den := s.h.den_pos
  have h2h_int : 2 * s.h.num ≤ s.h.den := by
    have h2 := hc.2.2.2
    unfold le mul two one ofInt at h2
    simp only [Int.one_mul, Int.mul_one] at h2
    exact h2
  have hd_le_2omh : s.h.den ≤ 2 * (s.h.den - s.h.num) := by
    rw [Int.mul_sub, Int.two_mul s.h.den]
    exact int_le_sub_iff.2 (Int.add_le_add_left h2h_int s.h.den)
  have h2omh_nonneg : 0 ≤ 2 * (s.h.den - s.h.num) :=
    Int.le_trans (Int.le_of_lt hhd) hd_le_2omh
  have hd_sq : s.h.den * s.h.den ≤ (2 * (s.h.den - s.h.num)) * (2 * (s.h.den - s.h.num)) :=
    Int.mul_le_mul hd_le_2omh hd_le_2omh (Int.le_of_lt hhd) h2omh_nonneg
  have hquad : le (kStep s hpos).h (mul two (mul s.h s.h)) := by
    unfold KState.h le kStep mul divPos sub two one ofInt
    simp only [Int.one_mul, Int.mul_one]
    let B := s.beta.num
    let Bd := s.beta.den
    let E := s.eta.num
    let Ed := s.eta.den
    let L := s.lip.num
    let Ld := s.lip.den
    let Hn := B * E * L
    let Hd := Bd * Ed * Ld
    have hHn : 0 ≤ Hn := hhn
    have hHd : 0 < Hd := hhd
    have hsq : Hd * Hd ≤ 4 * ((Hd - Hn) * (Hd - Hn)) := by
      have h4 : (2 * (Hd - Hn)) * (2 * (Hd - Hn)) = 4 * ((Hd - Hn) * (Hd - Hn)) := by
        calc (2 * (Hd - Hn)) * (2 * (Hd - Hn))
            = (2 * 2) * ((Hd - Hn) * (Hd - Hn)) := by ac_rfl
          _ = 4 * ((Hd - Hn) * (Hd - Hn)) := by rw [two_mul_two]
      rw [← h4]
      exact hd_sq
    have hfac : 0 ≤ Hn * Hn * Hd * Hd :=
      Int.mul_nonneg (Int.mul_nonneg (Int.mul_nonneg hHn hHn) (Int.le_of_lt hHd)) (Int.le_of_lt hHd)
    have hmain : (Hd * Hd) * (Hn * Hn * Hd * Hd) ≤
        (4 * ((Hd - Hn) * (Hd - Hn))) * (Hn * Hn * Hd * Hd) :=
      Int.mul_le_mul_of_nonneg_right hsq hfac
    have hlhs :
        B * Hd * (Hn * E * Hd) * L * (Hd * Hd) = (Hd * Hd) * (Hn * Hn * Hd * Hd) := by
      change B * Hd * (Hn * E * Hd) * L * (Hd * Hd) =
        (Hd * Hd) * ((B * E * L) * Hn * Hd * Hd)
      ac_rfl
    have hrhs :
        2 * (Hn * Hn) * (Bd * (Hd - Hn) * (Hd * Ed * (2 * (Hd - Hn))) * Ld) =
        (4 * ((Hd - Hn) * (Hd - Hn))) * (Hn * Hn * Hd * Hd) := by
      change 2 * (Hn * Hn) * (Bd * (Hd - Hn) * (Hd * Ed * (2 * (Hd - Hn))) * Ld) =
        (4 * ((Hd - Hn) * (Hd - Hn))) * (Hn * Hn * (Bd * Ed * Ld) * Hd)
      calc 2 * (Hn * Hn) * (Bd * (Hd - Hn) * (Hd * Ed * (2 * (Hd - Hn))) * Ld)
          = ((2 * 2) * ((Hd - Hn) * (Hd - Hn))) * (Hn * Hn * (Bd * Ed * Ld) * Hd) := by ac_rfl
        _ = (4 * ((Hd - Hn) * (Hd - Hn))) * (Hn * Hn * (Bd * Ed * Ld) * Hd) := by rw [two_mul_two]
    change B * Hd * (Hn * E * Hd) * L * (Hd * Hd) ≤
      2 * (Hn * Hn) * (Bd * (Hd - Hn) * (Hd * Ed * (2 * (Hd - Hn))) * Ld)
    rw [hlhs, hrhs]
    exact hmain
  have h2h2_le_h : le (mul two (mul s.h s.h)) s.h := by
    have hmul : le (mul (mul two s.h) s.h) (mul one s.h) :=
      mul_le_mul_of_nonneg_right hbounds.1 hc.2.2.2
    have h_assoc : le (mul two (mul s.h s.h)) (mul (mul two s.h) s.h) := by
      unfold le mul two ofInt
      simp only [Int.one_mul]
      have h1 : 2 * (s.h.num * s.h.num) * (s.h.den * s.h.den) =
          2 * s.h.num * s.h.num * (s.h.den * s.h.den) := by ac_rfl
      rw [h1]
      exact Int.le_refl _
    have h_one : le (mul one s.h) s.h := by
      unfold le mul one ofInt
      simp only [Int.one_mul]
      exact Int.le_refl _
    exact le_trans (le_trans h_assoc hmul) h_one
  have h_mono : le (kStep s hpos).h s.h := le_trans hquad h2h2_le_h
  have h2h_next : le (mul two (kStep s hpos).h) one := by
    have h2m : le (mul two (kStep s hpos).h) (mul two s.h) :=
      mul_le_mul_of_nonneg_left (zero_le_of_num_nonneg zero_le_two) h_mono
    exact le_trans h2m hc.2.2.2
  have hbeta' : le zero (kStep s hpos).beta := by
    apply zero_le_of_num_nonneg
    unfold kStep divPos
    simp only
    exact Int.mul_nonneg (num_nonneg_of_zero_le hc.1) (Int.le_of_lt (sub one s.h).den_pos)
  have heta' : le zero (kStep s hpos).eta := by
    apply zero_le_of_num_nonneg
    unfold kStep divPos mul
    simp only
    exact Int.mul_nonneg (Int.mul_nonneg hhn (num_nonneg_of_zero_le hc.2.1))
      (Int.le_of_lt (mul two (sub one s.h)).den_pos)
  exact ⟨hquad, h_mono, ⟨hbeta', heta', hc.2.2.1, h2h_next⟩⟩

/-- Inductive `n`-step Kantorovich majorant evolution tracking cumulative
    displacement `disp` alongside the certified state `st`. -/
structure KOrbit where
  st   : KState
  disp : RatQ
  cert : st.Certified

def kOrbitStep (o : KOrbit) : KOrbit :=
  let hpos := (kantorovich_one_sub_h_pos o.cert.2.2.2).2
  { st   := kStep o.st hpos
    disp := add o.disp o.st.eta
    cert := (kantorovich_next_h_quadratic o.cert hpos).2.2 }

def kOrbitIter : Nat → KOrbit → KOrbit
  | 0, o => o
  | n + 1, o => kOrbitIter n (kOrbitStep o)

/-- Theorem 7 (Inductive n-Step Global Ball Inclusion Invariant):
    For ALL `n : Nat`, the cumulative Newton orbit displacement plus the
    remaining certified ball radius `2 * eta_n` NEVER escapes `B(x_0, 2 * eta_0)`:
      `disp_n + 2 * eta_n <= disp_0 + 2 * eta_0`. -/
theorem kantorovich_orbit_ball_invariant (n : Nat) (o : KOrbit) :
    le (add (kOrbitIter n o).disp (mul two (kOrbitIter n o).st.eta))
       (add o.disp (mul two o.st.eta)) := by
  induction n generalizing o with
  | zero =>
    exact le_refl _
  | succ k ih =>
    simp only [kOrbitIter]
    have hstep_ih := ih (kOrbitStep o)
    have hpos := (kantorovich_one_sub_h_pos o.cert.2.2.2).2
    have hone : le (add o.st.eta (mul two (kStep o.st hpos).eta)) (mul two o.st.eta) :=
      kantorovich_ball_inclusion_one_step o.cert hpos
    have hadd_assoc :
        le (add (add o.disp o.st.eta) (mul two (kStep o.st hpos).eta))
           (add o.disp (add o.st.eta (mul two (kStep o.st hpos).eta))) := by
      unfold le add
      simp only
      let a := o.disp
      let b := o.st.eta
      let c := mul two (kStep o.st hpos).eta
      change ((a.num * b.den + b.num * a.den) * c.den + c.num * (a.den * b.den)) *
          (a.den * (b.den * c.den)) ≤
        (a.num * (b.den * c.den) + (b.num * c.den + c.num * b.den) * a.den) *
          (a.den * b.den * c.den)
      have hnum :
          (a.num * b.den + b.num * a.den) * c.den + c.num * (a.den * b.den) =
          a.num * (b.den * c.den) + (b.num * c.den + c.num * b.den) * a.den := by
        rw [Int.add_mul, Int.add_mul]
        have t1 : a.num * b.den * c.den = a.num * (b.den * c.den) := by ac_rfl
        have t2 : b.num * a.den * c.den = b.num * c.den * a.den := by ac_rfl
        have t3 : c.num * (a.den * b.den) = c.num * b.den * a.den := by ac_rfl
        rw [t1, t2, t3]
        ac_rfl
      have hden : a.den * b.den * c.den = a.den * (b.den * c.den) := by ac_rfl
      rw [hnum, hden]
      exact Int.le_refl _
    have hstep_drop :
        le (add o.disp (add o.st.eta (mul two (kStep o.st hpos).eta)))
           (add o.disp (mul two o.st.eta)) :=
      add_le_add (le_refl o.disp) hone
    exact le_trans hstep_ih (le_trans hadd_assoc hstep_drop)

/-- Theorem 8 (Inductive `n`-Step Geometric Step-Size Decay):
    For every `n : Nat`, `2^n * eta_n <= eta_0` in exact rationals. -/
def pow2Rat : Nat → RatQ
  | 0 => one
  | n + 1 => mul two (pow2Rat n)

theorem pow2Rat_nonneg (n : Nat) : le zero (pow2Rat n) := by
  induction n with
  | zero => exact zero_le_of_num_nonneg (Int.le_of_lt Int.zero_lt_one)
  | succ k ih => exact mul_nonneg (zero_le_of_num_nonneg zero_le_two) ih

theorem kantorovich_orbit_geometric_decay (n : Nat) (o : KOrbit) :
    le (mul (pow2Rat n) (kOrbitIter n o).st.eta) o.st.eta := by
  induction n generalizing o with
  | zero =>
    simp only [kOrbitIter, pow2Rat]
    unfold le mul one ofInt
    simp only [Int.one_mul]
    exact Int.le_refl _
  | succ k ih =>
    simp only [kOrbitIter, pow2Rat]
    have hih := ih (kOrbitStep o)
    have hpos := (kantorovich_one_sub_h_pos o.cert.2.2.2).2
    have hhalf : le (mul two (kStep o.st hpos).eta) o.st.eta :=
      kantorovich_next_eta_halving o.cert hpos
    have hmul : le (mul two (mul (pow2Rat k) (kOrbitIter k (kOrbitStep o)).st.eta))
                   (mul two (kStep o.st hpos).eta) :=
      mul_le_mul_of_nonneg_left (zero_le_of_num_nonneg zero_le_two) hih
    have hassoc :
        le (mul (mul two (pow2Rat k)) (kOrbitIter k (kOrbitStep o)).st.eta)
           (mul two (mul (pow2Rat k) (kOrbitIter k (kOrbitStep o)).st.eta)) := by
      unfold le mul
      simp only
      have h1 :
          (two.num * (pow2Rat k).num * (kOrbitIter k (kOrbitStep o)).st.eta.num) *
            (two.den * ((pow2Rat k).den * (kOrbitIter k (kOrbitStep o)).st.eta.den)) =
          (two.num * ((pow2Rat k).num * (kOrbitIter k (kOrbitStep o)).st.eta.num)) *
            (two.den * (pow2Rat k).den * (kOrbitIter k (kOrbitStep o)).st.eta.den) := by ac_rfl
      rw [h1]
      exact Int.le_refl _
    exact le_trans (le_trans hassoc hmul) hhalf

/-- Theorem 9 (Exact Rational `isqrt`-Floor Radius Soundness — Matches Python & C11):
    Given `u = beta * L > 0`, `eta >= 0`, `2 * u * eta <= 1`, and ANY exact
    rational lower bound `s` satisfying `0 <= s`, `1 - 2*u*eta <= s`, and
    `s * s <= 1 - 2*u*eta`, define `r_cert = (1 - s) / u` and
    `r_uniq = (1 + s) / u`. Then ALL FOUR exact Kantorovich bounds hold:
      (1) `eta <= r_cert`,
      (2) `r_cert <= 2 * eta`,
      (3) `r_cert <= r_uniq`,
      (4) Exact majorant quadratic inclusion:
          `u * r_cert^2 + 2 * eta <= 2 * r_cert`
          (proving `r_* <= r_cert <= r_{**}` without transcendental `sqrt`!). -/
theorem kantorovich_sqrt_lb_cert_bounds
    {u eta s : RatQ}
    (hu_pos : 0 < u.num)
    (heta_nonneg : le zero eta)
    (hs_nonneg : le zero s)
    (hs_ge_disc : le (sub one (mul two (mul u eta))) s)
    (hs_sq : le (mul s s) (sub one (mul two (mul u eta)))) :
    let r_cert := divPos (sub one s) u hu_pos
    let r_uniq := divPos (add one s) u hu_pos
    le eta r_cert ∧
    le r_cert (mul two eta) ∧
    le r_cert r_uniq ∧
    le (add (mul u (mul r_cert r_cert)) (mul two eta)) (mul two r_cert) := by
  intro r_cert r_uniq
  have hsn : 0 ≤ s.num := num_nonneg_of_zero_le hs_nonneg
  have hsd : 0 < s.den := s.den_pos
  have hen : 0 ≤ eta.num := num_nonneg_of_zero_le heta_nonneg
  have hed : 0 < eta.den := eta.den_pos
  have hud : 0 < u.den := u.den_pos
  have h_s_ge_disc_i : (u.den * eta.den - 2 * (u.num * eta.num)) * s.den ≤ s.num * (u.den * eta.den) := by
    unfold le sub mul two one ofInt at hs_ge_disc
    simp only [Int.one_mul, Int.mul_one] at hs_ge_disc
    exact hs_ge_disc
  have h_s_sq_i : s.num * s.num * (u.den * eta.den) ≤
      (u.den * eta.den - 2 * (u.num * eta.num)) * (s.den * s.den) := by
    unfold le sub mul two one ofInt at hs_sq
    simp only [Int.one_mul, Int.mul_one] at hs_sq
    exact hs_sq
  have hs_le_1 : s.num ≤ s.den := by
    have h2ue_nonneg : 0 ≤ 2 * (u.num * eta.num) :=
      Int.mul_nonneg zero_le_two (Int.mul_nonneg (Int.le_of_lt hu_pos) hen)
    have hdiff_le : u.den * eta.den - 2 * (u.num * eta.num) ≤ u.den * eta.den := by
      have h1 := Int.sub_le_sub_left h2ue_nonneg (u.den * eta.den)
      rwa [Int.sub_zero] at h1
    have h_ss_le_dd : s.num * s.num * (u.den * eta.den) ≤ (u.den * eta.den) * (s.den * s.den) :=
      Int.le_trans h_s_sq_i (Int.mul_le_mul_of_nonneg_right hdiff_le (Int.le_of_lt (Int.mul_pos hsd hsd)))
    have h_ss_dd : s.num * s.num ≤ s.den * s.den := by
      apply int_mul_le_cancel_pos (Int.mul_pos hud hed)
      rw [Int.mul_comm (s.den * s.den) (u.den * eta.den)]
      exact h_ss_le_dd
    cases Int.decLe s.num s.den with
    | isTrue hcmp => exact hcmp
    | isFalse hnot =>
      have hgt : s.den < s.num := Int.lt_of_not_ge hnot
      have hpos_diff : 0 < s.num - s.den := int_sub_pos_of_lt hgt
      have hsn_pos : 0 < s.num := Int.lt_trans hsd hgt
      have h1 : s.den * s.den < s.num * s.den := by
        have h := Int.mul_pos hpos_diff hsd
        rw [Int.sub_mul] at h
        exact int_lt_of_sub_pos h
      have h2 : s.num * s.den < s.num * s.num := by
        have h := Int.mul_pos hsn_pos hpos_diff
        rw [Int.mul_sub] at h
        exact int_lt_of_sub_pos h
      exact absurd (Int.lt_of_le_of_lt h_ss_dd (Int.lt_trans h1 h2)) (Int.lt_irrefl _)
  -- Part (1): eta <= r_cert
  have hpart1 : le eta r_cert := by
    unfold r_cert le divPos sub one ofInt
    simp only [Int.one_mul, Int.mul_one]
    have hdiff_sq :
        2 * (u.num * eta.num) * (s.den * s.den) ≤
        (s.den - s.num) * (s.den + s.num) * (u.den * eta.den) := by
      have hexp : (s.den - s.num) * (s.den + s.num) = s.den * s.den - s.num * s.num := by
        rw [Int.sub_mul, Int.mul_add, Int.mul_add, Int.mul_comm s.num s.den,
            Int.sub_eq_add_neg, Int.neg_add, ← Int.sub_eq_add_neg]
        calc s.den * s.den + s.den * s.num + (-(s.den * s.num) + -(s.num * s.num))
            = (s.den * s.den + -(s.num * s.num)) + (s.den * s.num + -(s.den * s.num)) := by ac_rfl
          _ = (s.den * s.den + -(s.num * s.num)) + 0 := by rw [Int.add_right_neg]
          _ = s.den * s.den + -(s.num * s.num) := Int.add_zero _
          _ = s.den * s.den - s.num * s.num := Int.sub_eq_add_neg.symm
      rw [hexp, Int.sub_mul]
      have hre : (u.den * eta.den - 2 * (u.num * eta.num)) * (s.den * s.den) =
          (s.den * s.den) * (u.den * eta.den) - 2 * (u.num * eta.num) * (s.den * s.den) := by
        rw [Int.sub_mul, Int.mul_comm (u.den * eta.den) (s.den * s.den)]
      have hsq' : s.num * s.num * (u.den * eta.den) ≤
          (s.den * s.den) * (u.den * eta.den) - 2 * (u.num * eta.num) * (s.den * s.den) :=
        hre ▸ h_s_sq_i
      have hadd := int_le_sub_iff.1 hsq'
      rw [Int.add_comm] at hadd
      exact int_le_sub_iff.2 hadd
    have hsp_le : s.den + s.num ≤ 2 * s.den := by
      rw [Int.two_mul]
      exact Int.add_le_add_left hs_le_1 s.den
    have hstep :
        (s.den - s.num) * (s.den + s.num) * (u.den * eta.den) ≤
        (s.den - s.num) * (2 * s.den) * (u.den * eta.den) := by
      have h1 : (s.den - s.num) * (s.den + s.num) ≤ (s.den - s.num) * (2 * s.den) :=
        Int.mul_le_mul_of_nonneg_left hsp_le (int_sub_nonneg_of_le hs_le_1)
      exact Int.mul_le_mul_of_nonneg_right h1 (Int.le_of_lt (Int.mul_pos hud hed))
    have hcomb := Int.le_trans hdiff_sq hstep
    apply int_mul_le_cancel_pos (Int.mul_pos zero_lt_two hsd)
    have hl : eta.num * (s.den * u.num) * (2 * s.den) = 2 * (u.num * eta.num) * (s.den * s.den) := by ac_rfl
    have hr : (s.den - s.num) * u.den * eta.den * (2 * s.den) =
        (s.den - s.num) * (2 * s.den) * (u.den * eta.den) := by ac_rfl
    rw [hl, hr]
    exact hcomb
  -- Part (2): r_cert <= 2 * eta
  have hpart2 : le r_cert (mul two eta) := by
    unfold r_cert le divPos sub mul two one ofInt
    simp only [Int.one_mul, Int.mul_one]
    have h1 : (s.den - s.num) * (u.den * eta.den) ≤ 2 * (u.num * eta.num) * s.den := by
      rw [Int.sub_mul] at h_s_ge_disc_i ⊢
      rw [Int.mul_comm (u.den * eta.den) s.den] at h_s_ge_disc_i
      have hadd := int_sub_le_iff.1 h_s_ge_disc_i
      rw [Int.add_comm] at hadd
      exact int_sub_le_iff.2 hadd
    have hl : (s.den - s.num) * u.den * eta.den = (s.den - s.num) * (u.den * eta.den) := by ac_rfl
    have hr : 2 * eta.num * (s.den * u.num) = 2 * (u.num * eta.num) * s.den := by ac_rfl
    rw [hl, hr]
    exact h1
  -- Part (3): r_cert <= r_uniq
  have hpart3 : le r_cert r_uniq := by
    unfold r_cert r_uniq le divPos sub add one ofInt
    simp only [Int.one_mul, Int.mul_one]
    have hdiff_le_add : s.den - s.num ≤ s.den + s.num := by
      have h1 : -s.num ≤ s.num :=
        Int.le_trans (Int.neg_nonpos_of_nonneg hsn) hsn
      rw [Int.sub_eq_add_neg]
      exact Int.add_le_add_left h1 s.den
    have hk : 0 ≤ u.den * (s.den * u.num) :=
      Int.mul_nonneg (Int.le_of_lt hud) (Int.mul_nonneg (Int.le_of_lt hsd) (Int.le_of_lt hu_pos))
    have h2 := Int.mul_le_mul_of_nonneg_right hdiff_le_add hk
    have hl : (s.den - s.num) * (u.den * (s.den * u.num)) = (s.den - s.num) * u.den * (s.den * u.num) := by ac_rfl
    have hr : (s.den + s.num) * (u.den * (s.den * u.num)) = (s.den + s.num) * u.den * (s.den * u.num) := by ac_rfl
    rw [hl, hr] at h2
    exact h2
  -- Part (4): Exact majorant quadratic inclusion: u * r_cert^2 + 2 * eta <= 2 * r_cert
  have hpart4 : le (add (mul u (mul r_cert r_cert)) (mul two eta)) (mul two r_cert) := by
    unfold r_cert le add mul divPos sub two one ofInt
    simp only [Int.one_mul, Int.mul_one]
    let a := s.den - s.num
    have hident : a * a - 2 * s.den * a = s.num * s.num - s.den * s.den := by
      change (s.den - s.num) * (s.den - s.num) - 2 * s.den * (s.den - s.num) =
        s.num * s.num - s.den * s.den
      rw [Int.sub_mul, Int.mul_sub, Int.mul_sub, Int.mul_sub, Int.mul_comm s.num s.den]
      have h2s : 2 * s.den * s.den = s.den * s.den + s.den * s.den := by
        rw [Int.mul_assoc, Int.two_mul]
      have h2sn : 2 * s.den * s.num = s.den * s.num + s.den * s.num := by
        rw [Int.mul_assoc, Int.two_mul]
      rw [h2s, h2sn]
      -- Expand all subtractions into sums + negations and cancel symmetrically
      simp only [Int.sub_eq_add_neg, Int.neg_add, Int.neg_neg]
      calc s.den * s.den + -(s.den * s.num) + (-(s.den * s.num) + s.num * s.num) +
            (-(s.den * s.den) + -(s.den * s.den) + (s.den * s.num + s.den * s.num))
          = (s.num * s.num + -(s.den * s.den)) +
            ((s.den * s.den + -(s.den * s.den)) +
              ((s.den * s.num + -(s.den * s.num)) + (s.den * s.num + -(s.den * s.num)))) := by ac_rfl
        _ = (s.num * s.num + -(s.den * s.den)) + (0 + (0 + 0)) := by
            rw [Int.add_right_neg, Int.add_right_neg]
        _ = s.num * s.num + -(s.den * s.den) := by
            rw [Int.add_zero, Int.add_zero, Int.add_zero]
    have hcore :
        (a * a) * (u.den * eta.den) + 2 * (u.num * eta.num) * (s.den * s.den) ≤
        (2 * s.den * a) * (u.den * eta.den) := by
      have hre : (u.den * eta.den - 2 * (u.num * eta.num)) * (s.den * s.den) =
          (s.den * s.den) * (u.den * eta.den) - 2 * (u.num * eta.num) * (s.den * s.den) := by
        rw [Int.sub_mul, Int.mul_comm (u.den * eta.den) (s.den * s.den)]
      have hsq' : s.num * s.num * (u.den * eta.den) ≤
          (s.den * s.den) * (u.den * eta.den) - 2 * (u.num * eta.num) * (s.den * s.den) :=
        hre ▸ h_s_sq_i
      have hdiff :
          a * a * (u.den * eta.den) - 2 * s.den * a * (u.den * eta.den) =
          s.num * s.num * (u.den * eta.den) - s.den * s.den * (u.den * eta.den) := by
        calc a * a * (u.den * eta.den) - 2 * s.den * a * (u.den * eta.den)
            = (a * a - 2 * s.den * a) * (u.den * eta.den) := (Int.sub_mul _ _ _).symm
          _ = (s.num * s.num - s.den * s.den) * (u.den * eta.den) :=
              congrArg (· * (u.den * eta.den)) hident
          _ = s.num * s.num * (u.den * eta.den) - s.den * s.den * (u.den * eta.den) :=
              Int.sub_mul _ _ _
      have h1 : s.num * s.num * (u.den * eta.den) + 2 * (u.num * eta.num) * (s.den * s.den) ≤
          s.den * s.den * (u.den * eta.den) := int_le_sub_iff.1 hsq'
      have h2 : s.num * s.num * (u.den * eta.den) - s.den * s.den * (u.den * eta.den) ≤
          -(2 * (u.num * eta.num) * (s.den * s.den)) := by
        have hneg : s.num * s.num * (u.den * eta.den) - s.den * s.den * (u.den * eta.den) +
            2 * (u.num * eta.num) * (s.den * s.den) ≤ 0 := by
          have ha : s.num * s.num * (u.den * eta.den) - s.den * s.den * (u.den * eta.den) +
              2 * (u.num * eta.num) * (s.den * s.den) =
              (s.num * s.num * (u.den * eta.den) + 2 * (u.num * eta.num) * (s.den * s.den)) -
                s.den * s.den * (u.den * eta.den) := by
            simp only [Int.sub_eq_add_neg]; ac_rfl
          rw [ha]
          have hb := Int.sub_le_sub_right h1 (s.den * s.den * (u.den * eta.den))
          rwa [Int.sub_self] at hb
        have hc := Int.add_le_add_right hneg (-(2 * (u.num * eta.num) * (s.den * s.den)))
        rw [Int.add_assoc, Int.add_right_neg, Int.add_zero, Int.zero_add] at hc
        exact hc
      rw [← hdiff] at h2
      have h3 := Int.add_le_add_right h2 (2 * (u.num * eta.num) * (s.den * s.den))
      rw [Int.add_left_neg] at h3
      have h4 := Int.add_le_add_right h3 (2 * s.den * a * (u.den * eta.den))
      rw [Int.zero_add] at h4
      have h5 :
          a * a * (u.den * eta.den) - 2 * s.den * a * (u.den * eta.den) +
            2 * (u.num * eta.num) * (s.den * s.den) + 2 * s.den * a * (u.den * eta.den) =
          a * a * (u.den * eta.den) + 2 * (u.num * eta.num) * (s.den * s.den) := by
        simp only [Int.sub_eq_add_neg]
        calc a * a * (u.den * eta.den) + -(2 * s.den * a * (u.den * eta.den)) +
              2 * (u.num * eta.num) * (s.den * s.den) + 2 * s.den * a * (u.den * eta.den)
            = (a * a * (u.den * eta.den) + 2 * (u.num * eta.num) * (s.den * s.den)) +
              (2 * s.den * a * (u.den * eta.den) + -(2 * s.den * a * (u.den * eta.den))) := by ac_rfl
          _ = (a * a * (u.den * eta.den) + 2 * (u.num * eta.num) * (s.den * s.den)) + 0 := by
              rw [Int.add_right_neg]
          _ = a * a * (u.den * eta.den) + 2 * (u.num * eta.num) * (s.den * s.den) := Int.add_zero _
      rwa [h5] at h4
    let K := u.den * (u.num * u.num) * s.den
    have hK : 0 ≤ K :=
      Int.le_of_lt (Int.mul_pos (Int.mul_pos hud (Int.mul_pos hu_pos hu_pos)) hsd)
    have hscaled :
        ((a * a) * (u.den * eta.den) + 2 * (u.num * eta.num) * (s.den * s.den)) * K ≤
        ((2 * s.den * a) * (u.den * eta.den)) * K :=
      Int.mul_le_mul_of_nonneg_right hcore hK
    have hlhs :
        (u.num * (a * u.den * (a * u.den)) * eta.den +
          2 * eta.num * (u.den * (s.den * u.num * (s.den * u.num)))) * (s.den * u.num) =
        ((a * a) * (u.den * eta.den) + 2 * (u.num * eta.num) * (s.den * s.den)) * K := by
      rw [Int.add_mul, Int.add_mul]
      have t1 :
          u.num * (a * u.den * (a * u.den)) * eta.den * (s.den * u.num) =
          (a * a) * (u.den * eta.den) * K := by
        change u.num * (a * u.den * (a * u.den)) * eta.den * (s.den * u.num) =
          (a * a) * (u.den * eta.den) * (u.den * (u.num * u.num) * s.den)
        ac_rfl
      have t2 :
          2 * eta.num * (u.den * (s.den * u.num * (s.den * u.num))) * (s.den * u.num) =
          2 * (u.num * eta.num) * (s.den * s.den) * K := by
        change 2 * eta.num * (u.den * (s.den * u.num * (s.den * u.num))) * (s.den * u.num) =
          2 * (u.num * eta.num) * (s.den * s.den) * (u.den * (u.num * u.num) * s.den)
        ac_rfl
      rw [t1, t2]
    have hrhs :
        2 * (a * u.den) * (u.den * (s.den * u.num * (s.den * u.num)) * eta.den) =
        ((2 * s.den * a) * (u.den * eta.den)) * K := by
      change 2 * (a * u.den) * (u.den * (s.den * u.num * (s.den * u.num)) * eta.den) =
        ((2 * s.den * a) * (u.den * eta.den)) * (u.den * (u.num * u.num) * s.den)
      ac_rfl
    change (u.num * (a * u.den * (a * u.den)) * eta.den +
        2 * eta.num * (u.den * (s.den * u.num * (s.den * u.num)))) * (s.den * u.num) ≤
      2 * (a * u.den) * (u.den * (s.den * u.num * (s.den * u.num)) * eta.den)
    rw [hlhs, hrhs]
    exact hscaled
  exact ⟨hpart1, hpart2, hpart3, hpart4⟩

end Kantorovich


/-! ===========================================================================
    Section II: Exact Fail-Closed Quote Interval Soundness
    =========================================================================== -/

section FailClosedQuote

open RatQ

/-- Single bill-of-quantities line item carrying nonnegative unit rate `rate`
    and certified lower/upper quantity interval `[qtyMin, qtyMax]`. -/
structure QuoteLine where
  rate   : RatQ
  qtyMin : RatQ
  qtyMax : RatQ

/-- True quantity realization for a single line item. -/
structure LineSample where
  line    : QuoteLine
  trueQty : RatQ

/-- Soundness predicate for a line item: nonnegative rate and true quantity
    enclosed in `[qtyMin, qtyMax]`. -/
def LineSample.Valid (s : LineSample) : Prop :=
  le zero s.line.rate ∧ le s.line.qtyMin s.trueQty ∧ le s.trueQty s.line.qtyMax

def totalMin : List LineSample → RatQ
  | [] => zero
  | s :: rest => add (mul s.line.rate s.line.qtyMin) (totalMin rest)

def totalTrue : List LineSample → RatQ
  | [] => zero
  | s :: rest => add (mul s.line.rate s.trueQty) (totalTrue rest)

def totalMax : List LineSample → RatQ
  | [] => zero
  | s :: rest => add (mul s.line.rate s.line.qtyMax) (totalMax rest)

def AllValid : List LineSample → Prop
  | [] => True
  | s :: rest => s.Valid ∧ AllValid rest

/-- Theorem 10 (Per-Line Monotonic Cost Enclosure):
    For any line with nonnegative rate `c >= 0` and true area `A in [A^-, A^+]`,
    exact line cost satisfies `c * A^- <= c * A <= c * A^+`. -/
theorem line_cost_interval_sound {s : LineSample} (hv : s.Valid) :
    le (mul s.line.rate s.line.qtyMin) (mul s.line.rate s.trueQty) ∧
    le (mul s.line.rate s.trueQty) (mul s.line.rate s.line.qtyMax) :=
  ⟨mul_le_mul_of_nonneg_left hv.1 hv.2.1, mul_le_mul_of_nonneg_left hv.1 hv.2.2⟩

/-- Theorem 11 (Arbitrary Bill-of-Quantities Sum Interval Soundness):
    If every takeoff element has `c_i >= 0` and `A_i in [A_i^-, A_i^+]`, then
    the exact total quote `Q = sum(c_i * A_i)` lies strictly inside
    `[sum(c_i * A_i^-), sum(c_i * A_i^+)]` (zero silent under- or over-quoting). -/
theorem quote_sum_interval_sound :
    ∀ (items : List LineSample), AllValid items →
      le (totalMin items) (totalTrue items) ∧
      le (totalTrue items) (totalMax items)
  | [], _ => ⟨le_refl zero, le_refl zero⟩
  | s :: rest, ⟨hs, hrest⟩ => by
    have hline := line_cost_interval_sound hs
    have htail := quote_sum_interval_sound rest hrest
    exact ⟨add_le_add hline.1 htail.1, add_le_add hline.2 htail.2⟩

/-- Theorem 12 (Waste/Overhead/Tax Factor and Mobilization Monotonicity):
    Applying any nonnegative multiplier `factor >= 0` (such as
    `(1 + waste)(1 + overhead)(1 + tax)`) and mobilization add-on `mob`
    preserves exact quote interval enclosure. -/
theorem quote_markup_tax_monotonic
    {qMin qTrue qMax factor mob : RatQ}
    (hf : le zero factor)
    (hlo : le qMin qTrue)
    (hhi : le qTrue qMax) :
    le (add (mul factor qMin) mob) (add (mul factor qTrue) mob) ∧
    le (add (mul factor qTrue) mob) (add (mul factor qMax) mob) :=
  ⟨add_le_add (mul_le_mul_of_nonneg_left hf hlo) (le_refl mob),
   add_le_add (mul_le_mul_of_nonneg_left hf hhi) (le_refl mob)⟩

/-- Helper lemma: exact integer floor-division monotonicity on scaled rationals
    (`a <= b -> roundHalfUp a <= roundHalfUp b`). -/
theorem cent_rounding_monotone {a b : RatQ} (hab : le a b) :
    roundHalfUp a ≤ roundHalfUp b := by
  unfold roundHalfUp
  have ha_pos : 0 < 2 * a.den := Int.mul_pos zero_lt_two a.den_pos
  have hbd : 0 < b.den := b.den_pos
  have had : 0 < a.den := a.den_pos
  have h1 : (2 * a.num + a.den) / (2 * a.den) =
      (b.den * (2 * a.num + a.den)) / (b.den * (2 * a.den)) :=
    (Int.mul_ediv_mul_of_pos _ _ hbd).symm
  have h2 : (2 * b.num + b.den) / (2 * b.den) =
      (a.den * (2 * b.num + b.den)) / (a.den * (2 * b.den)) :=
    (Int.mul_ediv_mul_of_pos _ _ had).symm
  have hden_eq : a.den * (2 * b.den) = b.den * (2 * a.den) := by ac_rfl
  rw [h1, h2, hden_eq]
  have hnum_le : b.den * (2 * a.num + a.den) ≤ a.den * (2 * b.num + b.den) := by
    rw [Int.mul_add, Int.mul_add]
    unfold le at hab
    have t1 : b.den * (2 * a.num) = 2 * (a.num * b.den) := by ac_rfl
    have t2 : a.den * (2 * b.num) = 2 * (b.num * a.den) := by ac_rfl
    have t3 : b.den * a.den = a.den * b.den := by ac_rfl
    rw [t1, t2, t3]
    exact Int.add_le_add_right (Int.mul_le_mul_of_nonneg_left hab zero_le_two) (a.den * b.den)
  exact Int.ediv_le_ediv (Int.mul_pos hbd ha_pos) hnum_le

/-- Theorem 13 (Exact Cent-Rounding Agreement Under Bracket Collapse):
    If `qMin <= qTrue <= qMax` and the lower/upper interval endpoints round to
    the same integer cent (`roundHalfUp qMin = roundHalfUp qMax`), then the
    true exact quote `qTrue` MUST round to that exact same cent! -/
theorem cent_rounding_squeeze {qMin qTrue qMax : RatQ}
    (hlo : le qMin qTrue)
    (hhi : le qTrue qMax)
    (hagree : roundHalfUp qMin = roundHalfUp qMax) :
    roundHalfUp qTrue = roundHalfUp qMin := by
  have h1 : roundHalfUp qMin ≤ roundHalfUp qTrue := cent_rounding_monotone hlo
  have h2 : roundHalfUp qTrue ≤ roundHalfUp qMax := cent_rounding_monotone hhi
  rw [← hagree] at h2
  exact Int.le_antisymm h2 h1

/-- Executable fail-closed quote emission gate:
    Returns `some (roundHalfUp qMin)` ONLY when:
      1. Zero ambiguity hazards (`hazardCount = 0`),
      2. Valid interval (`qMin <= qMax`),
      3. Interval width within tolerance (`qMax - qMin <= maxWidth`),
      4. Lower and upper endpoints agree to the exact integer cent
         (`roundHalfUp qMin = roundHalfUp qMax`).
    Otherwise returns `none` (quarantined for engineer review — zero silent quote). -/
def failClosedQuoteGate (hazardCount : Nat) (qMin qMax maxWidth : RatQ) : Option Int :=
  if decide (hazardCount = 0) && leDec qMin qMax && leDec (sub qMax qMin) maxWidth &&
     decide (roundHalfUp qMin = roundHalfUp qMax) then
    some (roundHalfUp qMin)
  else
    none

/-- Theorem 14 (End-to-End Fail-Closed Quote Gate Soundness):
    Whenever `failClosedQuoteGate` certifies an integer-cent quote `c` on a
    list of valid line items (after applying nonnegative markup/tax factor and
    mobilization), ALL FOUR guarantees hold simultaneously:
      (1) `hazardCount = 0`,
      (2) total quote interval width `qMax - qMin <= maxWidth`,
      (3) exact true quote lies inside `[qMin, qMax]`, and
      (4) the certified integer-cent quote `c` is IDENTICAL to `roundHalfUp qTrue`
          (mathematically 0% silent quoting error!). -/
theorem fail_closed_quote_gate_sound
    {items : List LineSample} {factor mob maxWidth : RatQ}
    {hazardCount : Nat} {c : Int}
    (hvalid : AllValid items)
    (hfactor : le zero factor)
    (hgate : failClosedQuoteGate hazardCount
               (add (mul factor (totalMin items)) mob)
               (add (mul factor (totalMax items)) mob)
               maxWidth = some c) :
    let qMin  := add (mul factor (totalMin items)) mob
    let qTrue := add (mul factor (totalTrue items)) mob
    let qMax  := add (mul factor (totalMax items)) mob
    hazardCount = 0 ∧
    le (sub qMax qMin) maxWidth ∧
    le qMin qTrue ∧ le qTrue qMax ∧
    roundHalfUp qTrue = c := by
  intro qMin qTrue qMax
  unfold failClosedQuoteGate at hgate
  cases hcond :
      (decide (hazardCount = 0) && leDec qMin qMax && leDec (sub qMax qMin) maxWidth &&
        decide (roundHalfUp qMin = roundHalfUp qMax)) with
  | false =>
    change (if (decide (hazardCount = 0) && leDec qMin qMax && leDec (sub qMax qMin) maxWidth &&
        decide (roundHalfUp qMin = roundHalfUp qMax)) = true then
        some (roundHalfUp qMin) else none) = some c at hgate
    rw [hcond] at hgate
    simp only [Bool.false_eq_true, ↓reduceIte] at hgate
    cases hgate
  | true =>
    change (if (decide (hazardCount = 0) && leDec qMin qMax && leDec (sub qMax qMin) maxWidth &&
        decide (roundHalfUp qMin = roundHalfUp qMax)) = true then
        some (roundHalfUp qMin) else none) = some c at hgate
    rw [hcond] at hgate
    simp only [↓reduceIte] at hgate
    have hc : roundHalfUp qMin = c := Option.some.inj hgate
    have h1 := Bool.and_eq_true_iff.mp hcond
    have h2 := Bool.and_eq_true_iff.mp h1.1
    have h3 := Bool.and_eq_true_iff.mp h2.1
    have hhaz : hazardCount = 0 := of_decide_eq_true h3.1
    have hwid : le (sub qMax qMin) maxWidth := (leDec_true_iff _ _).1 h2.2
    have hagree : roundHalfUp qMin = roundHalfUp qMax := of_decide_eq_true h1.2
    have hsum := quote_sum_interval_sound items hvalid
    have henc := quote_markup_tax_monotonic (mob := mob) hfactor hsum.1 hsum.2
    have hsqueeze : roundHalfUp qTrue = roundHalfUp qMin :=
      cent_rounding_squeeze henc.1 henc.2 hagree
    exact ⟨hhaz, hwid, henc.1, henc.2, hsqueeze.trans hc⟩

end FailClosedQuote


/-! ===========================================================================
    Section III: Exact Shoelace Signed Area, Orientation & Non-Overlap Additivity
    =========================================================================== -/

section ShoelaceGeometry

/-- Exact integer-coordinate 2D point (representing scaled rational coordinates
    after clearing a common positive denominator, matching C11 `__int128`). -/
structure Pt2 where
  x : Int
  y : Int
deriving DecidableEq

/-- Exact 2D wedge product `p x q = p.x * q.y - q.x * p.y`. -/
def wedge (p q : Pt2) : Int :=
  p.x * q.y - q.x * p.y

/-- Exact signed double-area orientation determinant `orient2d(a, b, c)`. -/
def orient2d (a b c : Pt2) : Int :=
  (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x)

/-- Exact planar translation `p + d` (e.g., UTM sheet coordinate offset). -/
def translatePt (d p : Pt2) : Pt2 :=
  ⟨p.x + d.x, p.y + d.y⟩

/-- Theorem 15 (Wedge Antisymmetry & Shared Interior Wall Cancellation):
    Reversing an edge negates its Shoelace contribution identically:
    `wedge p q = - wedge q p`, hence `wedge p q + wedge q p = 0`. -/
theorem wedge_antisym (p q : Pt2) : wedge p q = - wedge q p := by
  unfold wedge
  rw [Int.neg_sub]

theorem wedge_cancel (p q : Pt2) : wedge p q + wedge q p = 0 := by
  rw [wedge_antisym p q, Int.add_left_neg]

/-- Theorem 16 (`orient2d` Antisymmetry, Wedge Expansion, Cyclic & Translation Invariance):
    Exact geometric predicates are completely invariant under UTM translation
    and strictly antisymmetric under vertex swap. -/
theorem orient2d_antisym (a b c : Pt2) : orient2d a b c = - orient2d a c b := by
  unfold orient2d
  rw [Int.neg_sub, Int.mul_comm (c.x - a.x) (b.y - a.y), Int.mul_comm (c.y - a.y) (b.x - a.x)]

theorem orient2d_as_wedge_sum (a b c : Pt2) :
    orient2d a b c = wedge a b + wedge b c + wedge c a := by
  unfold orient2d wedge
  rw [Int.sub_mul, Int.mul_sub, Int.mul_sub, Int.sub_mul, Int.mul_sub, Int.mul_sub]
  rw [Int.mul_comm a.x a.y, Int.mul_comm b.y c.x, Int.mul_comm b.y a.x, Int.mul_comm a.y c.x]
  simp only [Int.sub_eq_add_neg, Int.neg_add, Int.neg_neg]
  calc b.x * c.y + -(b.x * a.y) + (-(a.x * c.y) + a.y * a.x) +
        (-(c.x * b.y) + a.x * b.y + (c.x * a.y + -(a.y * a.x)))
      = (a.x * b.y + -(b.x * a.y) + (b.x * c.y + -(c.x * b.y)) + (c.x * a.y + -(a.x * c.y))) +
        (a.y * a.x + -(a.y * a.x)) := by ac_rfl
    _ = (a.x * b.y + -(b.x * a.y) + (b.x * c.y + -(c.x * b.y)) + (c.x * a.y + -(a.x * c.y))) + 0 := by
        rw [Int.add_right_neg]
    _ = a.x * b.y + -(b.x * a.y) + (b.x * c.y + -(c.x * b.y)) + (c.x * a.y + -(a.x * c.y)) :=
        Int.add_zero _

theorem orient2d_cyclic (a b c : Pt2) : orient2d a b c = orient2d b c a := by
  rw [orient2d_as_wedge_sum, orient2d_as_wedge_sum]
  ac_rfl

theorem orient2d_translate (d a b c : Pt2) :
    orient2d (translatePt d a) (translatePt d b) (translatePt d c) = orient2d a b c := by
  unfold orient2d translatePt
  simp only
  rw [int_add_sub_add_right, int_add_sub_add_right, int_add_sub_add_right, int_add_sub_add_right]

/-- Exact translation expansion of a single edge's wedge product:
    `wedge (p + d) (q + d) = wedge p q + d.x * (q.y - p.y) - d.y * (q.x - p.x)`. -/
theorem wedge_translate (d p q : Pt2) :
    wedge (translatePt d p) (translatePt d q) =
      wedge p q + d.x * (q.y - p.y) - d.y * (q.x - p.x) := by
  unfold wedge translatePt
  simp only
  rw [Int.add_mul, Int.mul_add, Int.mul_add, Int.add_mul, Int.mul_add, Int.mul_add,
      Int.mul_sub, Int.mul_sub]
  have h2 : p.x * d.y = d.y * p.x := by ac_rfl
  have h3 : q.x * d.y = d.y * q.x := by ac_rfl
  rw [h2, h3]
  simp only [Int.sub_eq_add_neg, Int.neg_add, Int.neg_neg]
  calc p.x * q.y + d.y * p.x + (d.x * q.y + d.x * d.y) +
        (-(q.x * p.y) + -(d.y * q.x) + (-(d.x * p.y) + -(d.x * d.y)))
      = (p.x * q.y + -(q.x * p.y) + (d.x * q.y + -(d.x * p.y)) + (-(d.y * q.x) + d.y * p.x)) +
        (d.x * d.y + -(d.x * d.y)) := by ac_rfl
    _ = (p.x * q.y + -(q.x * p.y) + (d.x * q.y + -(d.x * p.y)) + (-(d.y * q.x) + d.y * p.x)) + 0 := by
        rw [Int.add_right_neg]
    _ = p.x * q.y + -(q.x * p.y) + (d.x * q.y + -(d.x * p.y)) + (-(d.y * q.x) + d.y * p.x) :=
        Int.add_zero _

/-- Shoelace sum along an open polygonal walk `p0 -> rest` (returning 0 when `rest = []`). -/
def chainShoelace : Pt2 → List Pt2 → Int
  | _, [] => 0
  | p0, p1 :: rest => wedge p0 p1 + chainShoelace p1 rest

/-- Last vertex of an open polygonal walk `p0 -> rest`. -/
def chainLast : Pt2 → List Pt2 → Pt2
  | p0, [] => p0
  | _, p1 :: rest => chainLast p1 rest

/-- Exact closed-polygon signed twice-area `2 * Area(P) = sum_i (x_i y_{i+1} - x_{i+1} y_i)`
    wrapping the last vertex back to the first vertex `p0`. -/
def closedShoelace : List Pt2 → Int
  | [] => 0
  | p0 :: rest => chainShoelace p0 (rest ++ [p0])

theorem chainShoelace_append (p0 : Pt2) (xs ys : List Pt2) :
    chainShoelace p0 (xs ++ ys) =
      chainShoelace p0 xs + chainShoelace (chainLast p0 xs) ys := by
  induction xs generalizing p0 with
  | nil =>
    simp [chainShoelace, chainLast]
  | cons x rest ih =>
    simp only [List.cons_append, chainShoelace, chainLast]
    rw [ih x, Int.add_assoc]

theorem chainLast_append (p0 : Pt2) (xs ys : List Pt2) :
    chainLast p0 (xs ++ ys) = chainLast (chainLast p0 xs) ys := by
  induction xs generalizing p0 with
  | nil => rfl
  | cons x rest ih => simp [chainLast, ih]

/-- Telescoping Shoelace translation lemma for any open walk:
    all interior translation cross-terms cancel, leaving only endpoints! -/
theorem chainShoelace_translate (d p0 : Pt2) (rest : List Pt2) :
    chainShoelace (translatePt d p0) (rest.map (translatePt d)) =
      chainShoelace p0 rest +
        d.x * ((chainLast p0 rest).y - p0.y) -
        d.y * ((chainLast p0 rest).x - p0.x) := by
  induction rest generalizing p0 with
  | nil =>
    simp [chainShoelace, chainLast]
  | cons p1 tail ih =>
    simp only [List.map_cons, chainShoelace, chainLast]
    rw [wedge_translate d p0 p1, ih p1]
    rw [Int.mul_sub, Int.mul_sub, Int.mul_sub, Int.mul_sub, Int.mul_sub, Int.mul_sub]
    simp only [Int.sub_eq_add_neg, Int.neg_add, Int.neg_neg]
    let e := chainLast p1 tail
    change wedge p0 p1 + (d.x * p1.y + -(d.x * p0.y)) + (-(d.y * p1.x) + d.y * p0.x) +
        (chainShoelace p1 tail + (d.x * e.y + -(d.x * p1.y)) + (-(d.y * e.x) + d.y * p1.x)) =
      wedge p0 p1 + chainShoelace p1 tail + (d.x * e.y + -(d.x * p0.y)) + (-(d.y * e.x) + d.y * p0.x)
    calc wedge p0 p1 + (d.x * p1.y + -(d.x * p0.y)) + (-(d.y * p1.x) + d.y * p0.x) +
          (chainShoelace p1 tail + (d.x * e.y + -(d.x * p1.y)) + (-(d.y * e.x) + d.y * p1.x))
        = (wedge p0 p1 + chainShoelace p1 tail + (d.x * e.y + -(d.x * p0.y)) + (-(d.y * e.x) + d.y * p0.x)) +
          ((d.x * p1.y + -(d.x * p1.y)) + (d.y * p1.x + -(d.y * p1.x))) := by ac_rfl
      _ = (wedge p0 p1 + chainShoelace p1 tail + (d.x * e.y + -(d.x * p0.y)) + (-(d.y * e.x) + d.y * p0.x)) + (0 + 0) := by
          rw [Int.add_right_neg, Int.add_right_neg]
      _ = wedge p0 p1 + chainShoelace p1 tail + (d.x * e.y + -(d.x * p0.y)) + (-(d.y * e.x) + d.y * p0.x) := by
          rw [Int.add_zero, Int.add_zero]

/-- Theorem 17 (Exact Closed-Polygon Shoelace Translation Invariance):
    For EVERY polygon `pts : List Pt2` and EVERY planar shift `d : Pt2` (e.g.,
    UTM coordinates `(5e8, 4e8)`), `2 * Area(pts + d) = 2 * Area(pts)` identically! -/
theorem closedShoelace_translate (d : Pt2) (pts : List Pt2) :
    closedShoelace (pts.map (translatePt d)) = closedShoelace pts := by
  cases pts with
  | nil => rfl
  | cons p0 rest =>
    simp only [List.map_cons, closedShoelace]
    have hmap : rest.map (translatePt d) ++ [translatePt d p0] =
        (rest ++ [p0]).map (translatePt d) := by
      simp [List.map_append]
    rw [hmap, chainShoelace_translate d p0 (rest ++ [p0])]
    have hlast : chainLast p0 (rest ++ [p0]) = p0 := by
      rw [chainLast_append]
      rfl
    rw [hlast, Int.sub_self, Int.sub_self, Int.mul_zero, Int.mul_zero, Int.add_zero, Int.sub_zero]

/-- Reversing an open polygonal walk negates its Shoelace sum identically. -/
theorem chainShoelace_reverse (p0 : Pt2) (rest : List Pt2) :
    chainShoelace (chainLast p0 rest) (rest.reverse.tail ++ [p0]) =
      if rest = [] then 0 else - chainShoelace p0 rest := by
  induction rest generalizing p0 with
  | nil =>
    simp [chainShoelace, chainLast, wedge]
  | cons p1 tail ih =>
    cases tail with
    | nil =>
      simp only [List.reverse_cons, List.reverse_nil, List.nil_append, List.tail_cons,
        chainShoelace, chainLast, List.cons_ne_nil, ↓reduceIte, Int.add_zero]
      exact wedge_antisym p1 p0
    | cons p2 more =>
      have hne : p2 :: more ≠ [] := List.cons_ne_nil _ _
      have hne_outer : p1 :: p2 :: more ≠ [] := List.cons_ne_nil _ _
      simp only [hne_outer, ↓reduceIte, chainShoelace, chainLast]
      have hih := ih p1
      simp only [hne, ↓reduceIte] at hih
      have hrev_cons : (p1 :: p2 :: more).reverse = (p2 :: more).reverse ++ [p1] := by
        simp [List.reverse_cons]
      have htail_nonempty : (p2 :: more).reverse ≠ [] := by
        intro h
        have hlen : (p2 :: more).reverse.length = 0 := by rw [h]; rfl
        rw [List.length_reverse] at hlen
        exact Nat.noConfusion hlen
      have hrev_tail : ((p2 :: more).reverse ++ [p1]).tail = (p2 :: more).reverse.tail ++ [p1] := by
        cases hrv : (p2 :: more).reverse with
        | nil => exact absurd hrv htail_nonempty
        | cons h t => rfl
      rw [hrev_cons, hrev_tail]
      rw [chainShoelace_append (chainLast p2 more) ((p2 :: more).reverse.tail ++ [p1]) [p0]]
      have hlast_mid : chainLast (chainLast p2 more) ((p2 :: more).reverse.tail ++ [p1]) = p1 := by
        rw [chainLast_append]
        rfl
      rw [hlast_mid]
      have hstep : chainShoelace p1 [p0] = - wedge p0 p1 := by
        simp only [chainShoelace, Int.add_zero]
        exact wedge_antisym p1 p0
      change chainShoelace (chainLast p1 (p2 :: more)) ((p2 :: more).reverse.tail ++ [p1]) +
          chainShoelace p1 [p0] = -(wedge p0 p1 + chainShoelace p1 (p2 :: more))
      rw [hih, hstep, Int.neg_add, Int.add_comm]

/-- Theorem 18 (Exact Orientation Reversal Negation):
    Reversing the vertex winding order of ANY closed polygon negates its exact
    Shoelace twice-area (`closedShoelace pts.reverse = - closedShoelace pts`). -/
theorem closedShoelace_reverse (pts : List Pt2) :
    closedShoelace pts.reverse = - closedShoelace pts := by
  cases pts with
  | nil => simp [closedShoelace]
  | cons p0 rest =>
    cases rest with
    | nil =>
      simp [closedShoelace, chainShoelace, wedge]
    | cons p1 tail =>
      have hne : p1 :: tail ≠ [] := List.cons_ne_nil _ _
      have hrev_eq : (p0 :: p1 :: tail).reverse =
          chainLast p0 (p1 :: tail) :: ((p1 :: tail).reverse.tail ++ [p0]) := by
        have h1 : (p0 :: p1 :: tail).reverse = (p1 :: tail).reverse ++ [p0] := by
          simp [List.reverse_cons]
        have hhead : ∀ (a : Pt2) (bs : List Pt2), bs ≠ [] →
            bs.reverse = chainLast a bs :: bs.reverse.tail := by
          intro a bs
          induction bs generalizing a with
          | nil => intro h; exact absurd rfl h
          | cons b rest2 ih2 =>
            intro _
            cases rest2 with
            | nil => simp [chainLast]
            | cons c rest3 =>
              have hne2 : c :: rest3 ≠ [] := List.cons_ne_nil _ _
              have hsub := ih2 b hne2
              have hrc : (b :: c :: rest3).reverse = (c :: rest3).reverse ++ [b] := by
                simp [List.reverse_cons]
              rw [hrc, hsub]
              rfl
        rw [h1, hhead p0 (p1 :: tail) hne]
        rfl
      rw [hrev_eq]
      simp only [closedShoelace]
      rw [chainShoelace_append (chainLast p0 (p1 :: tail)) ((p1 :: tail).reverse.tail ++ [p0]) [chainLast p0 (p1 :: tail)]]
      have hih := chainShoelace_reverse p0 (p1 :: tail)
      simp only [hne, ↓reduceIte] at hih
      have hlast_end :
          chainLast (chainLast p0 (p1 :: tail)) ((p1 :: tail).reverse.tail ++ [p0]) = p0 := by
        rw [chainLast_append]
        rfl
      rw [hlast_end, hih]
      have hwrap_orig :
          chainShoelace p0 ((p1 :: tail) ++ [p0]) =
            chainShoelace p0 (p1 :: tail) + wedge (chainLast p0 (p1 :: tail)) p0 := by
        rw [chainShoelace_append]
        simp [chainShoelace]
      have hwrap_rev :
          chainShoelace p0 [chainLast p0 (p1 :: tail)] =
            - wedge (chainLast p0 (p1 :: tail)) p0 := by
        simp only [chainShoelace, Int.add_zero]
        exact wedge_antisym p0 (chainLast p0 (p1 :: tail))
      rw [hwrap_orig, hwrap_rev, Int.neg_add]

/-- Theorem 19 (Shared-Wall Non-Overlap Partition Additivity):
    Two adjacent non-overlapping rooms `P1 = [a] ++ path1 ++ [b]` and
    `P2 = [b] ++ path2 ++ [a]` meeting along the shared directed wall `b -> a`
    (traversed oppositely as `a -> b` in `P2`) have exact Shoelace sum equal to
    the exact Shoelace area of their union perimeter `P_union = [a] ++ path1 ++ [b] ++ path2`!
    The shared interior wall cancels identically via `wedge b a + wedge a b = 0`. -/
theorem shared_edge_partition_additivity (a b : Pt2) (path1 path2 : List Pt2) :
    closedShoelace (a :: (path1 ++ [b])) + closedShoelace (b :: (path2 ++ [a])) =
      closedShoelace (a :: (path1 ++ (b :: path2))) := by
  simp only [closedShoelace]
  have hp1 :
      chainShoelace a ((path1 ++ [b]) ++ [a]) =
        chainShoelace a (path1 ++ [b]) + wedge b a := by
    rw [chainShoelace_append a (path1 ++ [b]) [a]]
    have hl : chainLast a (path1 ++ [b]) = b := by rw [chainLast_append]; rfl
    rw [hl]
    simp [chainShoelace]
  have hp2 :
      chainShoelace b ((path2 ++ [a]) ++ [b]) =
        chainShoelace b (path2 ++ [a]) + wedge a b := by
    rw [chainShoelace_append b (path2 ++ [a]) [b]]
    have hl : chainLast b (path2 ++ [a]) = a := by rw [chainLast_append]; rfl
    rw [hl]
    simp [chainShoelace]
  have hunion_list :
      (path1 ++ (b :: path2)) ++ [a] = (path1 ++ [b]) ++ (path2 ++ [a]) := by
    simp [List.append_assoc]
  rw [hp1, hp2, hunion_list, chainShoelace_append a (path1 ++ [b]) (path2 ++ [a])]
  have hl : chainLast a (path1 ++ [b]) = b := by rw [chainLast_append]; rfl
  rw [hl]
  calc chainShoelace a (path1 ++ [b]) + wedge b a + (chainShoelace b (path2 ++ [a]) + wedge a b)
      = (chainShoelace a (path1 ++ [b]) + chainShoelace b (path2 ++ [a])) + (wedge b a + wedge a b) := by ac_rfl
    _ = (chainShoelace a (path1 ++ [b]) + chainShoelace b (path2 ++ [a])) + 0 := by rw [wedge_cancel b a]
    _ = chainShoelace a (path1 ++ [b]) + chainShoelace b (path2 ++ [a]) := Int.add_zero _

/-- Total signed twice-area over a list of disjoint takeoff polygons. -/
def totalTwiceArea : List (List Pt2) → Int
  | [] => 0
  | p :: ps => closedShoelace p + totalTwiceArea ps

/-- Theorem 20 (Multi-Room Takeoff Additivity & Whole-Sheet UTM Translation Invariance):
    Total takeoff area across disjoint room sets is strictly additive under
    concatenation and invariant under simultaneous sheet translation by any `d`. -/
theorem totalTwiceArea_append (xs ys : List (List Pt2)) :
    totalTwiceArea (xs ++ ys) = totalTwiceArea xs + totalTwiceArea ys := by
  induction xs with
  | nil => simp [totalTwiceArea]
  | cons p rest ih =>
    simp only [List.cons_append, totalTwiceArea]
    rw [ih, Int.add_assoc]

theorem totalTwiceArea_translate (d : Pt2) (rooms : List (List Pt2)) :
    totalTwiceArea (rooms.map (fun p => p.map (translatePt d))) = totalTwiceArea rooms := by
  induction rooms with
  | nil => rfl
  | cons p rest ih =>
    simp only [List.map_cons, totalTwiceArea]
    rw [closedShoelace_translate d p, ih]

end ShoelaceGeometry

end BlueprintKantorovichCerts
