#pragma once

#include <cstdint>
#include <string>

#include "bt/ast.hpp"

namespace bt {

struct walking_target {
    std::string frame_id;
    double x_m = 0.0;
    double y_m = 0.0;
    double yaw_rad = 0.0;
};

struct walking_target_dispatch_context {
    std::int64_t instance_handle = 0;
    std::uint64_t job_id = 0;
    std::uint64_t generation = 0;
    node_id requesting_node = 0;
    node_id authority_node = 0;
    node_id dispatching_node = 0;
    std::string job_key;
    std::string captured_context_id;
    std::string current_context_id;
};

struct walking_target_dispatch_result {
    bool accepted = false;
    std::string reason = "walking_controller_rejected";
    // True when the host cannot establish whether the submission was
    // accepted. The runtime seals this request identity and will not retry it.
    bool indeterminate = false;
};

struct walking_target_dispatch_options {
    bool require_context_match = true;
};

class walking_target_dispatcher {
public:
    virtual ~walking_target_dispatcher() = default;

    // Called synchronously on the owning host thread after final validation.
    // Do not re-enter the runtime, mutate its authority/context state, or yield
    // ownership during this call. An accepted result means the controller has
    // accepted one command, not completed it. Authority is linearised at the
    // final gate/start of this local hand-off, not later controller execution.
    // Return an ordinary rejection only when no command was accepted; the
    // runtime permits a revalidated retry. Return indeterminate, or throw, when
    // acceptance cannot be established. The runtime then seals the request.
    // The in-memory latch does not survive a process crash. A controller that
    // requires cross-restart at-most-once handling must durably deduplicate
    // context.job_id or use an equivalent transactional protocol.
    virtual walking_target_dispatch_result dispatch(const walking_target_dispatch_context& context,
                                                     const walking_target& target) = 0;
};

}  // namespace bt
