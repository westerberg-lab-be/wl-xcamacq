#pragma once

// A TOML document as JSON, so that one reader checks a TOML file and a JSON header alike. Internal to the library.

#include <string>

#include <nlohmann/json.hpp>
#include <toml++/toml.hpp>

namespace xspectator::detail {

inline nlohmann::json to_json(const toml::node& node) {
  if (const auto* t = node.as_table()) {
    nlohmann::json out = nlohmann::json::object();
    for (const auto& [key, value] : *t) out[std::string(key.str())] = to_json(value);
    return out;
  }
  if (const auto* a = node.as_array()) {
    nlohmann::json out = nlohmann::json::array();
    for (const auto& value : *a) out.push_back(to_json(value));
    return out;
  }
  if (const auto* v = node.as_string()) return v->get();
  if (const auto* v = node.as_integer()) return v->get();
  if (const auto* v = node.as_floating_point()) return v->get();
  if (const auto* v = node.as_boolean()) return v->get();
  return nullptr;  // a date or a time: no setting is one
}

}  // namespace xspectator::detail
