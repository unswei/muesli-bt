#pragma once

#include <chrono>
#include <sstream>
#include <string>

#include "bt/event_log.hpp"
#include "inspection_mission.hpp"

namespace nav2_inspection {

inline void emit_handoff_escalation(bt::event_log& log, const handoff_escalation& event, const std::string& job_id) {
    const auto station_name = [](station target) { return target == station::a ? "A" : "B"; };
    const auto elapsed = mission::handoff_timeout +
                         std::chrono::duration_cast<std::chrono::milliseconds>(event.observed_at - event.deadline);
    std::ostringstream data;
    data << R"({"severity":"error","component":"nav2_inspection","code":"handoff_unresolved",)"
         << R"("message":"The previous goal still owns motion at the hand-off deadline",)"
         << R"("reason":")" << (event.reason == handoff_wait::goal_acknowledgement ? "goal_acknowledgement" : "terminal_result")
         << R"(","job_id":")" << bt::event_log::json_escape(job_id)
         << R"(","blocking_station":")" << station_name(event.blocking.target)
         << R"(","blocking_revision":)" << event.blocking.revision
         << R"(,"requested_station":")" << station_name(event.requested.target)
         << R"(","requested_revision":)" << event.requested.revision
         << R"(,"deadline_ms":)" << mission::handoff_timeout.count()
         << R"(,"elapsed_ms":)" << elapsed.count() << '}';
    log.emit("error", std::nullopt, data.str());
}

}  // namespace nav2_inspection
