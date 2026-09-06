#include "action_gate.hpp"

#include "bt/event_log.hpp"
#include "bt/instance.hpp"

#include <array>
#include <chrono>
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

namespace {

using namespace std::chrono_literals;

void check(bool condition, std::string_view message) {
    if (!condition) {
        throw std::runtime_error(std::string(message));
    }
}

class manual_clock final : public bt::clock_interface {
public:
    [[nodiscard]] std::chrono::steady_clock::time_point now() const override {
        return now_;
    }

private:
    std::chrono::steady_clock::time_point now_{std::chrono::seconds(100)};
};

bool event_has(const bt::event_log& events,
               std::string_view type,
               std::string_view field) {
    const std::string type_field = "\"type\":\"" + std::string(type) + "\"";
    for (const std::string& line : events.snapshot()) {
        if (line.find(type_field) != std::string::npos &&
            line.find(field) != std::string::npos) {
            return true;
        }
    }
    return false;
}

void test_indeterminate_submission_is_not_retried() {
    constexpr std::uint64_t job_id = 42;
    constexpr bt::node_id request_node = 7;
    constexpr bt::node_id authority_node = 8;
    constexpr bt::node_id dispatch_node = 9;
    const std::vector<double> action{0.25, -0.4};

    manual_clock clock;
    bt::event_log events;
    events.set_deterministic_time(1'700'000'000'000);
    events.set_run_id("air-hockey-action-gate-test");
    const air_hockey_demo::action_host_state state{
        .defence_context_id = "context-revision-3",
        .observation_step = 12,
        .episode_active = true,
    };
    auto state_provider = [&state] { return state; };
    air_hockey_demo::air_hockey_action_validator validator(
        air_hockey_demo::action_validator_config{}, state_provider);
    validator.record_source_step(job_id, 12);

    std::size_t host_calls = 0;
    air_hockey_demo::air_hockey_action_dispatch_gate gate(
        [&host_calls](const std::array<double, air_hockey_demo::kActionDimension>&) {
            ++host_calls;
            throw std::runtime_error("lost acknowledgement");
        },
        validator,
        state_provider,
        clock,
        events);

    bt::instance instance;
    instance.tick_index = 4;
    instance.vla_generations["defence-job"] = 1;
    instance.vla_invocations.emplace(
        job_id,
        bt::vla_invocation{
            .job_id = job_id,
            .generation = 1,
            .requesting_node = request_node,
            .authority_node = authority_node,
            .job_key = "defence-job",
            .captured_context_id = state.defence_context_id,
            .action_frame = "airhockey.normalised_mallet_target.v1",
            .accepted_action = action,
            .action_dims = 2,
            .deadline = clock.now() + 120ms,
            .acceptance_policy = bt::vla_acceptance_policy::invocation_scoped,
            .authority_state = bt::vla_authority_state::accepted,
        });

    const auto first = gate.dispatch(instance, job_id, dispatch_node, action);
    check(!first.accepted && first.indeterminate,
          "an uncertain host call must be reported as indeterminate");
    check(first.reason == "submission_indeterminate",
          "an uncertain host call must use the stable indeterminate reason");
    check(host_calls == 1, "the first attempt must reach the host exactly once");
    check(event_has(events, "cap_call_end", "\"decision\":\"indeterminate\""),
          "the indeterminate hand-off must be present in the canonical event stream");

    const auto retry = gate.dispatch(instance, job_id, dispatch_node, action);
    check(!retry.accepted && !retry.indeterminate,
          "a retry after an indeterminate hand-off must be rejected locally");
    check(retry.reason == "submission_indeterminate",
          "the sealed request must retain the indeterminate reason");
    check(host_calls == 1, "the sealed request must not call the host again");
}

}  // namespace

int main() {
    try {
        test_indeterminate_submission_is_not_retried();
        std::cout << "[PASS] indeterminate submission is not retried\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "[FAIL] " << error.what() << '\n';
        return 1;
    }
}
