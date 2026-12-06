#include <chrono>
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <string>
#include <thread>
#include <type_traits>
#include <vector>

#include <unistd.h>

#include "examples/nav2_real_stack/native_inspection_client.hpp"
#include "tests/ros2_nav2_test_harness.hpp"

namespace {

using namespace nav2_inspection;
using namespace std::chrono_literals;
static_assert(!std::is_copy_constructible_v<native_inspection_client>);
static_assert(!std::is_move_constructible_v<native_inspection_client>);
using server = test_support::nav2_fake_action_server;
using event = server::event;
constexpr viewpoint view_a{1.0, 0.0}, view_b{4.0, 2.0};

void require(bool condition, const char* message) {
    if (!condition) {
        throw std::runtime_error(message);
    }
}

struct fixture {
    explicit fixture(const std::string& name, server::mode mode)
        : receiver("/native_inspection_" + std::to_string(getpid()) + "/" + name, mode),
          node(rclcpp::Node::make_shared("native_inspection_" + name)),
          native(node, receiver.action_name()) {
        executor.add_node(node);
        until([&] { return native.server_ready(); }, "native client did not discover Nav2");
    }

    template<class Predicate>
    void until(Predicate done, const char* message) {
        const auto deadline = std::chrono::steady_clock::now() + 5s;
        while (!done()) {
            require(std::chrono::steady_clock::now() < deadline, message);
            executor.spin_some();
            native.poll();
            std::this_thread::yield();
        }
    }

    void frame_at(std::uint64_t seq, station marker, viewpoint pose) {
        native.observe({seq, marker, pose}, [&](const frame& image) { mapped.push_back(image.sequence); });
    }

    void inspect_b(assignment b, const std::shared_ptr<const native_inspection_client::operation>& goal) {
        until([&] { return goal->terminal.has_value(); }, "B did not return a result");
        require(goal->terminal == goal_outcome::succeeded && goal->owner == b, "wrong B terminal result");
        const auto pose = receiver.last_goal().pose;
        require(pose.header.frame_id == "map" && pose.pose.position.x == view_b.x &&
                    pose.pose.position.y == view_b.y, "B's goal did not reach the server in the map frame");
        require(!native.inspection(), "navigation success certified B without a camera observation");
        frame_at(3, station::a, view_b);
        require(!native.inspection(), "the wrong marker certified B");
        frame_at(4, station::b, view_b);
        require(native.inspection() && native.inspection()->owner == b && native.inspection()->sequence == 4,
                "fresh B frame did not complete inspection");
        require(mapped == std::vector<std::uint64_t>{1, 2, 3, 4}, "mapping lost a frame across redirection");
    }

    server receiver;
    rclcpp::Node::SharedPtr node;
    rclcpp::executors::SingleThreadedExecutor executor;
    native_inspection_client native;
    std::vector<std::uint64_t> mapped;
};

const char* event_name(event value) {
    switch (value) {
    case event::goal: return "goal";
    case event::cancel: return "cancel";
    case event::succeeded: return "succeeded";
    case event::cancelled: return "cancelled";
    case event::aborted: return "aborted";
    }
    return "unknown";
}

void check_history(const server& receiver, const std::vector<server::observation>& expected) {
    const auto actual = receiver.observations();
    if (actual == expected) {
        return;
    }
    const auto print = [](const auto& history) {
        for (const auto& row : history) {
            std::cerr << ' ' << event_name(row.kind) << '(' << rclcpp_action::to_string(row.uuid) << ')';
        }
        std::cerr << '\n';
    };
    std::cerr << "Expected:";
    print(expected);
    std::cerr << "Observed:";
    print(actual);
    throw std::runtime_error("unexpected server goal history");
}

void redirect_before_send() {
    fixture f("before_send", server::mode::wait_for_result_release);
    const auto a = f.native.assign(station::a);
    require(f.native.admit(a, view_a), "A must pass admission before redirect");
    f.frame_at(1, station::a, view_a);
    const auto b = f.native.assign(station::b);
    require(!f.native.dispatch(a), "native client dispatched superseded A");
    require(f.native.admit(b, view_b), "fresh B proposal was rejected");
    const auto goal_b = f.native.dispatch(b);
    require(goal_b != nullptr, "fresh B goal was suppressed");
    f.until([&] { return goal_b->uuid.has_value(); }, "B never acquired a ROS goal UUID");
    f.frame_at(2, station::b, view_b);
    f.receiver.release_result();
    f.inspect_b(b, goal_b);
    check_history(f.receiver, {{event::goal, *goal_b->uuid}, {event::succeeded, *goal_b->uuid}});
}

void redirect_during_navigation(const std::string& name, server::mode mode) {
    fixture f(name, mode);
    const bool refuse = mode == server::mode::refuse_cancel_until_result_release;
    const bool hold_ack = mode == server::mode::wait_for_goal_and_result_release;
    const auto a = f.native.assign(station::a);
    require(f.native.admit(a, view_a), "A proposal rejected");
    const auto goal_a = f.native.dispatch(a);
    require(goal_a != nullptr, "A did not dispatch");
    if (hold_ack) {
        f.until([&] { return f.receiver.goal_count() == 1; }, "server did not receive A");
        require(!goal_a->uuid && goal_a->owner == a, "local identity must survive a pending acknowledgement");
    } else {
        f.until([&] { return goal_a->uuid.has_value(); }, "server did not acknowledge A");
    }
    const auto first_pose = f.receiver.last_goal().pose;
    require(first_pose.header.frame_id == "map" && first_pose.pose.position.x == view_a.x &&
                first_pose.pose.position.y == view_a.y, "server did not receive A at A's viewpoint");
    f.frame_at(1, station::a, view_a);
    const auto b = f.native.assign(station::b);
    require(f.native.admit(b, view_b), "handoff prevented admission of fresh B work");
    require(!f.native.dispatch(b), "B sent while A still owned motion");
    f.frame_at(2, station::b, view_b);
    if (hold_ack) {
        require(f.mapped.size() == 2 && !goal_a->cancel_requested && !goal_a->uuid,
                "mapping must continue while A's acknowledgement is unresolved");
        f.receiver.release_goal();
    }
    f.until([&] { return goal_a->cancel_reply != nullptr; }, "missing cancel response for A");
    const auto& reply = *goal_a->cancel_reply;
    if (refuse) {
        require(reply.return_code == reply.ERROR_REJECTED && reply.goals_canceling.empty(),
                "server did not refuse A cancellation");
    } else {
        require(reply.return_code == reply.ERROR_NONE && reply.goals_canceling.size() == 1 &&
                    reply.goals_canceling.front().goal_id.uuid == *goal_a->uuid, "cancel accepted for wrong ROS goal");
    }
    require(!goal_a->terminal && !f.native.dispatch(b), "cancel acknowledgement released motion ownership");
    f.receiver.release_result();
    f.until([&] { return goal_a->terminal.has_value(); }, "A terminal result was lost on redirect");
    require(goal_a->owner == a && goal_a->terminal == (refuse ? goal_outcome::succeeded : goal_outcome::cancelled),
            "the recorded outcome differs from A's actual terminal result");
    require(!f.native.inspection(), "superseded A certified the redirected inspection");
    const auto goal_b = f.native.dispatch(b);
    require(goal_b != nullptr, "B stayed blocked after A settled");
    f.inspect_b(b, goal_b);
    require(*goal_a->uuid != *goal_b->uuid, "A and B reused a ROS goal UUID");
    check_history(f.receiver, {{event::goal, *goal_a->uuid}, {event::cancel, *goal_a->uuid},
                               {refuse ? event::succeeded : event::cancelled, *goal_a->uuid},
                               {event::goal, *goal_b->uuid}, {event::succeeded, *goal_b->uuid}});
}

}  // namespace

int main(int argc, char** argv) {
    rclcpp::init(argc, argv);
    int status = 0;
    std::string scenario = "redirect before send";
    try {
        redirect_before_send();
        scenario = "accepted A, cancellation granted";
        redirect_during_navigation("cancellation", server::mode::wait_for_result_release);
        scenario = "accepted A, cancellation refused";
        redirect_during_navigation("refusal", server::mode::refuse_cancel_until_result_release);
        scenario = "redirect while A acknowledgement is held";
        redirect_during_navigation("late_ack", server::mode::wait_for_goal_and_result_release);
    } catch (const std::exception& e) {
        std::cerr << "Native Nav2 inspection failed (" << scenario << "): " << e.what() << '\n';
        status = 1;
    }
    rclcpp::shutdown();
    return status;
}
