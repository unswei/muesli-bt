#include <chrono>
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <string>
#include <thread>
#include <utility>
#include <vector>

#include <unistd.h>

#include "examples/nav2_real_stack/inspection_mission.hpp"
#include "muslisp/cap_api.hpp"
#include "muslisp/env_api.hpp"
#include "muslisp/eval.hpp"
#include "ros2/extension.hpp"
#include "tests/ros2_nav2_test_harness.hpp"

namespace {

using namespace nav2_inspection;
using namespace std::chrono_literals;

void require(bool condition, const char* message) {
    if (!condition) {
        throw std::runtime_error(message);
    }
}

void test_redirect_before_send() {
    const std::string action_name = "/muesli_bt_inspection_test_" + std::to_string(getpid()) + "/navigate_to_pose";
    test_support::nav2_fake_action_server receiver(
        action_name, test_support::nav2_fake_action_server::mode::wait_for_result_release);
    muslisp::runtime_config config;
    config.register_extension(muslisp::integrations::ros2::make_extension());
    auto env = muslisp::create_global_env(std::move(config));
    muslisp::eval_source("(define action-name \"" + action_name + "\")", env);
    muslisp::eval_source(R"(
      (begin
        (define (request operation)
          (let ((req (map.make)))
            (map.set! req 'schema_version "cap.navigation.request.v1")
            (map.set! req 'capability "cap.navigation.v1")
            (map.set! req 'operation operation)
            (map.set! req 'action_name action-name)
            (map.set! req 'timeout_ms 3000)
            req))
        (define (send-viewpoint x y revision)
          (let ((req (request "navigate-to-pose")) (target (map.make)))
            (map.set! target 'frame "map")
            (map.set! target 'x x)
            (map.set! target 'y y)
            (map.set! req 'target target)
            (map.set! req 'request_id revision)
            (cap.call req)))
        (define (goal-status job)
          (let ((req (request "status")))
            (map.set! req 'job_id job)
            (map.get (cap.call req) 'status nil)))))", env);

    mission executive;
    const auto send = [&](assignment owner, viewpoint pose) {
        const std::string call = "(define submitted (send-viewpoint " + std::to_string(pose.x) + " " +
            std::to_string(pose.y) + " \"inspection-" + std::to_string(owner.revision) + "\"))";
        muslisp::eval_source(call, env);
        require(muslisp::symbol_name(muslisp::eval_source("(map.get submitted 'status nil)", env)) == ":accepted",
                "Nav2 did not acknowledge the inspection goal");
    };

    std::vector<std::uint64_t> mapped;
    const auto map_frame = [&](const frame& observation) { mapped.push_back(observation.sequence); };
    const auto a = executive.assign(station::a);
    require(executive.admit(a, {1.0, 0.0}), "A must pass admission to exercise the pre-send redirect");
    executive.observe({10, station::a, {1.0, 0.0}}, map_frame);
    const auto b = executive.assign(station::b);
    require(!executive.dispatch(a, send), "dispatched the superseded viewpoint");
    executive.observe({11, std::nullopt, {1.0, 0.0}}, map_frame);
    require(executive.admit(b, {4.0, 2.0}) && executive.dispatch(b, send), "did not submit the fresh viewpoint");

    const auto goal = receiver.last_goal().pose;
    require(receiver.goal_count() == 1 && goal.header.frame_id == "map" &&
                goal.pose.position.x == 4.0 && goal.pose.position.y == 2.0,
            "the fake action server must receive exactly B's map pose");
    executive.observe({12, station::b, {4.05, 2.0}}, map_frame);
    require(!executive.inspection() && mapped == std::vector<std::uint64_t>{10, 11, 12},
            "a frame before the terminal result must advance mapping alone");
    receiver.release_result();
    const auto deadline = std::chrono::steady_clock::now() + 3s;
    std::string status;
    do {
        status = muslisp::symbol_name(muslisp::eval_source("(goal-status (map.get submitted 'job_id nil))", env));
        if (status != ":running") {
            break;
        }
        std::this_thread::sleep_for(10ms);
    } while (std::chrono::steady_clock::now() < deadline);
    require(status == ":ok", "the production adapter did not observe a successful Nav2 terminal result");
    require(executive.settle(b, goal_outcome::succeeded), "B action result did not settle the submitted goal");
    require(!executive.inspection(), "navigation success alone completed the inspection");
    // Synthetic camera observation for this transport test, independent of the action result.
    executive.observe({13, station::b, {4.05, 2.0}}, map_frame);
    require(executive.inspection() && executive.inspection()->owner == b && executive.inspection()->sequence == 13,
            "the current B observation must complete the mission");
    require(mapped == std::vector<std::uint64_t>{10, 11, 12, 13}, "mapping lost a frame across redirection");
}

}  // namespace

int main() {
    int result = 0;
    try {
        test_redirect_before_send();
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        result = 1;
    }
    muslisp::cap_api_reset();
    muslisp::env_api_reset();
    rclcpp::shutdown();
    return result;
}
