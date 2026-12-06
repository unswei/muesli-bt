#pragma once

#include <stdexcept>
#include <string>

#include "inspection_events.hpp"
#include "inspection_mission.hpp"
#include "muslisp/value.hpp"

namespace nav2_inspection {

// Copy the capability's reply before another Lisp call can collect its map.
struct navigation_reply {
    explicit navigation_reply(muslisp::value map) {
        if (!muslisp::is_map(map)) {
            throw std::invalid_argument("cap.call did not return a map");
        }
        const auto field = [&](const char* name) -> muslisp::value {
            const auto found = map->map_data.find({muslisp::map_key_type::symbol, name});
            return found == map->map_data.end() ? muslisp::make_nil() : found->second;
        };
        const auto text = [&](const char* name) -> std::string {
            const auto v = field(name);
            if (muslisp::is_nil(v)) {
                return {};
            }
            return muslisp::is_string(v) ? muslisp::string_value(v) : muslisp::symbol_name(v);
        };
        status = text("status");
        job = text("job_id");
        phase = text("phase");
        cancel_state = text("cancel_state");
        error = text("error_code");
        blocker = text("blocking_job_id");
        host_reached = muslisp::boolean_value(field("host_reached"));
    }
    std::string status, job, phase, cancel_state, error, blocker;
    bool host_reached;
};

// Keep the assignment and queryable job together from submission through hand-off.
class capability_inspection_job {
public:
    capability_inspection_job(assignment owner, const navigation_reply& submission)
        : owner_(owner), job_id_(submission.job), waiting_for_(submission.phase == ":executing"
              ? handoff_wait::terminal_result : handoff_wait::goal_acknowledgement) {
        if (job_id_.empty()) {
            throw std::invalid_argument("a submitted inspection goal requires a job ID");
        }
    }

    template<class Query>
    void poll(mission& executive, Query&& query_status, bt::event_log& events,
              mission::clock::time_point now = mission::clock::now()) {
        const navigation_reply result = query_status(job_id_);
        if (result.job == job_id_) {
            if (result.phase == ":resolved") {
                if (result.status == ":ok") {
                    executive.settle(owner_, goal_outcome::succeeded);
                } else if (result.status == ":cancelled") {
                    executive.settle(owner_, goal_outcome::cancelled);
                } else if (result.status == ":error") {
                    executive.settle(owner_, goal_outcome::aborted);
                } else if (result.status == ":rejected") {
                    executive.settle(owner_, goal_outcome::rejected);
                }
            } else if (result.phase == ":executing") {
                waiting_for_ = handoff_wait::terminal_result;
            }
        }
        if (auto escalation = executive.poll_handoff(owner_, now, waiting_for_)) {
            emit_handoff_escalation(events, *escalation, job_id_);
        }
    }

private:
    assignment owner_;
    std::string job_id_;
    handoff_wait waiting_for_;
};

}  // namespace nav2_inspection
