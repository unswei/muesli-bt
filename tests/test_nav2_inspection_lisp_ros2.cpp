#include <algorithm>
#include <array>
#include <chrono>
#include <cstdint>
#include <filesystem>
#include <initializer_list>
#include <iostream>
#include <optional>
#include <sstream>
#include <stdexcept>
#include <string>
#include <thread>
#include <utility>
#include <vector>

#include <unistd.h>

#include "bt/runtime_host.hpp"
#include "examples/nav2_real_stack/inspection_host.hpp"
#include "muslisp/cap_api.hpp"
#include "muslisp/env_api.hpp"
#include "muslisp/eval.hpp"
#include "ros2/extension.hpp"
#include "tests/ros2_nav2_history.hpp"

namespace {

using namespace std::chrono_literals;
using server = test_support::nav2_fake_action_server;
using event = server::event;

enum class disturbance { before_send, late_ack, granted, refused, missing_ack, missing_result };

struct scenario {
    const char* name;
    disturbance fault;
    server::mode mode;
};

constexpr std::array cases{
    scenario{"before-send", disturbance::before_send, server::mode::wait_for_result_release},
    scenario{"late-ack", disturbance::late_ack, server::mode::wait_for_goal_and_result_release},
    scenario{"granted", disturbance::granted, server::mode::wait_for_result_release},
    scenario{"refused", disturbance::refused, server::mode::refuse_cancel_until_result_release},
    scenario{"missing-ack", disturbance::missing_ack, server::mode::wait_for_goal_and_result_release},
    scenario{"missing-result", disturbance::missing_result, server::mode::wait_for_result_release},
};

void require(bool condition, const std::string& message) {
    if (!condition) {
        throw std::runtime_error(message);
    }
}

struct options {
    std::optional<std::string> selected;
    std::optional<std::filesystem::path> events;
};

options parse_options(int argc, char** argv) {
    options result;
    for (int i = 1; i < argc; ++i) {
        const std::string option = argv[i];
        if (i + 1 < argc && option == "--case" && !result.selected) {
            result.selected = argv[++i];
        } else if (i + 1 < argc && option == "--events" && !result.events) {
            result.events = argv[++i];
        } else {
            throw std::invalid_argument("Usage: nav2 inspection test [--case NAME] [--events PATH]");
        }
    }
    if (result.selected) {
        require(std::any_of(cases.begin(), cases.end(), [&](const scenario& s) {
            return s.name == *result.selected;
        }), "unknown case (choose before-send, late-ack, granted, refused, missing-ack or missing-result)");
    }
    return result;
}

std::string action_name(const scenario& s) {
    std::string suffix = s.name;
    std::replace(suffix.begin(), suffix.end(), '-', '_');
    return "/lisp_inspection_" + std::to_string(getpid()) + "/" + suffix;
}

rclcpp_action::GoalUUID verify_goal(const server& receiver, std::size_t count, double x, double y) {
    require(receiver.wait_for_goal_count(count, 2s), "server did not receive the expected goal");
    require(receiver.goal_count() == count, "server received an extra goal");
    const auto pose = receiver.last_goal().pose;
    require(pose.header.frame_id == "map" && pose.pose.position.x == x && pose.pose.position.y == y,
            "server received the wrong viewpoint");
    const auto history = receiver.observations();
    const auto last = std::find_if(history.rbegin(), history.rend(), [](const auto& row) {
        return row.kind == event::goal;
    });
    require(last != history.rend(), "no server goal in the observed history");
    return last->uuid;
}

// Build only sensor, operator and provider inputs. All decisions about a send,
// cancellation, escalation or inspection are made by the loaded tree.
std::string object(std::initializer_list<std::pair<std::string, std::string>> fields) {
    std::string out = "(let ((m (map.make))) ";
    for (const auto& [key, value] : fields) {
        if (!value.empty()) {
            out += "(map.set! m '" + key + " " + value + ") ";
        }
    }
    return out + "m)";
}

std::string assignment(const char* station, int revision) {
    return object({{"station", "'" + std::string(station)}, {"revision", std::to_string(revision)}});
}

std::string proposal(const char* station, int revision, double x, double y) {
    return object({{"station", "'" + std::string(station)}, {"revision", std::to_string(revision)},
                   {"x", std::to_string(x)}, {"y", std::to_string(y)}});
}

struct image {
    int sequence;
    std::string marker;
    double x, y;
    bool operator==(const image&) const = default;
};

std::string camera(const image& frame) {
    return object({{"sequence", std::to_string(frame.sequence)}, {"marker", "'" + frame.marker},
                   {"x", std::to_string(frame.x)}, {"y", std::to_string(frame.y)}});
}

muslisp::value field(muslisp::value map, const std::string& key) {
    require(muslisp::is_map(map), "expected a map containing " + key);
    const auto it = map->map_data.find({muslisp::map_key_type::symbol, key});
    return it == map->map_data.end() ? muslisp::make_nil() : it->second;
}

std::string text(muslisp::value v) {
    if (muslisp::is_nil(v)) {
        return {};
    }
    return muslisp::is_symbol(v) ? muslisp::symbol_name(v) : muslisp::string_value(v);
}

double number(muslisp::value v) {
    return muslisp::is_integer(v) ? static_cast<double>(muslisp::integer_value(v)) : muslisp::float_value(v);
}

struct observers {
    void record(muslisp::value frame) {
        frames.push_back({static_cast<int>(muslisp::integer_value(field(frame, "sequence"))),
                          text(field(frame, "marker")), number(field(frame, "x")), number(field(frame, "y"))});
    }
    std::vector<image> frames;
    std::ostringstream operator_output;
};

struct fixture {
    fixture(muslisp::env_ptr env, observers& out, const scenario& s)
        : receiver(action_name(s), s.mode), env(env), out(out) {
        out.frames.clear();
        out.operator_output.str("");
        auto& log = bt::default_runtime_host().events();
        log.clear_ring();
        log.set_run_id("lisp-inspection-" + std::string(s.name));
        muslisp::define(env, "case-endpoint", muslisp::make_string(receiver.action_name()));
        eval("(define mission (inspection.new case-endpoint 2000))");
    }

    muslisp::value eval(const std::string& code) { return muslisp::eval_source(code, env); }
    muslisp::value state(const std::string& key) { return field(eval("(inspection.field mission 'state)"), key); }

    std::string tick(int now_ms, const std::string& order = {}, const std::string& view = {},
                     const std::optional<image>& frame = std::nullopt) {
        const auto inputs = object({{"now_ms", std::to_string(now_ms)}, {"assignment", order},
                                    {"proposal", view}, {"frame", frame ? camera(*frame) : ""}});
        const auto status = text(eval("(inspection.tick mission " + inputs + ")"));
        if (frame) {
            delivered.push_back(*frame);
        }
        require(out.frames == delivered, "mapping sink missed, altered or duplicated a delivered frame");
        return status;
    }

    template<class Ready>
    void until(int now_ms, Ready&& ready, const std::string& description) {
        const auto timeout = std::chrono::steady_clock::now() + 5s;
        while (!ready()) {
            require(std::chrono::steady_clock::now() < timeout, description);
            tick(now_ms);
            std::this_thread::sleep_for(2ms);
        }
    }

    void admit_a() {
        tick(0, assignment("A", 1));
        tick(1, {}, proposal("A", 1, 1.0, 0.0), image{1, "A", 1.0, 0.0});
        require(text(state("phase")) == "admitted" && receiver.goal_count() == 0,
                "A must be admitted before it is handed to Nav2");
    }

    bool inspected() { return !muslisp::is_nil(state("inspection_sequence")); }

    server receiver;
    muslisp::env_ptr env;
    observers& out;
    std::vector<image> delivered;
};

void finish_inspection(fixture& f, int now_ms) {
    f.until(now_ms, [&] { return text(f.state("phase")) == "at_viewpoint"; }, "B never arrived");
    require(!f.inspected(), "navigation alone certified B");
    for (const auto& observation : {image{2, "B", 4.0, 2.0}, image{3, "A", 4.0, 2.0}, image{4, "B", 4.26, 2.0}}) {
        require(f.tick(now_ms, {}, {}, observation) == "running" && !f.inspected(),
                "a replay, wrong marker or distant observation certified B");
    }
    require(f.tick(now_ms, {}, {}, image{5, "B", 4.25, 2.0}) == "success", "fresh B frame did not complete the tree");
    require(muslisp::integer_value(f.state("inspection_sequence")) == 5 &&
                muslisp::integer_value(f.state("inspection_revision")) == 2,
            "inspection evidence did not belong to the fresh B assignment");
    require(f.out.operator_output.str().empty(), "a resolved hand-off produced an operator alert");
}

void before_send(fixture& f) {
    f.admit_a();
    f.tick(1000, assignment("B", 2), proposal("A", 1, 1.0, 0.0));
    require(f.receiver.goal_count() == 0, "redirect or late A proposal sent the obsolete goal");
    f.tick(1000, {}, proposal("B", 2, 4.0, 2.0));
    require(text(f.state("phase")) == "admitted", "fresh B proposal was not admitted");
    f.tick(1001);
    const auto uuid = verify_goal(f.receiver, 1, 4.0, 2.0);
    f.tick(1002, {}, {}, image{2, "B", 4.0, 2.0});
    f.receiver.release_result();
    finish_inspection(f, 1010);
    test_support::check_nav2_history(f.receiver, {{event::goal, uuid}, {event::succeeded, uuid}});
}

void verify_escalation(fixture& f, const std::string& job, bool missing_ack) {
    const auto alert = f.state("operator_alert");
    const std::string reason = missing_ack ? "goal_acknowledgement" : "terminal_result";
    require(muslisp::is_map(alert) && text(field(alert, "reason")) == reason &&
                text(field(alert, "job_id")) == job &&
                text(field(alert, "blocking_station")) == "A" && text(field(alert, "requested_station")) == "B" &&
                muslisp::integer_value(field(alert, "blocking_revision")) == 1 &&
                muslisp::integer_value(field(alert, "requested_revision")) == 2 &&
                muslisp::integer_value(field(alert, "deadline_ms")) == 500 &&
                muslisp::integer_value(field(alert, "elapsed_ms")) == 500,
            "operator snapshot lost A, B, the missing response or the hand-off deadline");

    const auto records = bt::default_runtime_host().events().snapshot();
    unsigned matching = 0;
    for (const auto& line : records) {
        if (line.find("\"code\":\"handoff_unresolved\"") == std::string::npos) {
            continue;
        }
        ++matching;
        require(line.find("\"type\":\"error\"") != std::string::npos &&
                    line.find("\"job_id\":\"" + job + "\"") != std::string::npos &&
                    line.find("\"reason\":\"" + reason + "\"") != std::string::npos &&
                    line.find("\"elapsed_ms\":500") != std::string::npos,
                "canonical alert does not match the operator snapshot");
    }
    require(matching == 1, "expected exactly one canonical hand-off alert");
}

void verify_submission_count(const fixture& f) {
    const auto records = bt::default_runtime_host().events().snapshot();
    const auto sends = std::count_if(records.begin(), records.end(), [](const auto& line) {
        return line.find("\"type\":\"cap_call_start\"") != std::string::npos &&
               line.find("\"operation\":\"navigate-to-pose\"") != std::string::npos;
    });
    require(static_cast<std::size_t>(sends) == f.receiver.goal_count(),
            "the tree attempted a redundant submission that the adapter withheld");
}

void in_flight(fixture& f, disturbance fault) {
    const bool held_ack = fault == disturbance::late_ack || fault == disturbance::missing_ack;
    const bool unresolved = fault == disturbance::missing_ack || fault == disturbance::missing_result;
    const bool refused = fault == disturbance::refused;
    f.admit_a();
    require(f.tick(2) == "running", "A submission must keep the tree running");
    const auto uuid_a = verify_goal(f.receiver, 1, 1.0, 0.0);
    const auto job_a = text(f.state("job_id"));
    require(!job_a.empty() && text(f.state("goal_phase")) == (held_ack ? ":pending_ack" : ":executing"),
            "submission lost A's queryable job or acknowledgement state");

    // Only the input clock advances. ROS discovery and service polling use a
    // separate wall-clock watchdog and the server gates determine arrival order.
    constexpr int redirect_at = 2000;
    f.tick(redirect_at, assignment("B", 2), proposal("B", 2, 4.0, 2.0));
    require(!f.inspected(), "redirect inherited an inspection");
    if (held_ack) {
        f.until(redirect_at, [&] { return text(f.state("cancel_state")) == ":queued"; },
                "A's cancellation was not queued before acknowledgement");
        require(f.receiver.cancel_count() == 0, "ROS cancellation was sent without an acknowledgement");
        if (!unresolved) {
            f.receiver.release_goal();
        }
    }
    std::vector<server::observation> history{{event::goal, uuid_a}};
    if (!held_ack || !unresolved) {
        const std::string reply = refused ? ":refused" : ":accepted";
        f.until(redirect_at, [&] { return text(f.state("cancel_state")) == reply; },
                "the tree did not observe the ROS cancellation disposition");
        history.push_back({event::cancel, uuid_a});
    }
    require(f.tick(redirect_at + 499, {}, {}, image{2, "B", 4.0, 2.0}) == "running" &&
                !f.inspected() && text(f.state("job_id")) == job_a && f.out.operator_output.str().empty() &&
                muslisp::is_nil(f.state("operator_alert")), "B moved, completed or escalated before expiry");
    test_support::check_nav2_history(f.receiver, history);

    if (unresolved) {
        require(f.tick(redirect_at + 500, {}, {}, image{3, "B", 4.0, 2.0}) == "running",
                "an escalation terminated the inspection tree");
        verify_escalation(f, job_a, held_ack);
        const auto first_notice = f.out.operator_output.str();
        const auto displayed = text(f.eval(
            "(bt.blackboard.get (inspection.field mission 'tree) 'last_inspection_operator_notice \"\")"));
        require(first_notice.find("B blocked by A") != std::string::npos &&
                    first_notice.find(job_a) != std::string::npos &&
                    first_notice.find(held_ack ? "goal acknowledgement" : "terminal result") != std::string::npos &&
                    first_notice.find("500 ms") != std::string::npos &&
                    first_notice.find("Mapping continues") != std::string::npos &&
                    std::count(first_notice.begin(), first_notice.end(), '\n') == 1 &&
                    first_notice == displayed + "\n",
                "operator notice did not explain the blocked goal, missing response and mapping at 500 ms");
        std::cout << first_notice << std::flush;
        require(!f.inspected() && f.receiver.goal_count() == 1, "deadline released B");
        f.tick(redirect_at + 500);
        require(f.tick(redirect_at + 1000, {}, {}, image{4, "B", 4.0, 2.0}) == "running" &&
                    !f.inspected() && text(f.state("job_id")) == job_a &&
                    f.out.operator_output.str() == first_notice, "later tick dropped A, completed B or alerted twice");
        verify_escalation(f, job_a, held_ack);
        test_support::check_nav2_history(f.receiver, history);
        return;
    }

    f.receiver.release_result();
    f.until(redirect_at + 499, [&] { return f.receiver.goal_count() >= 2; }, "B was not sent after A's terminal result");
    const auto uuid_b = verify_goal(f.receiver, 2, 4.0, 2.0);
    require(uuid_a != uuid_b && !f.inspected(), "superseded A certified B or reused its goal UUID");
    const auto records = bt::default_runtime_host().events().snapshot();
    const std::string status = refused ? "ok" : "cancelled";
    require(std::any_of(records.begin(), records.end(), [&](const auto& line) {
        return line.find("\"type\":\"cap_call_end\"") != std::string::npos &&
               line.find("\"job_id\":\"" + job_a + "\"") != std::string::npos &&
               line.find("\"phase\":\"resolved\"") != std::string::npos &&
               line.find("\"status\":\"" + status + "\"") != std::string::npos;
    }), "the tree did not reconcile A's own terminal result");
    finish_inspection(f, redirect_at + 500);
    history.push_back({refused ? event::succeeded : event::cancelled, uuid_a});
    history.push_back({event::goal, uuid_b});
    history.push_back({event::succeeded, uuid_b});
    test_support::check_nav2_history(f.receiver, history);
}

}  // namespace

int main(int argc, char** argv) {
    std::string active_case = "startup";
    int status = 0;
    try {
        const auto args = parse_options(argc, argv);
        muslisp::runtime_config config;
        config.register_extension(muslisp::integrations::ros2::make_extension());
        auto env = muslisp::create_global_env(std::move(config));
        observers out;
        nav2_inspection::install_inspection_host(env, out.operator_output, [&](muslisp::value frame) { out.record(frame); });
        muslisp::define(env, "inspection-source", muslisp::make_string(MUESLI_BT_NAV2_INSPECTION_SOURCE));
        muslisp::eval_source("(load inspection-source)", env);

        auto& events = bt::default_runtime_host().events();
        events.set_ring_capacity(65536);
        std::uintmax_t initial_size = 0;
        if (args.events) {
            if (std::filesystem::exists(*args.events)) {
                initial_size = std::filesystem::file_size(*args.events);
            }
            events.set_path(args.events->string());
            events.set_file_enabled(true);
        }
        for (const auto& s : cases) {
            if (args.selected && *args.selected != s.name) {
                continue;
            }
            active_case = s.name;
            fixture f(env, out, s);
            if (s.fault == disturbance::before_send) {
                before_send(f);
            } else {
                in_flight(f, s.fault);
            }
            verify_submission_count(f);
        }
        if (args.events) {
            events.set_file_enabled(false);
            require(std::filesystem::file_size(*args.events) > initial_size, "no canonical records reached the file");
        }
    } catch (const std::exception& error) {
        std::cerr << "Lisp Nav2 inspection failed (" << active_case << "): " << error.what() << '\n';
        status = 1;
    }
    muslisp::cap_api_reset();
    muslisp::env_api_reset();
    if (rclcpp::ok()) {
        rclcpp::shutdown();
    }
    return status;
}
