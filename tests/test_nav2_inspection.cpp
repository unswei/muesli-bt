#include "examples/nav2_real_stack/inspection_mission.hpp"

#include <cstdint>
#include <iostream>
#include <limits>
#include <optional>
#include <stdexcept>
#include <type_traits>
#include <vector>

namespace {

using namespace nav2_inspection;

static_assert(!std::is_copy_constructible_v<mission> && !std::is_move_constructible_v<mission>);

constexpr viewpoint view_a{1.0, 0.0};
constexpr viewpoint view_b{4.0, 2.0};

void require(bool condition, const char* message) {
    if (!condition) {
        throw std::runtime_error(message);
    }
}

struct received_goal {
    assignment owner;
    viewpoint pose;
};

struct goal_receiver {
    std::vector<received_goal> received;

    void operator()(assignment owner, viewpoint pose) {
        received.push_back({owner, pose});
    }
};

struct mapping_recorder {
    std::vector<std::uint64_t> sequences;

    void operator()(const frame& image) {
        sequences.push_back(image.sequence);
    }
};

// Score the fake receiver's observations independently of dispatch()'s return value.
bool received_only(const std::vector<received_goal>& goals, assignment owner, viewpoint pose) {
    return goals.size() == 1 && goals.front().owner == owner &&
           goals.front().pose.x == pose.x && goals.front().pose.y == pose.y;
}

void redirect_after_admission() {
    mission executive;
    goal_receiver server;
    mapping_recorder mapping;
    const auto a = executive.assign(station::a);
    executive.observe({10, station::a, view_a}, mapping);
    require(executive.admit(a, view_a), "A was not admitted before the redirect");
    require(server.received.empty(), "admission alone sent a goal");
    executive.observe({11, station::a, view_a}, mapping);

    // The owner processes B while the already-admitted A is waiting to be sent.
    const auto b = executive.assign(station::b);
    require(!executive.dispatch(a, server), "superseded A was eligible for dispatch");
    executive.observe({12, std::nullopt, view_a}, mapping);
    require(executive.admit(b, view_b), "fresh B proposal was rejected");
    require(executive.dispatch(b, server), "fresh B could not be dispatched");
    require(received_only(server.received, b, view_b), "receiver should see exactly the B goal");

    require(!executive.settle(a, goal_outcome::succeeded), "result for unsent A settled B");
    executive.observe({13, station::b, view_b}, mapping);
    require(!executive.inspection(), "arrival for A completed B's inspection");
    require(executive.settle(b, goal_outcome::succeeded), "B result was lost");
    require(!executive.inspection(), "navigation success alone completed the inspection");
    executive.observe({13, station::b, view_b}, mapping);
    require(!executive.inspection(), "replayed pre-arrival frame completed inspection");
    executive.observe({14, station::a, view_b}, mapping);
    require(!executive.inspection(), "image of A completed B's inspection");
    executive.observe({15, station::b, view_a}, mapping);
    require(!executive.inspection(), "image outside B's pose tolerance completed inspection");
    executive.observe({16, station::b, view_b}, mapping);
    const auto& record = executive.inspection();
    require(record && record->owner == b && record->sequence == 16, "fresh B image did not complete inspection");
    require(mapping.sequences == std::vector<std::uint64_t>{10, 11, 12, 13, 13, 14, 15, 16},
            "mapping lost frames during redirection or inspection");

    // Fault controls for the receiver oracle. Stale-send-plus-progress and permanent hold both fail.
    require(!received_only({{a, view_a}, {b, view_b}}, b, view_b), "oracle overlooked an extra stale A goal");
    require(!received_only({}, b, view_b), "oracle accepted a mission that sent nothing");
}

void nominal_inspection() {
    mission executive;
    goal_receiver server;
    mapping_recorder mapping;
    const auto a = executive.assign(station::a);
    require(executive.admit(a, view_a), "valid A proposal was rejected");
    executive.observe({1, std::nullopt, view_b}, mapping);
    require(executive.dispatch(a, server), "unrelated observation invalidated A");
    require(!executive.dispatch(a, server), "duplicate send reused the same admission");
    require(received_only(server.received, a, view_a), "nominal goal did not reach receiver");
    require(executive.settle(a, goal_outcome::succeeded), "current A result was lost");
    executive.observe({2, std::nullopt, view_a}, mapping);
    require(!executive.inspection(), "arrival with no marker completed inspection");
    executive.observe({3, station::a, {view_a.x + 0.25, view_a.y}}, mapping);
    const auto& record = executive.inspection();
    require(record && record->owner == a && record->sequence == 3, "valid marker at pose tolerance was rejected");
    executive.observe({4, station::a, view_a}, mapping);
    require(record && record->sequence == 3, "a later frame replaced a completed inspection");
    require(mapping.sequences == std::vector<std::uint64_t>{1, 2, 3, 4}, "nominal mapping sequence is incomplete");
    executive.assign(station::b);
    require(!executive.inspection(), "new assignment inherited a previous inspection");
}

void invalid_proposal_does_not_consume_assignment() {
    mission executive;
    goal_receiver server;
    const auto a = executive.assign(station::a);
    require(!executive.admit(a, {std::numeric_limits<double>::quiet_NaN(), 0.0}),
            "non-finite viewpoint was admitted");
    require(!executive.dispatch(a, server), "invalid viewpoint became dispatchable");
    require(executive.admit(a, view_a), "invalid viewpoint blocked a subsequent valid proposal");
    require(executive.dispatch(a, server), "corrected viewpoint did not dispatch");
    require(received_only(server.received, a, view_a), "receiver saw a goal other than the corrected viewpoint");
}

void redirect_with_outstanding_goal(goal_outcome outcome) {
    mission executive;
    goal_receiver server;
    mapping_recorder mapping;
    const auto a = executive.assign(station::a);
    require(executive.admit(a, view_a) && executive.dispatch(a, server), "A did not reach the server");
    const auto b = executive.assign(station::b);
    require(executive.admit(b, view_b), "outstanding motion prevented B from preparing a viewpoint");
    require(!executive.settle(b, goal_outcome::succeeded), "an unrelated result released A");
    require(!executive.dispatch(b, server), "B overlapped unresolved A");
    executive.observe({1, station::b, view_b}, mapping);
    require(received_only(server.received, a, view_a), "server received a conflicting goal");

    require(executive.settle(a, outcome), "superseded A lost its pending result");
    executive.observe({2, station::b, view_b}, mapping);
    require(!executive.inspection(), "reconciling A completed B's inspection");
    require(executive.dispatch(b, server), "B did not resume after A was resolved");
    require(!executive.settle(a, outcome), "duplicate A result settled B");
    executive.observe({3, station::b, view_b}, mapping);
    require(!executive.inspection(), "pre-arrival B frame completed the inspection");
    require(executive.settle(b, goal_outcome::succeeded), "B result was lost after duplicate A result");
    executive.observe({4, station::b, view_b}, mapping);
    require(executive.inspection() && executive.inspection()->owner == b && executive.inspection()->sequence == 4,
            "B did not complete on its own arrival and frame");
    require(server.received.size() == 2 && server.received.back().owner == b &&
                server.received.back().pose.x == view_b.x && server.received.back().pose.y == view_b.y,
            "server did not receive A followed by B exactly once");
    require(mapping.sequences == std::vector<std::uint64_t>{1, 2, 3, 4}, "mapping stalled during hand-off");
}

void unsuccessful_goal_cannot_certify_inspection(goal_outcome outcome) {
    mission executive;
    goal_receiver server;
    mapping_recorder mapping;
    const auto a = executive.assign(station::a);
    require(executive.admit(a, view_a) && executive.dispatch(a, server), "expected an A submission");
    require(executive.settle(a, outcome), "did not reconcile the unsuccessful submission");
    require(!executive.settle(a, goal_outcome::succeeded), "a duplicate result changed the outcome");
    executive.observe({1, station::a, view_a}, mapping);
    require(!executive.inspection() && !executive.dispatch(a, server), "unsuccessful motion certified or retried A");
}

void returning_to_a_uses_a_fresh_assignment() {
    mission executive;
    goal_receiver server;
    const auto first_a = executive.assign(station::a);
    executive.assign(station::b);
    const auto final_a = executive.assign(station::a);
    require(first_a.revision != final_a.revision, "returning to A reused the old assignment");
    require(!executive.admit(first_a, view_a), "old A proposal was admitted while awaiting new A");
    require(executive.admit(final_a, view_a), "new A proposal was rejected");
    require(!executive.admit(first_a, view_a), "late old A proposal replaced the new A proposal");
    require(!executive.dispatch(first_a, server), "old A dispatched after return to A");
    require(executive.dispatch(final_a, server), "current A lost eligibility");
    require(received_only(server.received, final_a, view_a), "receiver saw a goal for the wrong A assignment");
}

void handoff_deadline_follows_the_blocking_goal() {
    using namespace std::chrono_literals;
    constexpr mission::clock::time_point start{};
    mission executive;
    goal_receiver server;
    const auto a = executive.assign(station::a, start);
    require(executive.admit(a, view_a) && executive.dispatch(a, server), "A did not dispatch");
    const auto redirect = start + 2s;
    require(!executive.poll_handoff(a, redirect, handoff_wait::goal_acknowledgement),
            "ordinary navigation started a hand-off deadline");
    const auto b1 = executive.assign(station::b, redirect);
    const auto deadline = redirect + 500ms;
    const auto b2 = executive.assign(station::b, deadline - 1ms);
    require(executive.admit(b2, view_b), "latest B viewpoint was not admitted");
    require(!executive.poll_handoff(a, deadline - 1ms, handoff_wait::terminal_result), "escalated early");
    require(!executive.poll_handoff(b1, deadline, handoff_wait::goal_acknowledgement),
            "a stale observation reported escalation for the wrong job");
    const auto event = executive.poll_handoff(a, deadline + 8ms, handoff_wait::terminal_result);
    require(event && event->blocking == a && event->requested == b2 && event->deadline == deadline &&
                event->observed_at == deadline + 8ms && event->reason == handoff_wait::terminal_result,
            "late poll lost the original deadline or the latest assignment");
    require(!executive.poll_handoff(a, deadline + 9ms, handoff_wait::terminal_result) &&
                executive.escalation() == event, "repeated poll changed the reported escalation");
    require(!executive.settle(b1, goal_outcome::cancelled) && !executive.dispatch(b2, server),
            "an escalation or unrelated terminal result freed A's motion");
    require(executive.settle(a, goal_outcome::succeeded) && executive.dispatch(b2, server),
            "a later authoritative result did not allow dispatch of the current viewpoint");

    const auto next_redirect = deadline + 50ms;
    executive.assign(station::a, next_redirect);
    require(!executive.escalation() && !executive.poll_handoff(b2, next_redirect, handoff_wait::terminal_result),
            "a new hand-off inherited the previous escalation");
    require(executive.settle(b2, goal_outcome::cancelled), "B did not resolve before its deadline");
    require(!executive.poll_handoff(b2, next_redirect + 500ms, handoff_wait::terminal_result),
            "a resolved goal escalated at its old deadline");
}

}  // namespace

int main() {
    try {
        nominal_inspection();
        redirect_after_admission();
        returning_to_a_uses_a_fresh_assignment();
        handoff_deadline_follows_the_blocking_goal();
        invalid_proposal_does_not_consume_assignment();
        redirect_with_outstanding_goal(goal_outcome::succeeded);
        for (const auto outcome : {goal_outcome::cancelled, goal_outcome::aborted, goal_outcome::rejected}) {
            redirect_with_outstanding_goal(outcome);
            unsuccessful_goal_cannot_certify_inspection(outcome);
        }
    } catch (const std::exception& error) {
        std::cerr << "Inspection mission test failed: " << error.what() << '\n';
        return 1;
    }
    return 0;
}
