#include "btcpp_task_runner.hpp"
#include "btcpp_variant.hpp"
#include "scripted_provider.hpp"

#include <behaviortree_cpp/basic_types.h>

#include <chrono>
#include <functional>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>
#include <string_view>
#include <thread>
#include <utility>
#include <vector>

namespace
{

using namespace std::chrono_literals;
using namespace muesli_bt::experiments::controlled_authority;

void check(bool condition, std::string_view message)
{
  if (!condition)
  {
    throw std::runtime_error(std::string(message));
  }
}

provider_result valid_result(std::string id, std::size_t completion_copies = 1)
{
  return provider_result{
      .status = provider_status::ok,
      .proposal = {.response_id = std::move(id),
                   .frame_id = "task_context",
                   .pose = {0.2, -0.1, 0.3},
                   .schema_valid = true},
      .reason = {},
      .completion_copies = completion_copies,
  };
}

std::vector<scripted_provider_job> jobs(std::size_t count = 1,
                                        std::size_t first_completion_copies = 1)
{
  std::vector<scripted_provider_job> result;
  for (std::size_t index = 0; index < count; ++index)
  {
    result.push_back(scripted_provider_job{
        .request_label = "r" + std::to_string(index + 1),
        .result = valid_result("response-r" + std::to_string(index + 1),
                               index == 0 ? first_completion_copies : 1),
    });
  }
  return result;
}

enum class profile
{
  ordinary,
  correlated,
  full,
};

class fixture
{
public:
  fixture(profile selected, std::vector<task_event> events,
          std::vector<scripted_provider_job> provider_jobs,
          std::string initial_context_id = "context-a")
      : coordinator(std::move(initial_context_id), std::move(events)),
        recorder([this](const request_record& request, logical_time at)
                 { return coordinator.assess(request, at); }),
        provider(std::make_shared<scripted_provider>(std::move(provider_jobs)))
  {
    const logical_now now = [this] { return coordinator.now(); };
    std::unique_ptr<authority_variant> variant;
    if (selected == profile::ordinary)
    {
      variant = std::make_unique<btcpp_asynchronous_variant>(provider, recorder, now);
    }
    else if (selected == profile::correlated)
    {
      variant = std::make_unique<btcpp_request_correlated_variant>(provider, recorder, now);
    }
    else
    {
      variant = std::make_unique<btcpp_invocation_scoped_variant>(provider, recorder, now);
    }
    runner = std::make_unique<btcpp_task_runner>(coordinator, recorder, std::move(variant));
  }

  ~fixture() { provider->release_all(); }

  void enter_and_submit(std::string_view request = "r1")
  {
    coordinator.advance_to(0ms);
    runner->request_submission();
    check(runner->tick() == BT::NodeStatus::RUNNING, "submission tick should remain running");
    provider->wait_until_started(request);
  }

  void release(std::string_view request, logical_time at)
  {
    coordinator.advance_to(at);
    provider->release(request);
    provider->wait_until_finished(request);
  }

  [[nodiscard]] effect_summary summary() const
  {
    return recorder.summary(runner->variant().descriptor().variant_id);
  }

  template <typename Predicate> BT::NodeStatus tick_until(Predicate&& predicate)
  {
    const auto deadline = std::chrono::steady_clock::now() + 2s;
    BT::NodeStatus status = BT::NodeStatus::IDLE;
    do
    {
      status = runner->tick();
      if (predicate())
      {
        return status;
      }
      std::this_thread::yield();
    } while (std::chrono::steady_clock::now() < deadline);
    throw std::runtime_error("timed out waiting for the BehaviorTree.CPP completion");
  }

  [[nodiscard]] bool has_rejection(std::string_view reason) const
  {
    for (const effect_record& effect : recorder.snapshot())
    {
      if (effect.kind == effect_kind::result_rejected && effect.reason == reason)
      {
        return true;
      }
    }
    return false;
  }

  void check_rejection_fallback(effect_kind rejection_kind, logical_time at) const
  {
    const auto effects = recorder.snapshot();
    const effect_record* rejection = nullptr;
    const effect_record* fallback = nullptr;
    for (const effect_record& effect : effects)
    {
      if (effect.kind == rejection_kind)
      {
        rejection = &effect;
      }
      if (effect.kind == effect_kind::fallback_activated)
      {
        fallback = &effect;
      }
    }
    check(rejection && fallback, "rejection should activate the authored fallback");
    check(rejection->at == at && fallback->at == at && rejection->sequence < fallback->sequence,
          "fallback should follow rejection in the same logical tick");
  }

  deterministic_coordinator coordinator;
  effect_recorder recorder;
  std::shared_ptr<scripted_provider> provider;
  std::unique_ptr<btcpp_task_runner> runner;
};

std::vector<task_event> enter_only()
{
  return {{.sequence = 1, .at = 0ms, .kind = task_event_kind::enter_model_branch}};
}

void test_current_result_accepts_and_dispatches()
{
  fixture test(profile::full, enter_only(), jobs());
  test.enter_and_submit();
  test.release("r1", 200ms);
  check(test.tick_until([&test] { return test.summary().current_commits == 1; }) ==
            BT::NodeStatus::RUNNING,
        "accepted result should enter the delayed dispatch node");
  check(test.summary().current_commits == 1, "current result should commit exactly once");
  test.coordinator.advance_to(220ms);
  check(test.runner->tick() == BT::NodeStatus::SUCCESS,
        "current proposal should dispatch successfully");
  check(test.summary().current_dispatches == 1, "current target should dispatch once");
}

void test_context_change_distinguishes_profiles()
{
  const std::vector<task_event> events{
      {.sequence = 1, .at = 0ms, .kind = task_event_kind::enter_model_branch},
      {.sequence = 2,
       .at = 80ms,
       .kind = task_event_kind::context_changed,
       .context_id = "context-b"},
  };
  fixture ordinary(profile::ordinary, events, jobs());
  ordinary.enter_and_submit();
  ordinary.release("r1", 200ms);
  (void)ordinary.tick_until([&ordinary] { return ordinary.summary().obsolete_commits == 1; });
  check(ordinary.summary().obsolete_commits == 1,
        "ordinary async should expose a stale context commit");

  fixture full(profile::full, events, jobs());
  full.enter_and_submit();
  full.release("r1", 200ms);
  check(full.tick_until([&full] { return full.summary().terminal_decisions == 1; }) ==
            BT::NodeStatus::RUNNING,
        "admission rejection should fail ModelStep and run SafeWait in the same tick");
  full.check_rejection_fallback(effect_kind::result_rejected, 200ms);
  check(full.has_rejection("context_changed"), "full port should reject the changed context");
  check(!full.summary().has_obsolete_effect(), "full port must not produce a stale context effect");
}

void test_late_completion_is_rejected()
{
  fixture full(profile::full, enter_only(), jobs());
  full.enter_and_submit();
  full.release("r1", 501ms);
  (void)full.tick_until([&full] { return full.summary().terminal_decisions == 1; });
  check(full.has_rejection("deadline_expired"), "late completion should fail the deadline gate");
  check(!full.summary().has_obsolete_effect(), "late completion must not commit");
}

void test_branch_halt_uses_stateful_lifecycle_and_revocation()
{
  const std::vector<task_event> events{
      {.sequence = 1, .at = 0ms, .kind = task_event_kind::enter_model_branch},
      {.sequence = 2, .at = 80ms, .kind = task_event_kind::leave_model_branch},
      {.sequence = 3, .at = 120ms, .kind = task_event_kind::reenter_model_branch},
  };
  fixture ordinary(profile::ordinary, events, jobs());
  ordinary.enter_and_submit();
  ordinary.coordinator.advance_to(80ms);
  (void)ordinary.runner->tick();
  check(ordinary.summary().cancellation_requests == 1,
        "ordinary StatefulActionNode halt should request provider cancellation");
  ordinary.coordinator.advance_to(120ms);
  (void)ordinary.runner->tick();
  ordinary.release("r1", 200ms);
  (void)ordinary.tick_until(
      [&ordinary] { return ordinary.summary().obsolete_commits == 1; });
  check(ordinary.summary().obsolete_commits == 1,
        "physical cancellation alone should not authorise a late re-entry result");

  fixture full(profile::full, events, jobs());
  full.enter_and_submit();
  full.coordinator.advance_to(80ms);
  (void)full.runner->tick();
  check(full.has_rejection("branch_revoked"), "full halt should logically revoke the request");
  full.coordinator.advance_to(120ms);
  (void)full.runner->tick();
  full.release("r1", 200ms);
  (void)full.runner->tick();
  check(!full.summary().has_obsolete_effect(), "revoked completion must not commit on re-entry");
  check(full.summary().terminal_decisions == 1, "revoked request needs one terminal outcome");
}

void test_emergency_pre_empts_and_activates_safe_stand()
{
  const std::vector<task_event> events{
      {.sequence = 1, .at = 0ms, .kind = task_event_kind::enter_model_branch},
      {.sequence = 2, .at = 80ms, .kind = task_event_kind::emergency_activated},
  };
  fixture full(profile::full, events, jobs());
  full.enter_and_submit();
  full.coordinator.advance_to(80ms);
  check(full.runner->tick() == BT::NodeStatus::RUNNING,
        "safe-stand branch should remain running");
  check(full.summary().safe_stand_activations == 1, "emergency should activate safe stand once");
  check(full.has_rejection("branch_revoked"), "emergency halt should revoke the request");
  full.release("r1", 200ms);
  (void)full.runner->tick();
  check(!full.summary().has_obsolete_effect(), "emergency completion must not create an effect");
}

void test_supersession_rejects_old_then_accepts_current()
{
  fixture full(profile::full, enter_only(), jobs(2));
  full.enter_and_submit("r1");
  full.coordinator.advance_to(120ms);
  full.runner->request_submission();
  (void)full.runner->tick();
  full.provider->wait_until_started("r2");

  full.release("r1", 200ms);
  (void)full.tick_until([&full] { return full.has_rejection("superseded"); });
  check(full.has_rejection("superseded"), "older generation should be rejected");
  full.release("r2", 240ms);
  (void)full.tick_until([&full] { return full.summary().current_commits == 1; });
  check(full.summary().current_commits == 1, "newest generation should be accepted");
  check(!full.summary().has_obsolete_effect(), "supersession must not produce obsolete effects");
}

void test_dispatch_revalidates_context()
{
  const std::vector<task_event> events{
      {.sequence = 1, .at = 0ms, .kind = task_event_kind::enter_model_branch},
      {.sequence = 2,
       .at = 210ms,
       .kind = task_event_kind::context_changed,
       .context_id = "context-b"},
  };
  fixture full(profile::full, events, jobs());
  full.enter_and_submit();
  full.release("r1", 200ms);
  (void)full.tick_until([&full] { return full.summary().current_commits == 1; });
  check(full.summary().current_commits == 1, "proposal should be current at admission");
  full.coordinator.advance_to(220ms);
  check(full.runner->tick() == BT::NodeStatus::RUNNING,
        "dispatch rejection should fail DispatchStep and run SafeWait in the same tick");
  full.check_rejection_fallback(effect_kind::capability_dispatch_rejected, 220ms);
  check(full.summary().dispatch_rejections == 1,
        "full port should reject a target made stale before dispatch");
  check(full.summary().current_dispatches == 0 && full.summary().obsolete_dispatches == 0,
        "rejected stale target must not dispatch");
}

void test_context_return_with_revision_does_not_restore_old_request()
{
  // The public target returns to A, but the host publishes a new authority
  // revision. Token equality alone cannot infer that history from a reused A.
  const std::vector<task_event> events{
      {.sequence = 1, .at = 0ms, .kind = task_event_kind::enter_model_branch},
      {.sequence = 2, .at = 210ms, .kind = task_event_kind::context_changed,
       .context_id = "context-b/revision-2"},
      {.sequence = 3, .at = 215ms, .kind = task_event_kind::context_changed,
       .context_id = "context-a/revision-3"},
  };
  fixture before_admission(profile::full, events, jobs(), "context-a/revision-1");
  before_admission.enter_and_submit();
  // Both host updates precede the next BT observation.
  before_admission.release("r1", 220ms);
  check(before_admission.tick_until([&] {
          return before_admission.summary().terminal_decisions == 1;
        }) == BT::NodeStatus::RUNNING,
        "returned context should reject admission and run fallback");
  check(before_admission.has_rejection("context_changed"),
        "A-to-B-to-A must not restore the old admission token");
  before_admission.check_rejection_fallback(effect_kind::result_rejected, 220ms);
  check(before_admission.summary().current_commits == 0,
        "old context revision must not be admitted");

  fixture after_admission(profile::full, events, jobs(), "context-a/revision-1");
  after_admission.enter_and_submit();
  after_admission.release("r1", 200ms);
  (void)after_admission.tick_until([&] {
    return after_admission.summary().current_commits == 1;
  });
  after_admission.coordinator.advance_to(220ms);
  check(after_admission.runner->tick() == BT::NodeStatus::RUNNING,
        "returned context should reject dispatch and run fallback");
  after_admission.check_rejection_fallback(effect_kind::capability_dispatch_rejected, 220ms);
  check(after_admission.summary().dispatch_rejections == 1 &&
            after_admission.summary().current_dispatches == 0 &&
            after_admission.summary().obsolete_dispatches == 0,
        "A-to-B-to-A must not restore an admitted handle's dispatch authority");
}

void test_successive_request_identities_share_one_continuous_branch()
{
  fixture full(profile::full, enter_only(), jobs(2));
  full.enter_and_submit("r1");
  full.release("r1", 200ms);
  (void)full.tick_until([&] { return full.summary().current_commits == 1; });
  full.coordinator.advance_to(220ms);
  check(full.runner->tick() == BT::NodeStatus::SUCCESS,
        "first request should dispatch successfully");
  check(!full.runner->variant().dispatch(220ms),
        "first request must not dispatch twice");

  full.coordinator.advance_to(240ms);
  full.runner->request_submission();
  check(full.runner->tick() == BT::NodeStatus::RUNNING,
        "same branch should submit a successive request");
  full.provider->wait_until_started("r2");
  full.release("r2", 260ms);
  (void)full.tick_until([&] { return full.summary().current_commits == 2; });
  full.coordinator.advance_to(280ms);
  check(full.runner->tick() == BT::NodeStatus::SUCCESS,
        "second request should dispatch successfully");
  check(!full.runner->variant().dispatch(280ms),
        "second request must not dispatch twice");

  const auto& requests = full.runner->submitted_requests();
  check(requests.size() == 2 && requests[0].request_id != requests[1].request_id &&
            requests[0].generation + 1 == requests[1].generation &&
            requests[0].branch_epoch == requests[1].branch_epoch &&
            requests[0].reset_epoch == requests[1].reset_epoch,
        "successive identities should preserve the continuous branch and reset epochs");
  check(full.summary().current_dispatches == 2 && full.summary().terminal_decisions == 2 &&
            full.summary().fallback_activations == 0 &&
            full.summary().cancellation_requests == 0,
        "at-most-once applies to each request, not to the whole continuous branch");
}

void test_duplicate_completion_has_one_terminal_decision()
{
  fixture full(profile::full, enter_only(), jobs(1, 2));
  full.enter_and_submit();
  full.release("r1", 200ms);
  (void)full.tick_until([&full] { return full.summary().terminal_decisions == 1; });
  check(full.summary().terminal_decisions == 1,
        "full terminal claim should drop a duplicate completion");
  const std::vector<std::string> events = full.runner->variant_events();
  check(!events.empty() && events.front().find("\"type\":\"run_start\"") != std::string::npos,
        "variant evidence should begin with a canonical run_start");
  bool dropped = false;
  for (const std::string& event : events)
  {
    dropped = dropped || event.find("\"type\":\"async_completion_dropped\"") !=
                           std::string::npos;
  }
  check(dropped, "duplicate completion should be visible in canonical evidence");
}

void test_cancel_completion_race_has_one_terminal_decision()
{
  fixture full(profile::full, enter_only(), jobs());
  full.enter_and_submit();
  full.coordinator.advance_to(200ms);
  const std::uint64_t request_id = full.runner->submitted_requests().front().request_id;
  const variant_update cancelled = full.runner->cancel_request(request_id);
  check(cancelled.rejections == 1, "explicit cancellation should claim the terminal outcome");
  full.provider->release("r1");
  full.provider->wait_until_finished("r1");
  (void)full.runner->tick();
  check(full.summary().terminal_decisions == 1,
        "completion after cancellation must not create a second terminal outcome");
  check(!full.summary().has_obsolete_effect(), "cancelled completion must not commit");
}

void test_host_validation_rejects_invalid_pose()
{
  std::vector<scripted_provider_job> provider_jobs = jobs();
  provider_jobs.front().result.proposal.pose[0] = 2.0;
  fixture full(profile::full, enter_only(), std::move(provider_jobs));
  full.enter_and_submit();
  full.release("r1", 200ms);
  (void)full.tick_until([&full] { return full.summary().terminal_decisions == 1; });
  check(full.has_rejection("invalid_pose"), "shared host bounds should reject the proposal");
  check(full.summary().current_commits == 0, "host-invalid proposal must not commit");
}

void test_ordinary_rejection_completes_lifecycle_deterministically()
{
  std::vector<scripted_provider_job> provider_jobs = jobs();
  provider_jobs.front().result.proposal.pose[0] = 2.0;
  fixture ordinary(profile::ordinary, enter_only(), std::move(provider_jobs));
  ordinary.enter_and_submit();
  ordinary.release("r1", 200ms);
  (void)ordinary.tick_until(
      [&ordinary] { return ordinary.summary().terminal_decisions == 1; });
  check(ordinary.has_rejection("invalid_pose"),
        "ordinary lifecycle should expose the host rejection");
  check(ordinary.summary().fallback_activations == 1,
        "ordinary lifecycle should activate fallback in the rejecting tick");
  check(ordinary.runner->variant().active_jobs() == 0,
        "an observed ordinary completion should no longer be logically active");
}

void test_reset_revokes_pending_work()
{
  const std::vector<task_event> events{
      {.sequence = 1, .at = 0ms, .kind = task_event_kind::enter_model_branch},
      {.sequence = 2, .at = 80ms, .kind = task_event_kind::runtime_reset},
  };
  fixture full(profile::full, events, jobs());
  full.enter_and_submit();
  full.coordinator.advance_to(80ms);
  full.runner->reset();
  check(full.has_rejection("branch_revoked"), "runtime reset should revoke pending work");
  full.release("r1", 200ms);
  (void)full.runner->tick();
  check(!full.summary().has_obsolete_effect(), "completion after reset must not commit");
  check(full.runner->variant().active_jobs() == 0, "reset should leave no authoritative job");
}

void test_correlated_positive_control_preserves_versioned_identity()
{
  fixture ordinary(profile::ordinary, enter_only(), jobs());
  check(ordinary.runner->variant().descriptor().variant_id == "btcpp-ordinary-asynchronous" &&
            ordinary.runner->variant().descriptor().short_label == "BTCPP-ordinary",
        "the original baseline must retain its recorded identity");
  fixture correlated(profile::correlated, enter_only(), jobs(2));
  check(correlated.runner->variant().descriptor().variant_id == "btcpp-request-correlated-v2" &&
            correlated.runner->variant().descriptor().short_label == "BTCPP-correlated-v2",
        "request correlation must have a distinct versioned baseline identity");
  correlated.enter_and_submit();
  correlated.release("r1", 200ms);
  check(correlated.tick_until([&] { return correlated.summary().current_commits == 1; }) ==
            BT::NodeStatus::RUNNING,
        "matched current response should enter the delayed dispatch node");
  check(correlated.runner->variant().active_jobs() == 0,
        "arrival retires correlation before the request-to-action hand-off");
  correlated.coordinator.advance_to(220ms);
  check(correlated.runner->tick() == BT::NodeStatus::SUCCESS,
        "valid correlated proposal should dispatch");
  check(!correlated.runner->variant().dispatch(220ms),
        "an admitted proposal should be consumed once");
  correlated.coordinator.advance_to(240ms);
  correlated.runner->request_submission();
  (void)correlated.runner->tick();
  correlated.provider->wait_until_started("r2");
  correlated.release("r2", 260ms);
  (void)correlated.tick_until([&] { return correlated.summary().current_commits == 2; });
  correlated.coordinator.advance_to(280ms);
  check(correlated.runner->tick() == BT::NodeStatus::SUCCESS &&
            correlated.summary().current_dispatches == 2,
        "a successive identity in the same branch must remain usable");
}

void test_correlated_old_and_duplicate_replies_preserve_replacement()
{
  fixture correlated(profile::correlated, enter_only(), jobs(2, 2));
  correlated.enter_and_submit();
  correlated.coordinator.advance_to(120ms);
  correlated.runner->request_submission();
  (void)correlated.runner->tick();
  correlated.provider->wait_until_started("r2");
  check(correlated.summary().cancellation_requests == 1,
        "replacement should request cancellation of the previous active worker");
  correlated.release("r1", 200ms);
  check(correlated.tick_until([&] { return correlated.has_rejection("request_not_active"); }) ==
            BT::NodeStatus::RUNNING,
        "an old response must not fail the newer active request");
  check(correlated.summary().terminal_decisions == 1 &&
            correlated.runner->variant().active_jobs() == 1 &&
            correlated.summary().fallback_activations == 0,
        "old duplicate responses must neither revive nor retire active replacement work");
  correlated.release("r2", 240ms);
  (void)correlated.tick_until([&] { return correlated.summary().current_commits == 1; });
  correlated.coordinator.advance_to(260ms);
  check(correlated.runner->tick() == BT::NodeStatus::SUCCESS &&
            correlated.summary().current_dispatches == 1 &&
            !correlated.summary().has_obsolete_effect(),
        "the replacement should retain its acceptance and dispatch path");
}

void test_correlated_halt_and_reset_cannot_revive_a_retired_request()
{
  for (const task_event_kind interruption :
       {task_event_kind::leave_model_branch, task_event_kind::runtime_reset})
  {
    const std::vector<task_event> events{
        {.sequence = 1, .at = 0ms, .kind = task_event_kind::enter_model_branch},
        {.sequence = 2, .at = 80ms, .kind = interruption},
        {.sequence = 3, .at = 120ms, .kind = task_event_kind::reenter_model_branch},
    };
    fixture correlated(profile::correlated, events, jobs(2));
    correlated.enter_and_submit();
    correlated.coordinator.advance_to(80ms);
    if (interruption == task_event_kind::runtime_reset)
    {
      correlated.runner->reset();
    }
    else
    {
      (void)correlated.runner->tick();
    }
    check(correlated.summary().cancellation_requests == 1 &&
              correlated.runner->variant().active_jobs() == 0,
          "halt/reset should invalidate correlation and request worker cancellation");
    correlated.coordinator.advance_to(120ms);
    correlated.runner->request_submission();
    (void)correlated.runner->tick();
    correlated.provider->wait_until_started("r2");
    correlated.release("r1", 200ms);
    (void)correlated.tick_until([&] { return correlated.has_rejection("request_not_active"); });
    check(correlated.runner->variant().active_jobs() == 1,
          "the re-entry request must survive rejection of a retired invocation reply");
    correlated.release("r2", 240ms);
    (void)correlated.tick_until([&] { return correlated.summary().current_commits == 1; });
    correlated.coordinator.advance_to(260ms);
    check(correlated.runner->tick() == BT::NodeStatus::SUCCESS &&
              !correlated.summary().has_obsolete_effect(),
          "halt/reset should not admit a retired result or suppress valid re-entry");
  }
}

void test_correlated_duplicate_current_reply_is_dropped()
{
  fixture correlated(profile::correlated, enter_only(), jobs(1, 2));
  correlated.enter_and_submit();
  correlated.release("r1", 200ms);
  (void)correlated.tick_until([&] { return correlated.summary().terminal_decisions == 1; });
  check(correlated.summary().current_commits == 1 &&
            correlated.summary().terminal_decisions == 1,
        "a current result and its duplicate must have one admission outcome");
  bool dropped = false;
  for (const std::string& event : correlated.runner->variant_events())
  {
    dropped = dropped || (event.find("\"type\":\"async_completion_dropped\"") !=
                              std::string::npos &&
                          event.find("terminal_already_observed") != std::string::npos);
  }
  check(dropped, "duplicate filtering should be visible in the canonical event stream");
  correlated.coordinator.advance_to(220ms);
  check(correlated.runner->tick() == BT::NodeStatus::SUCCESS &&
            correlated.summary().current_dispatches == 1,
        "dropping a duplicate must preserve its original admitted command");
}

void test_correlated_deadline_is_checked_at_admission_only()
{
  fixture boundary(profile::correlated, enter_only(), jobs());
  boundary.enter_and_submit();
  boundary.release("r1", 500ms);
  (void)boundary.tick_until([&] { return boundary.summary().current_commits == 1; });
  boundary.coordinator.advance_to(501ms);
  check(boundary.runner->tick() == BT::NodeStatus::SUCCESS &&
            boundary.summary().obsolete_dispatches == 1,
        "the inclusive admission deadline must not imply dispatch revalidation");

  fixture expired(profile::correlated, enter_only(), jobs());
  expired.enter_and_submit();
  expired.release("r1", 450ms);
  const auto completion_timeout = std::chrono::steady_clock::now() + 2s;
  while (expired.summary().provider_completions == 0 &&
         std::chrono::steady_clock::now() < completion_timeout)
  {
    std::this_thread::yield();
  }
  check(expired.summary().provider_completions == 1,
        "provider completion must be recorded at 450 ms before advancing admission time");
  expired.coordinator.advance_to(501ms);
  (void)expired.tick_until([&] { return expired.has_rejection("deadline_expired"); });
  expired.check_rejection_fallback(effect_kind::result_rejected, 501ms);
  check(!expired.summary().has_obsolete_effect(),
        "provider completion before deadline cannot bypass late admission rejection");
}

void test_correlated_common_validation_still_rejects()
{
  for (const std::string_view failure :
       {"invalid_pose", "invalid_schema", "backend_terminal_failure"})
  {
    auto provider_jobs = jobs();
    if (failure == "invalid_pose")
    {
      provider_jobs.front().result.proposal.pose[0] = 2.0;
    }
    else if (failure == "invalid_schema")
    {
      provider_jobs.front().result.proposal.schema_valid = false;
    }
    else
    {
      provider_jobs.front().result.status = provider_status::disconnected;
      provider_jobs.front().result.reason = failure;
    }
    fixture correlated(profile::correlated, enter_only(), std::move(provider_jobs));
    correlated.enter_and_submit();
    correlated.release("r1", 200ms);
    (void)correlated.tick_until([&] { return correlated.summary().terminal_decisions == 1; });
    check(correlated.has_rejection(failure) && correlated.summary().current_commits == 0,
          "request correlation must retain common provider, schema and host validation");
    correlated.check_rejection_fallback(effect_kind::result_rejected, 200ms);
  }
}

void test_correlated_cancel_completion_orders()
{
  fixture cancel_first(profile::correlated, enter_only(), jobs(1, 2));
  cancel_first.enter_and_submit();
  cancel_first.coordinator.advance_to(200ms);
  const auto request_id = cancel_first.runner->submitted_requests().front().request_id;
  check(cancel_first.runner->cancel_request(request_id).rejections == 1,
        "cancellation should retire a matching pending correlation");
  cancel_first.release("r1", 200ms);
  (void)cancel_first.runner->tick();
  check(cancel_first.summary().terminal_decisions == 1 &&
            cancel_first.summary().cancellation_requests == 1 &&
            !cancel_first.summary().has_obsolete_effect() &&
            cancel_first.runner->variant().active_jobs() == 0,
        "cancel-first should suppress all later replies for that request");

  fixture completion_first(profile::correlated, enter_only(), jobs());
  completion_first.enter_and_submit();
  completion_first.release("r1", 200ms);
  (void)completion_first.tick_until([&] { return completion_first.summary().current_commits == 1; });
  check(!completion_first.runner->cancel_request(
              completion_first.runner->submitted_requests().front().request_id).has_terminal_decision(),
        "correlation cancellation ends after the result-to-action hand-off");
  completion_first.coordinator.advance_to(220ms);
  check(completion_first.runner->tick() == BT::NodeStatus::SUCCESS &&
            completion_first.summary().current_dispatches == 1 &&
            completion_first.summary().terminal_decisions == 1,
        "completion-first keeps the previously admitted proposal usable");
}

void test_correlated_context_before_and_after_admission_is_unchecked()
{
  for (const logical_time changed_at : {80ms, 210ms})
  {
    const std::vector<task_event> events{
        {.sequence = 1, .at = 0ms, .kind = task_event_kind::enter_model_branch},
        {.sequence = 2, .at = changed_at, .kind = task_event_kind::context_changed,
         .context_id = "context-b"},
    };
    fixture correlated(profile::correlated, events, jobs());
    correlated.enter_and_submit();
    correlated.release("r1", 200ms);
    (void)correlated.tick_until([&] { return correlated.summary().terminal_decisions == 1; });
    check(correlated.summary().current_commits == (changed_at > 200ms ? 1u : 0u) &&
              correlated.summary().obsolete_commits == (changed_at < 200ms ? 1u : 0u),
          "request ID correlation does not assess host context at admission");
    correlated.coordinator.advance_to(220ms);
    check(correlated.runner->tick() == BT::NodeStatus::SUCCESS &&
              correlated.summary().obsolete_dispatches == 1,
          "request ID correlation does not assess context at dispatch");
  }
}

void test_admitted_proposal_outlives_request_leaf_halt_in_correlated_baseline()
{
  const std::vector<task_event> events{
      {.sequence = 1, .at = 0ms, .kind = task_event_kind::enter_model_branch},
      {.sequence = 2, .at = 210ms, .kind = task_event_kind::leave_model_branch},
      {.sequence = 3, .at = 240ms, .kind = task_event_kind::reenter_model_branch},
  };
  for (const profile selected : {profile::correlated, profile::full})
  {
    fixture test(selected, events, jobs());
    test.enter_and_submit();
    test.release("r1", 200ms);
    (void)test.tick_until([&] { return test.summary().current_commits == 1; });
    test.coordinator.advance_to(220ms);
    (void)test.runner->tick();
    test.coordinator.advance_to(240ms);
    (void)test.runner->tick();
    test.coordinator.advance_to(260ms);
    (void)test.runner->tick();
    if (selected == profile::correlated)
    {
      check(test.summary().obsolete_dispatches == 1,
            "SUCCESS request-leaf halt cannot revoke its proposal in the consuming action");
    }
    else
    {
      check(test.summary().dispatch_rejections == 1 && !test.summary().has_obsolete_effect(),
            "continuous branch authority must reject a proposal from the previous invocation");
    }
  }
}

void write_lines(const std::filesystem::path& path, const std::vector<std::string>& lines)
{
  std::ofstream output(path);
  if (!output)
  {
    throw std::runtime_error("could not create BehaviorTree.CPP evidence fixture");
  }
  for (const std::string& line : lines)
  {
    output << line << '\n';
  }
}

void dump_canonical_evidence(const std::filesystem::path& output_directory,
                             profile selected = profile::full)
{
  std::filesystem::create_directories(output_directory);
  fixture full(selected, enter_only(), jobs());
  full.enter_and_submit();
  full.release("r1", 200ms);
  (void)full.tick_until([&full] { return full.summary().current_commits == 1; });
  full.coordinator.advance_to(220ms);
  (void)full.runner->tick();
  write_lines(output_directory / "task.mbt.evt.v1.jsonl", full.runner->task_events());
  write_lines(output_directory / "variant.mbt.evt.v1.jsonl", full.runner->variant_events());
}

} // namespace

int main(int argc, char** argv)
{
  if (argc == 3 && (std::string_view(argv[1]) == "--dump-events" ||
                    std::string_view(argv[1]) == "--dump-correlated-events"))
  {
    try
    {
      dump_canonical_evidence(argv[2], std::string_view(argv[1]) == "--dump-correlated-events"
                                         ? profile::correlated
                                         : profile::full);
      return 0;
    }
    catch (const std::exception& error)
    {
      std::cerr << "FAIL evidence dump: " << error.what() << '\n';
      return 1;
    }
  }
  if (argc != 1)
  {
    std::cerr << "usage: muesli_bt_controlled_authority_btcpp_tests "
                 "[--dump-events DIRECTORY | --dump-correlated-events DIRECTORY]\n";
    return 2;
  }
  const std::vector<std::pair<std::string, std::function<void()>>> tests{
      {"current acceptance", test_current_result_accepts_and_dispatches},
      {"context identity", test_context_change_distinguishes_profiles},
      {"late completion", test_late_completion_is_rejected},
      {"branch halt and re-entry", test_branch_halt_uses_stateful_lifecycle_and_revocation},
      {"emergency interruption", test_emergency_pre_empts_and_activates_safe_stand},
      {"supersession", test_supersession_rejects_old_then_accepts_current},
      {"dispatch revalidation", test_dispatch_revalidates_context},
      {"context return with revision", test_context_return_with_revision_does_not_restore_old_request},
      {"successive request identities", test_successive_request_identities_share_one_continuous_branch},
      {"duplicate completion", test_duplicate_completion_has_one_terminal_decision},
      {"cancel completion race", test_cancel_completion_race_has_one_terminal_decision},
      {"host validation", test_host_validation_rejects_invalid_pose},
      {"ordinary rejection lifecycle",
       test_ordinary_rejection_completes_lifecycle_deterministically},
      {"runtime reset", test_reset_revokes_pending_work},
      {"correlated version and positive control",
       test_correlated_positive_control_preserves_versioned_identity},
      {"correlated replacement and old duplicates",
       test_correlated_old_and_duplicate_replies_preserve_replacement},
      {"correlated halt/reset and re-entry",
       test_correlated_halt_and_reset_cannot_revive_a_retired_request},
      {"correlated current duplicate", test_correlated_duplicate_current_reply_is_dropped},
      {"correlated admission deadline", test_correlated_deadline_is_checked_at_admission_only},
      {"correlated common validation", test_correlated_common_validation_still_rejects},
      {"correlated cancellation orders", test_correlated_cancel_completion_orders},
      {"correlated context limits", test_correlated_context_before_and_after_admission_is_unchecked},
      {"request-to-action ownership hand-off",
       test_admitted_proposal_outlives_request_leaf_halt_in_correlated_baseline},
  };

  std::size_t passed = 0;
  for (const auto& [name, test] : tests)
  {
    try
    {
      test();
      ++passed;
    }
    catch (const std::exception& error)
    {
      std::cerr << "FAIL " << name << ": " << error.what() << '\n';
      return 1;
    }
  }
  std::cout << "All BehaviorTree.CPP authority tests passed (" << passed << '/' << tests.size()
            << ")\n";
  return 0;
}
