// An engine's key, its file name and its record (include/xspectator/engine.hpp). In the CPU build too: nothing here
// needs CUDA or TensorRT.

#include <charconv>
#include <cstdio>
#include <string>

#include "xspectator/crc32.hpp"
#include "xspectator/engine.hpp"

namespace xspectator {

std::string_view name(Precision p) noexcept { return p == Precision::fp16 ? "fp16" : "fp32"; }

Precision precision_from(std::string_view text) {
  if (text == "fp16") return Precision::fp16;
  if (text == "fp32") return Precision::fp32;
  throw PoseError("precision must be fp16 or fp32, not '" + std::string(text) + "'", "precision");
}

EngineChoice checked(const ModelFacts& facts, EngineChoice choice) {
  if (choice.input_width == 0 && choice.input_height == 0) {
    choice.input_width = facts.input_width;
    choice.input_height = facts.input_height;
    return choice;
  }
  if (choice.input_width != facts.input_width || choice.input_height != facts.input_height)
    throw PoseError("input " + std::to_string(choice.input_width) + "x" + std::to_string(choice.input_height) +
                        " is not the model's: model.json says " + std::to_string(facts.input_width) + "x" +
                        std::to_string(facts.input_height) + ", and the input comes from model.json only",
                    "input");
  return choice;
}

EngineChoice with_input(EngineChoice choice, std::string_view wxh) {
  const auto refuse = [&] {
    throw PoseError("input must be WxH, both 1 or more, not '" + std::string(wxh) + "'", "input");
  };
  const auto x = wxh.find('x');
  if (x == std::string_view::npos) refuse();
  const auto whole = [&](std::string_view part) {
    int v = 0;
    const auto [end, error] = std::from_chars(part.data(), part.data() + part.size(), v);
    if (part.empty() || error != std::errc() || end != part.data() + part.size() || v < 1) refuse();
    return v;
  };
  choice.input_width = whole(wxh.substr(0, x));
  choice.input_height = whole(wxh.substr(x + 1));
  return choice;
}

nlohmann::json describe(const EngineKey& key) {
  return {{"model_version", key.model_version}, {"gpu", key.gpu},         {"tensorrt", key.tensorrt},
          {"driver", key.driver},               {"cuda", key.cuda},       {"precision", key.precision},
          {"input_width", key.input_width},     {"input_height", key.input_height}, {"batch", key.batch}};
}

std::string first_difference(const nlohmann::json& want, const nlohmann::json& got) {
  if (!want.is_object()) return "record";
  if (!got.is_object()) return want.empty() ? "record" : want.begin().key();
  for (const auto& [field, value] : want.items())
    if (!got.contains(field) || got.at(field) != value) return field;
  return "";
}

std::string file_name(const EngineKey& key) {
  std::string out;
  const auto put = [&](std::string_view part) {
    for (const char c : part) {
      const bool kept = (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '@' ||
                        c == '.' || c == '_' || c == '-';
      out += kept ? c : '_';
    }
  };
  put(key.model_version);
  out += '-';
  put(key.precision);
  out += '-' + std::to_string(key.input_width) + 'x' + std::to_string(key.input_height) + "-b" +
         std::to_string(key.batch) + '-';
  // The whole record's CRC-32: the GPU, TensorRT, driver and CUDA are not spelled out in the name, and a part made
  // unreadable above ('_' for a space) still changes the name here.
  char sum[9];
  std::snprintf(sum, sizeof sum, "%08x", static_cast<unsigned>(crc32(describe(key).dump())));
  return out + sum;
}

}  // namespace xspectator
