#include "inspection_host.hpp"

#include <algorithm>
#include <memory>
#include <ostream>
#include <string>
#include <utility>

#include "bt/runtime_host.hpp"
#include "muslisp/error.hpp"
#include "muslisp/eval.hpp"

namespace nav2_inspection {
namespace {
using namespace muslisp;

value field(value map, const std::string& name) {
    if (is_map(map)) {
        const auto it = map->map_data.find({map_key_type::symbol, name});
        if (it != map->map_data.end()) {
            return it->second;
        }
    }
    throw lisp_error("Nav2 inspection: missing map field " + name);
}

std::string text_field(value map, const std::string& name) {
    value v = field(map, name);
    return is_string(v) ? string_value(v) : symbol_name(v);
}

// A leaf can call the recorder and operator from Lisp. Keep their blackboard
// writes on the calling instance and restore the context even if Lisp throws.
class leaf_scope {
public:
    leaf_scope(bt::tick_context*& slot, bt::tick_context& ctx)
        : slot_(slot), previous_(std::exchange(slot, &ctx)) {}
    ~leaf_scope() { slot_ = previous_; }
    leaf_scope(const leaf_scope&) = delete;
    leaf_scope& operator=(const leaf_scope&) = delete;
private:
    bt::tick_context*& slot_;
    bt::tick_context* previous_;
};

bt::status action_status(value result) {
    const auto& name = symbol_name(result);
    if (name == "success") return bt::status::success;
    if (name == "failure") return bt::status::failure;
    if (name == "running") return bt::status::running;
    throw lisp_error("inspection-step: expected success, failure or running");
}
}  // namespace

void install_inspection_host(muslisp::env_ptr env, std::ostream& operator_output,
                             std::function<void(muslisp::value)> record_frame) {
    using namespace muslisp;
    // One context slot per installed host. Only live during synchronous leaf evaluation.
    auto current_leaf = std::make_shared<bt::tick_context*>(nullptr);
    registrar reg(env);
    reg.register_builtin("inspection.tick-tree", [current_leaf](const std::vector<value>& args) {
        if (args.size() != 4 || !is_bt_instance(args[0]) ||
            !is_map(args[1]) || !is_map(args[2]) || !is_map(args[3])) {
            throw lisp_error("inspection.tick-tree: expected instance, state, inputs and leaf map");
        }
        const auto call_leaf = [&](bt::tick_context& ctx, std::span<const value> names) {
            if (names.size() != 1) throw lisp_error("inspection leaf: expected a function name");
            leaf_scope scope(*current_leaf, ctx);
            return invoke_callable(field(args[3], symbol_name(names[0])), {args[1], args[2]});
        };
        bt::registry callbacks;
        callbacks.register_condition("inspection-test", [&](bt::tick_context& ctx, std::span<const value> names) {
            return boolean_value(call_leaf(ctx, names));
        });
        callbacks.register_action("inspection-step", [&](bt::tick_context& ctx, bt::node_id, bt::node_memory&,
                                                         std::span<const value> names) {
            return action_status(call_leaf(ctx, names));
        });
        const auto result = bt::default_runtime_host().tick_instance(bt_handle(args[0]), callbacks);
        return make_symbol(bt::status_name(result));
    });

    reg.register_builtin("inspection.record-frame!", [current_leaf, record_frame = std::move(record_frame)]
                         (const std::vector<value>& args) {
        if (args.size() != 1 || !*current_leaf) throw lisp_error("inspection.record-frame!: expected a frame in a leaf");
        const auto sequence = integer_value(field(args[0], "sequence"));
        record_frame(args[0]);
        (*current_leaf)->bb_put("mapping_frame_sequence", sequence, "inspection.record-frame!");
        return make_nil();
    });
    reg.register_builtin("inspection.alert!", [current_leaf, env, &operator_output](const std::vector<value>& args) {
        if (args.size() != 1 || !*current_leaf) throw lisp_error("inspection.alert!: expected an alert in a leaf");
        value alert = args[0];
        std::string reason = text_field(alert, "reason");
        std::replace(reason.begin(), reason.end(), '_', ' ');
        const auto message = "Nav2 inspection: " + text_field(alert, "requested_station") + " blocked by " +
            text_field(alert, "blocking_station") + " (job " + text_field(alert, "job_id") + "). Waiting for " + reason +
            " at " + std::to_string(integer_value(field(alert, "elapsed_ms"))) + " ms since redirect (deadline " +
            std::to_string(integer_value(field(alert, "deadline_ms"))) + " ms). Mapping continues.";
        operator_output << message << std::endl;
        (*current_leaf)->bb_put("last_inspection_operator_notice", message, "inspection.alert!");
        const auto payload = string_value(invoke_callable(lookup(env, "json.encode"), {alert}));
        bt::default_runtime_host().events().emit("error", (*current_leaf)->tick_index, payload);
        return make_nil();
    });
}

}  // namespace nav2_inspection
