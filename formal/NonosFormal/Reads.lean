/-
  Reads cover the tensor.

  The engine reads a range of the model file in pieces, several at a time, and
  each piece as whole blocks of the disk around it. This models the loops in
  the engine's src/llama-moe-cache.cpp (`o = 0; o < total; o += piece`, each of
  `min(piece, total - o)` bytes) and the rounding in `moe_fast_read_one`.
-/
namespace Nonos.Reads

/-- How many pieces the loop makes. -/
def count (piece total : Nat) : Nat := (total + piece - 1) / piece

/-- The piece number `k`: where it starts in the range and how long it is. -/
def pieceAt (piece total k : Nat) : Nat × Nat := (k * piece, min piece (total - k * piece))

def pieces (piece total : Nat) : List (Nat × Nat) := (List.range (count piece total)).map (pieceAt piece total)

theorem lt_count {piece total k : Nat} (hp : 0 < piece) : k < count piece total ↔ k * piece < total := by
  unfold count
  rw [Nat.lt_iff_add_one_le, Nat.le_div_iff_mul_le hp, Nat.add_mul]
  omega

/-- Every piece has at least one byte and ends inside the range. -/
theorem piece_inside {piece total k : Nat} (hp : 0 < piece) (hk : k < count piece total) :
    0 < (pieceAt piece total k).2 ∧ (pieceAt piece total k).1 + (pieceAt piece total k).2 ≤ total := by
  have := (lt_count hp).mp hk
  simp only [pieceAt]; omega

/-- NO GAP. Every byte of the range is in one of the pieces. -/
theorem no_gap {piece total i : Nat} (hp : 0 < piece) (hi : i < total) :
    ∃ k, k < count piece total ∧ (pieceAt piece total k).1 ≤ i ∧ i < (pieceAt piece total k).1 + (pieceAt piece total k).2 := by
  have h1 : i / piece * piece ≤ i := Nat.div_mul_le_self i piece
  have h2 : i < (i / piece + 1) * piece := Nat.lt_mul_of_div_lt (Nat.lt_succ_self _) hp
  rw [Nat.add_mul] at h2
  refine ⟨i / piece, (lt_count hp).mpr (by omega), h1, ?_⟩
  simp only [pieceAt]; omega

/-- NO OVERLAP. A piece ends before the next ones begin, so no byte is written by two reads. -/
theorem no_overlap {piece total j k : Nat} (h : j < k) :
    (pieceAt piece total j).1 + (pieceAt piece total j).2 ≤ (pieceAt piece total k).1 := by
  have := Nat.mul_le_mul_right piece (Nat.succ_le_of_lt h)
  rw [Nat.succ_mul] at this
  simp only [pieceAt]; omega

/-- INSIDE THE FILE. When the range lies in the file, so does every piece. -/
theorem inside_the_file {piece total k start file : Nat} (hp : 0 < piece) (hk : k < count piece total)
    (hf : start + total ≤ file) : start + (pieceAt piece total k).1 + (pieceAt piece total k).2 ≤ file := by
  have := piece_inside hp hk
  omega

/-- What is asked of the disk for the bytes `off` to `off + n`: whole blocks, from the block `off` is in. -/
def blocks (align off n : Nat) : Nat × Nat := (off - off % align, (off % align + n + align - 1) / align * align)

/-- The blocks begin and end where a block does, hold all bytes of the piece, and are less than two blocks longer. -/
theorem blocks_cover {align off n : Nat} (ha : 0 < align) :
    (blocks align off n).1 % align = 0 ∧ (blocks align off n).2 % align = 0 ∧ (blocks align off n).1 ≤ off ∧
      off + n ≤ (blocks align off n).1 + (blocks align off n).2 ∧ (blocks align off n).2 < n + 2 * align := by
  have hm : off % align < align := Nat.mod_lt _ ha
  have hle : off % align ≤ off := Nat.mod_le _ _
  have d : align * (off / align) + off % align = off := Nat.div_add_mod _ _
  have e : off - off % align = align * (off / align) := by omega
  have l : (off % align + n + align - 1) / align * align ≤ off % align + n + align - 1 := Nat.div_mul_le_self _ _
  have u : off % align + n + align - 1 < ((off % align + n + align - 1) / align + 1) * align :=
    Nat.lt_mul_of_div_lt (Nat.lt_succ_self _) ha
  rw [Nat.add_mul] at u
  refine ⟨by simp [blocks, e], by simp [blocks], by simp only [blocks]; omega, by simp only [blocks]; omega, by simp only [blocks]; omega⟩

end Nonos.Reads
