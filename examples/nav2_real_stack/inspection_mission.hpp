#pragma once

#include <chrono>
#include <cmath>
#include <cstdint>
#include <optional>

namespace nav2_inspection {

enum class station { a, b };
enum class goal_outcome { succeeded, cancelled, aborted, rejected };

struct assignment {
    station target;
    std::uint64_t revision;

    bool operator==(const assignment&) const = default;
};

struct viewpoint {
    double x;
    double y;
};

struct frame {
    std::uint64_t sequence;
    std::optional<station> marker;
    viewpoint position;
};

struct inspection_record {
    assignment owner;
    std::uint64_t sequence;
};

enum class handoff_wait { goal_acknowledgement, terminal_result };

struct handoff_escalation {
    assignment blocking;
    assignment requested;
    handoff_wait reason;
    std::chrono::steady_clock::time_point deadline;
    std::chrono::steady_clock::time_point observed_at;
    bool operator==(const handoff_escalation&) const = default;
};

// Native inspection fixture. One mission owner serialises redirects, proposals,
// dispatch, goal results and camera observations.
class mission {
public:
    using clock = std::chrono::steady_clock;
    static constexpr auto handoff_timeout = std::chrono::milliseconds{500};

    mission() = default;
    mission(const mission&) = delete;
    mission& operator=(const mission&) = delete;

    assignment assign(station target, clock::time_point now = clock::now()) {
        if (outstanding_ && !handoff_deadline_) {
            handoff_deadline_ = now + handoff_timeout;
            escalation_.reset();
        }
        owner_ = assignment{target, ++revision_};
        phase_ = phase::awaiting_viewpoint;
        inspection_.reset();
        return *owner_;
    }

    bool admit(assignment owner, viewpoint pose) {
        if (owner_ != owner || phase_ != phase::awaiting_viewpoint ||
            !std::isfinite(pose.x) || !std::isfinite(pose.y)) {
            return false;
        }
        viewpoint_ = pose;
        phase_ = phase::admitted;
        return true;
    }

    // Consume permission before handing off. A second dispatch cannot repeat
    // a send, including when the transport fails to return an acknowledgement.
    template<class Send>
    bool dispatch(assignment owner, Send&& send) {
        if (owner_ != owner || phase_ != phase::admitted || outstanding_) {
            return false;
        }
        outstanding_ = owner;
        phase_ = phase::sent;
        send(owner, viewpoint_);
        return true;
    }

    // Settle only on goal rejection or an identified terminal action result.
    // A local timeout or a reply to a cancellation request leaves ownership intact.
    bool settle(assignment owner, goal_outcome outcome) {
        if (outstanding_ != owner) {
            return false;
        }
        outstanding_.reset();
        handoff_deadline_.reset();
        if (owner_ == owner) {
            phase_ = outcome == goal_outcome::succeeded ? phase::at_viewpoint : phase::unsuccessful;
        }
        return true;
    }

    // Report the first overdue poll for this motion owner. Escalating never
    // settles a ROS goal or consumes the replacement's admitted viewpoint.
    std::optional<handoff_escalation> poll_handoff(assignment blocking, clock::time_point now, handoff_wait reason) {
        if (outstanding_ != blocking || !handoff_deadline_ || now < *handoff_deadline_ || escalation_) {
            return std::nullopt;
        }
        escalation_ = handoff_escalation{blocking, *owner_, reason, *handoff_deadline_, now};
        return escalation_;
    }

    [[nodiscard]] const std::optional<handoff_escalation>& escalation() const { return escalation_; }

    template<class Map>
    void observe(const frame& observation, Map&& map) {
        map(observation);
        // The camera uses a single increasing sequence across assignments.
        // Redelivery of a pre-arrival frame cannot certify a later inspection.
        if (latest_frame_ && observation.sequence <= *latest_frame_) {
            return;
        }
        latest_frame_ = observation.sequence;
        if (phase_ == phase::at_viewpoint && observation.marker == owner_->target &&
            std::hypot(observation.position.x - viewpoint_.x, observation.position.y - viewpoint_.y)
                <= inspection_tolerance_m) {
            inspection_ = inspection_record{*owner_, observation.sequence};
            phase_ = phase::inspected;
        }
    }

    [[nodiscard]] const std::optional<inspection_record>& inspection() const {
        return inspection_;
    }

private:
    enum class phase { awaiting_viewpoint, admitted, sent, at_viewpoint, inspected, unsuccessful };
    static constexpr double inspection_tolerance_m = 0.25;
    std::uint64_t revision_ = 0;
    std::optional<assignment> owner_;
    std::optional<assignment> outstanding_;
    std::optional<clock::time_point> handoff_deadline_;
    std::optional<handoff_escalation> escalation_;
    phase phase_ = phase::awaiting_viewpoint;
    viewpoint viewpoint_{};
    std::optional<std::uint64_t> latest_frame_;
    std::optional<inspection_record> inspection_;
};

}  // namespace nav2_inspection
