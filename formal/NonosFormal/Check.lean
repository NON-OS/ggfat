/-
  Axiom audit. `lake build` fails if any main theorem depends on an axiom
  other than the three in Lean core (propext, Quot.sound, Classical.choice),
  so a `sorry` (which shows up as the axiom sorryAx) or a `native_decide`
  (Lean.ofReduceBool) anywhere below them breaks the build.
-/
import Lean
import NonosFormal.Path
import NonosFormal.Approval
import NonosFormal.Network
import NonosFormal.GuessRun
import NonosFormal.Split
import NonosFormal.Reads
import NonosFormal.Budget
import NonosFormal.Slots
import NonosFormal.Saved
import NonosFormal.Repo
import NonosFormal.Job
import NonosFormal.FitKeeps
import NonosFormal.FitNewest
import NonosFormal.Limits

open Lean Elab Command

elab "#assert_core_axioms " id:ident : command => do
  let n ← liftCoreM <| realizeGlobalConstNoOverloadWithInfo id
  let axs ← liftCoreM <| collectAxioms n
  let core := [``propext, ``Quot.sound, ``Classical.choice]
  for a in axs do
    unless core.contains a do
      throwError m!"{n} depends on the non-core axiom {a}"

open Nonos.Path Nonos.Approval Nonos.Network

-- Paths
#assert_core_axioms Nonos.Path.pathAllowed_spec
#assert_core_axioms Nonos.Path.allowed_inside_root
#assert_core_axioms Nonos.Path.allowed_not_protected_folded
#assert_core_axioms Nonos.Path.allowed_file_name_not_secret
#assert_core_axioms Nonos.Path.dotdot_relative_allowed_prefix
#assert_core_axioms Nonos.Path.allowed_inside_home
#assert_core_axioms Nonos.Path.root_apart_from_protected
#assert_core_axioms Nonos.Path.allowed_not_protected
#assert_core_axioms Nonos.Path.allowed_not_secret
#assert_core_axioms Nonos.Path.dotdot_cannot_escape
#assert_core_axioms Nonos.Path.dotdot_climbs_only_through_ancestors
#assert_core_axioms Nonos.Path.no_dotdot_stays_inside
#assert_core_axioms Nonos.Path.climb_bounded
#assert_core_axioms Nonos.Path.normalize_normalized
#assert_core_axioms Nonos.Path.normalize_idem
#assert_core_axioms Nonos.Path.string_prefix_trick
#assert_core_axioms Nonos.Path.string_prefix_trick_refused
#assert_core_axioms Nonos.Path.real_child_accepted
-- Approval and taint
#assert_core_axioms Nonos.Approval.taint_monotone
#assert_core_axioms Nonos.Approval.web_fetch_taints
#assert_core_axioms Nonos.Approval.taint_monotone_index
#assert_core_axioms Nonos.Approval.tainted_mutating_needs_approval
#assert_core_axioms Nonos.Approval.after_taint_mutating_needs_approval
#assert_core_axioms Nonos.Approval.tainted_start_forces_approval
#assert_core_axioms Nonos.Approval.tainted_prefix_forces_approval
#assert_core_axioms Nonos.Approval.manual_mode_needs_approval
#assert_core_axioms Nonos.Approval.readonly_never_needs_approval
#assert_core_axioms Nonos.Approval.auto_untainted_no_approval
#assert_core_axioms Nonos.Approval.auto_web_fetch_no_approval
-- Network
#assert_core_axioms Nonos.Network.off_empty
#assert_core_axioms Nonos.Network.off_denies_all
#assert_core_axioms Nonos.Network.tor_singleton
#assert_core_axioms Nonos.Network.tor_allows_iff
#assert_core_axioms Nonos.Network.allowed_is_loopback
#assert_core_axioms Nonos.Network.non_loopback_never_allowed
#assert_core_axioms Nonos.Network.tor_only_9050
-- Guessing
#assert_core_axioms Nonos.Guess.accept_is_greedy
#assert_core_axioms Nonos.Guess.accept_progress
#assert_core_axioms Nonos.Guess.accept_length_le
#assert_core_axioms Nonos.Guess.accept_stops_at_end
#assert_core_axioms Nonos.Guess.replay_is_greedy
#assert_core_axioms Nonos.Guess.run_is_greedy
#assert_core_axioms Nonos.Guess.guessing_keeps_the_answer
#assert_core_axioms Nonos.Guess.answer_can_change_without_the_assumption
-- The expert cache
#assert_core_axioms Nonos.Cache.start_good
#assert_core_axioms Nonos.Cache.fill_good
#assert_core_axioms Nonos.Cache.picks_are_there
#assert_core_axioms Nonos.Cache.slots_differ
#assert_core_axioms Nonos.Cache.a_slot_is_free
#assert_core_axioms Nonos.Cache.fill_old
#assert_core_axioms Nonos.Cache.pass_a_reads_right
#assert_core_axioms Nonos.Cache.all_reads_done
#assert_core_axioms Nonos.Cache.split_is_exactly_once
#assert_core_axioms Nonos.Cache.split_sum
-- Reads
#assert_core_axioms Nonos.Reads.piece_inside
#assert_core_axioms Nonos.Reads.no_gap
#assert_core_axioms Nonos.Reads.no_overlap
#assert_core_axioms Nonos.Reads.inside_the_file
#assert_core_axioms Nonos.Reads.blocks_cover
-- Budget, Slots
#assert_core_axioms Nonos.Budget.never_over
#assert_core_axioms Nonos.Budget.nothing_on_top
#assert_core_axioms Nonos.Budget.comes_back
#assert_core_axioms Nonos.Budget.cache_stays
#assert_core_axioms Nonos.Budget.long_prompt_has_room
#assert_core_axioms Nonos.Slots.slots_fit
#assert_core_axioms Nonos.Slots.groups_fit
#assert_core_axioms Nonos.Slots.devices_fit
-- Saved
#assert_core_axioms Nonos.Saved.description_is_true
#assert_core_axioms Nonos.Saved.used_fits
#assert_core_axioms Nonos.Saved.used_on_the_same
#assert_core_axioms Nonos.Saved.order_matters
#assert_core_axioms Nonos.Saved.nothing_stale
-- Fit
#assert_core_axioms Nonos.Fit.start_stays
#assert_core_axioms Nonos.Fit.user_stays
#assert_core_axioms Nonos.Fit.newest_stays
-- Repo
#assert_core_axioms Nonos.Repo.writes_inside
#assert_core_axioms Nonos.Repo.written_is_allowed
-- Job
#assert_core_axioms Nonos.Job.same_log
#assert_core_axioms Nonos.Job.not_longer
-- Limits
#assert_core_axioms Nonos.Limits.never_faster
#assert_core_axioms Nonos.Limits.passes_limit
#assert_core_axioms Nonos.Limits.guesses_limit

-- The plain listing, for a reader who wants to see it.
#print axioms Nonos.Path.allowed_inside_root
#print axioms Nonos.Path.allowed_not_protected
#print axioms Nonos.Path.dotdot_cannot_escape
#print axioms Nonos.Path.string_prefix_trick_refused
#print axioms Nonos.Approval.after_taint_mutating_needs_approval
#print axioms Nonos.Approval.manual_mode_needs_approval
#print axioms Nonos.Approval.taint_monotone_index
#print axioms Nonos.Approval.readonly_never_needs_approval
#print axioms Nonos.Network.tor_allows_iff
#print axioms Nonos.Network.allowed_is_loopback
#print axioms Nonos.Guess.guessing_keeps_the_answer
#print axioms Nonos.Cache.picks_are_there
#print axioms Nonos.Cache.split_is_exactly_once
#print axioms Nonos.Reads.no_gap
#print axioms Nonos.Budget.never_over
#print axioms Nonos.Saved.used_fits
#print axioms Nonos.Fit.newest_stays
#print axioms Nonos.Repo.writes_inside
#print axioms Nonos.Limits.guesses_limit
