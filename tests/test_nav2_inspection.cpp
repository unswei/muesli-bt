#include "examples/nav2_real_stack/inspection_mission.hpp"

#include <cstdint>
#include <iostream>
#include <limits>
#include <optional>
#include <stdexcept>
#include <vector>

namespace {

using namespace nav2_inspection;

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

    executive.arrived(a);
    executive.observe({13, station::b, view_b}, mapping);
    require(!executive.inspection(), "arrival for A completed B's inspection");
    executive.arrived(b);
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
    executive.arrived(a);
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

}  // namespace

int main() {
    try {
        nominal_inspection();
        redirect_after_admission();
        returning_to_a_uses_a_fresh_assignment();
        invalid_proposal_does_not_consume_assignment();
    } catch (const std::exception& error) {
        std::cerr << "Inspection mission test failed: " << error.what() << '\n';
        return 1;
    }
    return 0;
}
