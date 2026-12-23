#pragma once

// A TensorRT engine and the record that names it (design §4.3; docs/contracts/model-folder.md, "Engines").
//
// An engine is built on the camera PC's own GPU, beforehand, by `xspectator-engine`; never during a session (the plan's
// Call 11). It holds for one model, one GPU, one TensorRT, one driver, one CUDA, one precision and one input, and its
// file name says so: an engine made under anything else is never loaded, it is not found. Its record, `<name>.json`
// beside `<name>.plan`, is `describe` of its key, and `TensorRtPose` refuses an engine whose record differs from the
// key here, naming the field.
//
// Everything here is in the CPU build too, but `key_here` and `build_engine`, which need CUDA and TensorRT.

#include <string>
#include <string_view>

#include <nlohmann/json.hpp>

#include "xspectator/pose.hpp"

namespace xspectator {

/// Whether this program was built with `XSPECTATOR_GPU` (CUDA and TensorRT).
#ifdef XSPECTATOR_GPU
inline constexpr bool kGpuBuild = true;
#else
inline constexpr bool kGpuBuild = false;
#endif

/// What a GPU back end asked for in a CPU build says (the plan's Global Constraints: it refuses by name).
inline constexpr const char* kNoGpu = "built without XSPECTATOR_GPU: this program has no CUDA or TensorRT";

/// The arithmetic an engine runs in. FP16 is the default, FP32 the fallback; the match test and stage 0 decide (the
/// plan's Call 11). FP16 builds from `model_fp16.onnx` (TensorRT 11 takes precision from the network's own types).
enum class Precision { fp16, fp32 };
std::string_view name(Precision p) noexcept;
/// "fp16" or "fp32"; anything else throws PoseError naming "precision".
Precision precision_from(std::string_view text);

/// What an engine is built for. The input is the model's (preflight F14): 0 x 0 takes `model.json`'s; anything else
/// must equal it.
struct EngineChoice {
  Precision precision = Precision::fp16;
  int input_width = 0, input_height = 0;
};

/// `choice` with the model's input filled in, or PoseError naming "input" when it asks for another size than
/// `model.json`'s input_width x input_height (preflight F14).
EngineChoice checked(const ModelFacts& facts, EngineChoice choice);

/// "WxH" to a width and height, both 1 or more; anything else throws PoseError naming "input".
EngineChoice with_input(EngineChoice choice, std::string_view wxh);

/// Everything an engine holds for. `model_version` is the model's `"<name>@<version>"`.
struct EngineKey {
  std::string model_version, gpu, tensorrt, driver, cuda, precision;
  int input_width = 0, input_height = 0, batch = 0;
};

/// The engine's file name without its extension: the model, precision, input and batch to read, then a CRC-32 of the
/// whole record, so that a change to any part gives another name. Only letters, digits and `@._-`.
std::string file_name(const EngineKey& key);

/// The record: one field per member of the key, by its member's name.
nlohmann::json describe(const EngineKey& key);

/// The first field of `want` whose value `got` does not hold, or "" when it holds them all.
std::string first_difference(const nlohmann::json& want, const nlohmann::json& got);

#ifdef XSPECTATOR_GPU
/// The key of an engine of `facts` built for `choice` on GPU `device` of this machine, as it is now: the GPU's name,
/// the TensorRT library's version, the driver's (NVML) and the CUDA runtime's. Throws PoseError naming "gpu" when it
/// cannot be read.
EngineKey key_here(const ModelFacts& facts, EngineChoice choice, int device = 0);

/// Where an engine was written.
struct BuiltEngine {
  std::string plan, record;
};
/// Builds the engine of `model_dir` for `choice` on `device` into `model_dir/engines/`, as `<file_name>.plan` and
/// `<file_name>.json`. Throws PoseError naming what it could not do. Slow: minutes, never during a session.
BuiltEngine build_engine(const std::string& model_dir, EngineChoice choice, int device = 0);
#endif

}  // namespace xspectator
