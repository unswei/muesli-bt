#include <algorithm>
#include <chrono>
#include <cstdint>
#include <filesystem>
#include <iostream>
#include <optional>
#include <stdexcept>
#include <string>
#include <thread>
#include <utility>
#include <vector>

#include <unistd.h>

#include "bt/runtime_host.hpp"
#include "examples/nav2_real_stack/capability_inspection.hpp"
#include "muslisp/cap_api.hpp"
#include "muslisp/env_api.hpp"
#include "muslisp/eval.hpp"
#include "ros2/extension.hpp"
#include "tests/ros2_nav2_history.hpp"

namespace {

using namespace nav2_inspection;
using namespace std::chrono_literals;
using server = test_support::nav2_fake_action_server;
using event = server::event;
constexpr viewpoint view_a{1.0, 0.0}, view_b{4.0, 2.0};

void require(bool condition, const char* message) {
    if (!condition) {
        throw std::runtime_error(message);
    }
}

rclcpp_action::GoalUUID last_goal_uuid(const server& receiver) {
    const auto history = receiver.observations();
    const auto goal = std::find_if(history.rbegin(), history.rend(), [](const auto& row) {
        return row.kind == event::goal;
    });
    require(goal != history.rend(), "server never recorded a goal UUID");
    return goal->uuid;
}

muslisp::env_ptr make_ros_env() {
    muslisp::runtime_config config;
    config.register_extension(muslisp::integrations::ros2::make_extension());
    auto env = muslisp::create_global_env(std::move(config));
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
        (define (job-call operation job)
          (let ((req (request operation)))
            (map.set! req 'job_id job)
            (cap.call req)))))", env);
    return env;
}

struct fixture {
    fixture(muslisp::env_ptr env, const std::string& name, server::mode mode)
        : env(env), receiver("/adapter_inspection_" + std::to_string(getpid()) + "/" + name, mode) {
        muslisp::define(env, "action-name", muslisp::make_string(receiver.action_name()));
    }

    navigation_reply send(assignment owner, viewpoint pose) {
        return navigation_reply(muslisp::eval_source("(send-viewpoint " + std::to_string(pose.x) + " " +
            std::to_string(pose.y) + " \"inspection-" + std::to_string(owner.revision) + "\")", env));
    }

    navigation_reply dispatch(assignment owner) {
        std::optional<navigation_reply> submitted;
        require(executive.dispatch(owner, [&](assignment work, viewpoint pose) { submitted = send(work, pose); }),
                "fresh viewpoint did not dispatch");
        require(!submitted->job.empty() && submitted->host_reached, "submitted goal has no queryable job");
        return *submitted;
    }

    navigation_reply job_call(const char* operation, const std::string& job) {
        muslisp::define(env, "queried-job", muslisp::make_string(job));
        navigation_reply result(muslisp::eval_source("(job-call \"" + std::string(operation) + "\" queried-job)", env));
        require(result.job == job, "capability lost the identity of a known job");
        return result;
    }

    template <class Predicate>
    navigation_reply await_status(const std::string& job, Predicate matches, const char* message) {
        const auto deadline = std::chrono::steady_clock::now() + 5s;
        while (true) {
            const auto result = job_call("status", job);
            if (matches(result)) {
                return result;
            }
            require(std::chrono::steady_clock::now() < deadline, message);
            std::this_thread::sleep_for(2ms);
        }
    }

    void require_b_blocked(assignment b, const std::string& a_job) {
        require(!executive.dispatch(b, [&](assignment work, viewpoint pose) { send(work, pose); }),
                "the mission dispatched B while A owned motion");
        // Bypass the mission gate and address the same action by its relative name.
        auto& log = bt::default_runtime_host().events();
        muslisp::define(env, "action-name", muslisp::make_string(receiver.action_name().substr(1)));
        const auto blocked = send(b, view_b);
        muslisp::define(env, "action-name", muslisp::make_string(receiver.action_name()));
        require(blocked.status == ":rejected" && blocked.error == "goal_in_flight" &&
                    blocked.blocker == a_job && blocked.job.empty() && !blocked.host_reached,
                "the adapter must identify the blocking A job and suppress the B send");
        require(receiver.goal_count() == 1, "B reached the server while A owned motion");
        const auto events = log.snapshot();
        const auto end = std::find_if(events.rbegin(), events.rend(), [](const std::string& line) {
            return line.find("\"type\":\"cap_call_end\"") != std::string::npos;
        });
        require(end != events.rend() &&
                    end->find("\"request_id\":\"inspection-" + std::to_string(b.revision) + "\"") != std::string::npos &&
                    end->find("\"blocking_job_id\":\"" + a_job + "\"") != std::string::npos &&
                    end->find("\"host_reached\":false") != std::string::npos,
                "the blocked call event lost B's request, A's blocking identity or the host boundary");
    }

    void frame_at(std::uint64_t seq, station marker, viewpoint pose) {
        executive.observe({seq, marker, pose}, [&](const frame& image) { mapped.push_back(image.sequence); });
    }

    void inspect_b(assignment b, const std::string& job) {
        const auto result = await_status(job, [](const navigation_reply& r) { return r.status == ":ok"; },
                                         "the adapter did not observe a successful B terminal result");
        require(result.phase == ":resolved" && executive.settle(b, goal_outcome::succeeded),
                "B terminal result did not settle the current motion owner");
        const auto pose = receiver.last_goal().pose;
        require(pose.header.frame_id == "map" && pose.pose.position.x == view_b.x &&
                    pose.pose.position.y == view_b.y, "server received the wrong B viewpoint");
        require(!executive.inspection(), "navigation success certified B without a fresh frame");
        frame_at(3, station::a, view_b);
        require(!executive.inspection(), "the wrong marker certified B");
        frame_at(4, station::b, view_b);
        require(executive.inspection() && executive.inspection()->owner == b && executive.inspection()->sequence == 4,
                "fresh B frame did not complete the inspection");
        require(mapped == std::vector<std::uint64_t>{1, 2, 3, 4}, "mapping lost a frame across redirection");
    }

    muslisp::env_ptr env;
    server receiver;
    mission executive;
    std::vector<std::uint64_t> mapped;
};

void redirect_before_send(muslisp::env_ptr env) {
    fixture f(env, "before_send", server::mode::wait_for_result_release);
    const auto a = f.executive.assign(station::a);
    require(f.executive.admit(a, view_a), "A must pass admission before redirect");
    f.frame_at(1, station::a, view_a);
    const auto b = f.executive.assign(station::b);
    require(!f.executive.dispatch(a, [&](assignment work, viewpoint pose) { f.send(work, pose); }),
            "superseded A was dispatched");
    require(f.executive.admit(b, view_b), "fresh B proposal was rejected");
    const auto submitted = f.dispatch(b);
    require(submitted.status == ":accepted", "B was not acknowledged");
    const auto uuid_b = last_goal_uuid(f.receiver);
    f.frame_at(2, station::b, view_b);
    require(!f.executive.inspection(), "pre-arrival frame certified B");
    f.receiver.release_result();
    f.inspect_b(b, submitted.job);
    test_support::check_nav2_history(f.receiver, {{event::goal, uuid_b}, {event::succeeded, uuid_b}});
}

struct redirect {
    assignment a, b;
    navigation_reply submitted_a;
    rclcpp_action::GoalUUID uuid_a;
};

redirect start_redirect(fixture& f, bool held_ack, mission::clock::time_point redirect_at) {
    const auto a = f.executive.assign(station::a, redirect_at - 1s);
    require(f.executive.admit(a, view_a), "A proposal was rejected");
    const auto submitted_a = f.dispatch(a);
    require(f.receiver.wait_for_goal_count(1, 3s), "server never received A");
    const auto first_pose = f.receiver.last_goal().pose;
    require(first_pose.header.frame_id == "map" && first_pose.pose.position.x == view_a.x &&
                first_pose.pose.position.y == view_a.y, "server received the wrong A viewpoint");
    const auto uuid_a = last_goal_uuid(f.receiver);
    if (held_ack) {
        require(submitted_a.status == ":timeout" && submitted_a.error == "goal_accept_timeout" &&
                    submitted_a.phase == ":pending_ack", "a held acknowledgement did not return a queryable timeout");
    } else {
        require(submitted_a.status == ":accepted", "A was not acknowledged");
    }
    const auto status_a = f.job_call("status", submitted_a.job);
    require(status_a.status == ":running" && status_a.phase == (held_ack ? ":pending_ack" : ":executing"),
            "A has the wrong status before redirect");
    f.frame_at(1, station::a, view_a);
    const auto b = f.executive.assign(station::b, redirect_at);
    require(f.executive.admit(b, view_b), "redirection blocked admission of fresh B work");
    f.require_b_blocked(b, submitted_a.job);
    const auto cancellation = f.job_call("cancel", submitted_a.job);
    require(cancellation.status == ":running", "cancel request manufactured a terminal outcome");
    if (held_ack) {
        require(cancellation.cancel_state == ":queued" && f.receiver.cancel_count() == 0,
                "cancel intent did not wait for A's handle");
    }
    return {a, b, submitted_a, uuid_a};
}

void redirect_during_navigation(muslisp::env_ptr env, const std::string& name, server::mode mode) {
    fixture f(env, name, mode);
    const bool held_ack = mode == server::mode::wait_for_goal_and_result_release;
    const bool refusal = mode == server::mode::refuse_cancel_until_result_release;
    const auto redirected_at = mission::clock::time_point{} + 10s;
    const auto [a, b, submitted_a, uuid_a] = start_redirect(f, held_ack, redirected_at);
    f.frame_at(2, station::b, view_b);
    require(!f.executive.inspection() && f.mapped == std::vector<std::uint64_t>{1, 2},
            "mapping stalled or an early B frame certified the inspection");
    if (held_ack) {
        f.receiver.release_goal();
    }
    const auto reply_state = refusal ? ":refused" : ":accepted";
    const auto cancel_reply = f.await_status(submitted_a.job, [&](const navigation_reply& r) {
        return r.cancel_state == reply_state;
    }, "server's cancellation disposition was lost");
    require(cancel_reply.status == ":running" && cancel_reply.phase == ":executing",
            "a cancellation reply released A early");
    require(f.job_call("cancel", submitted_a.job).cancel_state == reply_state,
            "repeated cancellation lost the original reply");
    f.require_b_blocked(b, submitted_a.job);

    f.receiver.release_result();
    const auto terminal_status = refusal ? ":ok" : ":cancelled";
    const auto terminal = f.await_status(submitted_a.job, [&](const navigation_reply& r) {
        return r.status == terminal_status && r.phase == ":resolved";
    }, "adapter lost A's actual terminal result");
    const auto a_outcome = terminal.status == ":ok" ? goal_outcome::succeeded : goal_outcome::cancelled;
    capability_inspection_job job_a(a, submitted_a);
    job_a.poll(f.executive, [&](const std::string& job) { return f.job_call("status", job); },
               bt::default_runtime_host().events(), redirected_at + mission::handoff_timeout);
    require(!f.executive.escalation(), "a terminal reply ready at the deadline caused an escalation");
    require(!f.executive.inspection(), "superseded A certified the redirected inspection");
    const auto submitted_b = f.dispatch(b);
    require(submitted_b.status == ":accepted" && submitted_a.job != submitted_b.job, "B did not get its own job");
    const auto uuid_b = last_goal_uuid(f.receiver);
    require(f.job_call("status", submitted_a.job).status == terminal_status &&
                !f.executive.settle(a, a_outcome), "stale A result settled B");
    f.inspect_b(b, submitted_b.job);

    require(uuid_a != uuid_b, "A and B reused a ROS goal UUID");
    test_support::check_nav2_history(f.receiver, {{event::goal, uuid_a}, {event::cancel, uuid_a},
        {refusal ? event::succeeded : event::cancelled, uuid_a}, {event::goal, uuid_b}, {event::succeeded, uuid_b}});
}

void unresolved_redirect(muslisp::env_ptr env, const std::string& name, server::mode mode) {
    fixture f(env, name, mode);
    auto& events = bt::default_runtime_host().events();
    events.clear_ring();
    const bool missing_ack = mode == server::mode::wait_for_goal_and_result_release;
    const auto redirected_at = mission::clock::time_point{} + 10s;
    const auto deadline = redirected_at + mission::handoff_timeout;
    const auto [a, b, submitted_a, uuid_a] = start_redirect(f, missing_ack, redirected_at);
    capability_inspection_job job_a(a, submitted_a);

    std::vector<server::observation> expected{{event::goal, uuid_a}};
    if (!missing_ack) {
        f.await_status(submitted_a.job, [](const navigation_reply& r) { return r.cancel_state == ":accepted"; },
                       "server never acknowledged cancellation of A");
        expected.push_back({event::cancel, uuid_a});
    }
    const auto query = [&](const std::string& job) {
        const auto status = f.job_call("status", job);
        require(status.status == ":running" && status.phase == (missing_ack ? ":pending_ack" : ":executing") &&
                    status.cancel_state == (missing_ack ? ":queued" : ":accepted"),
                "A lost its outstanding acknowledgement, result or cancellation state");
        return status;
    };
    // Only the mission clock advances. The fake server keeps the gate shut until teardown.
    job_a.poll(f.executive, query, events, deadline - 1ms);
    f.frame_at(2, station::b, view_b);
    require(!f.executive.escalation(), "mission escalated before the hand-off deadline");
    f.require_b_blocked(b, submitted_a.job);

    job_a.poll(f.executive, query, events, deadline);
    f.frame_at(3, station::b, view_b);
    const auto reason = missing_ack ? handoff_wait::goal_acknowledgement : handoff_wait::terminal_result;
    const auto& notice = f.executive.escalation();
    require(notice && notice->blocking == a && notice->requested == b && notice->reason == reason &&
                notice->deadline == deadline && notice->observed_at == deadline,
            "deadline escalation did not identify A, B and the missing Nav2 response");
    f.require_b_blocked(b, submitted_a.job);

    job_a.poll(f.executive, query, events, deadline + mission::handoff_timeout);
    f.frame_at(4, station::b, view_b);
    f.require_b_blocked(b, submitted_a.job);
    require(!f.executive.inspection() && f.mapped == std::vector<std::uint64_t>{1, 2, 3, 4},
            "blocked B was inspected or the recorder lost a frame across escalation");
    test_support::check_nav2_history(f.receiver, expected);

    unsigned notices = 0;
    for (const auto& line : events.snapshot()) {
        if (line.find("\"code\":\"handoff_unresolved\"") == std::string::npos) {
            continue;
        }
        ++notices;
        require(line.find("\"type\":\"error\"") != std::string::npos &&
                    line.find("\"component\":\"nav2_inspection\"") != std::string::npos &&
                    line.find("\"job_id\":\"" + submitted_a.job + "\"") != std::string::npos &&
                    line.find("\"blocking_station\":\"A\"") != std::string::npos &&
                    line.find("\"requested_station\":\"B\"") != std::string::npos &&
                    line.find("\"blocking_revision\":" + std::to_string(a.revision) + ",") != std::string::npos &&
                    line.find("\"requested_revision\":" + std::to_string(b.revision) + ",") != std::string::npos &&
                    line.find("\"deadline_ms\":500") != std::string::npos &&
                    line.find("\"elapsed_ms\":500") != std::string::npos &&
                    line.find(missing_ack ? "\"reason\":\"goal_acknowledgement\"" :
                                            "\"reason\":\"terminal_result\"") != std::string::npos,
                "canonical escalation event lost the operation, assignments, missing response or deadline");
    }
    require(notices == 1, "the adapter mission must publish exactly one escalation for A");
}

}  // namespace

int main(int argc, char** argv) {
    if (argc != 1 && (argc != 3 || std::string(argv[1]) != "--events")) {
        std::cerr << "Usage: " << argv[0] << " [--events PATH]\n";
        return 2;
    }
    int status = 0;
    std::string scenario = "redirect before send";
    try {
        auto env = make_ros_env();
        std::uintmax_t previous_size = 0;
        if (argc == 3) {
            if (std::filesystem::exists(argv[2])) {
                previous_size = std::filesystem::file_size(argv[2]);
            }
            auto& events = bt::default_runtime_host().events();
            events.set_path(argv[2]);
            events.set_file_enabled(true);
        }
        redirect_before_send(env);
        scenario = "accepted A, cancellation granted";
        redirect_during_navigation(env, "cancellation", server::mode::wait_for_result_release);
        scenario = "accepted A, cancellation refused";
        redirect_during_navigation(env, "refusal", server::mode::refuse_cancel_until_result_release);
        scenario = "redirect while A acknowledgement is held";
        redirect_during_navigation(env, "late_ack", server::mode::wait_for_goal_and_result_release);
        scenario = "A acknowledgement absent through escalation";
        unresolved_redirect(env, "missing_ack", server::mode::wait_for_goal_and_result_release);
        scenario = "A terminal result absent through escalation";
        unresolved_redirect(env, "missing_result", server::mode::wait_for_result_release);
        if (argc == 3) {
            bt::default_runtime_host().events().set_file_enabled(false);
            require(std::filesystem::file_size(argv[2]) > previous_size, "no canonical events written to the trace");
        }
    } catch (const std::exception& e) {
        std::cerr << "Nav2 adapter inspection failed (" << scenario << "): " << e.what() << '\n';
        status = 1;
    }
    muslisp::cap_api_reset();
    muslisp::env_api_reset();
    rclcpp::shutdown();
    return status;
}
