#pragma once

#include <iostream>
#include <stdexcept>
#include <vector>

#include "tests/ros2_nav2_test_harness.hpp"

namespace test_support {

inline const char* event_name(nav2_fake_action_server::event value) {
    using event = nav2_fake_action_server::event;
    switch (value) {
    case event::goal: return "goal";
    case event::cancel: return "cancel";
    case event::succeeded: return "succeeded";
    case event::cancelled: return "cancelled";
    case event::aborted: return "aborted";
    }
    return "unknown";
}

inline void check_nav2_history(const nav2_fake_action_server& receiver,
                               const std::vector<nav2_fake_action_server::observation>& expected) {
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

}  // namespace test_support
