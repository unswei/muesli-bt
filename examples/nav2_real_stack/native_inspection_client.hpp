#pragma once

#include <chrono>
#include <exception>
#include <future>
#include <memory>
#include <optional>
#include <string>
#include <utility>

#include <nav2_msgs/action/navigate_to_pose.hpp>
#include <rclcpp/rclcpp.hpp>
#include <rclcpp_action/rclcpp_action.hpp>

#include "inspection_mission.hpp"

namespace nav2_inspection {

// A single-threaded ROS executor services this client and its mission owner.
// Each submitted operation stays observable across redirects and late replies.
class native_inspection_client {
public:
    using action = nav2_msgs::action::NavigateToPose;
    using client = rclcpp_action::Client<action>;
    using handle = rclcpp_action::ClientGoalHandle<action>;

    struct operation {
        assignment owner;
        std::optional<rclcpp_action::GoalUUID> uuid{};
        bool cancel_requested = false;
        client::CancelResponse::ConstSharedPtr cancel_reply{};
        std::optional<goal_outcome> terminal{};
        std::string transport_error{};
    };

    native_inspection_client(const rclcpp::Node::SharedPtr& node, const std::string& action_name)
        : client_(rclcpp_action::create_client<action>(node, action_name)) {}

    bool server_ready() const { return client_->action_server_is_ready(); }

    assignment assign(station target, mission::clock::time_point now = mission::clock::now()) {
        if (active_) {
            active_->superseded = true;
        }
        return mission_.assign(target, now);
    }

    bool admit(assignment owner, viewpoint pose) { return mission_.admit(owner, pose); }

    std::shared_ptr<const operation> dispatch(assignment owner) {
        std::shared_ptr<operation> record;
        mission_.dispatch(owner, [&](assignment assigned, viewpoint pose) {
            record = std::make_shared<operation>(operation{assigned});
            action::Goal goal;
            goal.pose.header.frame_id = "map";
            goal.pose.pose.position.x = pose.x;
            goal.pose.pose.position.y = pose.y;
            goal.pose.pose.orientation.w = 1.0;
            // Allocate the local identity before entering middleware. A failed
            // submission with an uncertain remote outcome keeps its motion slot.
            active_.emplace(pending{record});
            try {
                active_->response = client_->async_send_goal(goal);
            } catch (const std::exception& error) {
                record->transport_error = error.what();
            }
        });
        return record;
    }

    // Call after spinning the executor. Check terminal results before sending
    // cancellation, since the old goal may already have finished.
    std::optional<handoff_escalation> poll(mission::clock::time_point now = mission::clock::now()) {
        if (active_) {
            try {
                advance(*active_);
            } catch (const std::exception& error) {
                active_->record->transport_error = error.what();
            }
        }
        if (!active_) {
            return std::nullopt;
        }
        const auto waiting_for = active_->accepted ? handoff_wait::terminal_result : handoff_wait::goal_acknowledgement;
        return mission_.poll_handoff(active_->record->owner, now, waiting_for);
    }

    template<class Map>
    void observe(const frame& image, Map&& map) { mission_.observe(image, map); }

    const std::optional<inspection_record>& inspection() const { return mission_.inspection(); }
    const std::optional<handoff_escalation>& escalation() const { return mission_.escalation(); }

private:
    struct pending {
        std::shared_ptr<operation> record;
        std::shared_future<handle::SharedPtr> response{};
        handle::SharedPtr accepted{};
        std::shared_future<handle::WrappedResult> result{};
        bool superseded = false;
    };

    void advance(pending& job) {
        using namespace std::chrono_literals;
        if (!job.accepted) {
            if (!job.response.valid() || job.response.wait_for(0ms) != std::future_status::ready) {
                return;
            }
            auto response = std::move(job.response);
            job.accepted = response.get();
            if (!job.accepted) {
                settle(goal_outcome::rejected);
                return;
            }
            job.record->uuid = job.accepted->get_goal_id();
            job.result = client_->async_get_result(job.accepted);
        }
        if (job.result.valid() && job.result.wait_for(0ms) == std::future_status::ready) {
            auto future = std::move(job.result);
            const auto& result = future.get();
            if (result.goal_id != *job.record->uuid) {
                job.record->transport_error = "Nav2 result UUID does not match the submitted goal";
                return;
            }
            switch (result.code) {
            case rclcpp_action::ResultCode::SUCCEEDED: settle(goal_outcome::succeeded); break;
            case rclcpp_action::ResultCode::CANCELED: settle(goal_outcome::cancelled); break;
            case rclcpp_action::ResultCode::ABORTED: settle(goal_outcome::aborted); break;
            default: job.record->transport_error = "Nav2 returned an unknown goal result"; break;
            }
            return;
        }
        if (job.superseded && !job.record->cancel_requested) {
            job.record->cancel_requested = true;
            client_->async_cancel_goal(job.accepted, [record = job.record](const client::CancelResponse::SharedPtr reply) {
                record->cancel_reply = reply;
            });
        }
    }

    void settle(goal_outcome outcome) {
        const auto record = active_->record;
        mission_.settle(record->owner, outcome);
        record->terminal = outcome;
        active_.reset();
    }

    mission mission_;
    client::SharedPtr client_;
    std::optional<pending> active_;
};

}  // namespace nav2_inspection
