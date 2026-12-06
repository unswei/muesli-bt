#pragma once

#include <functional>
#include <iosfwd>

#include "muslisp/env.hpp"

namespace nav2_inspection {

// The caller supplies the operator display and the independent mapping recorder.
void install_inspection_host(muslisp::env_ptr env, std::ostream& operator_output,
                             std::function<void(muslisp::value)> record_frame);

}  // namespace nav2_inspection
