#pragma once

// One place that turns a pose back end's name into a `Pose` (preflight F13): `truth:FILE`, `cpu:DIR` or
// `tensorrt:DIR`. `xspectator-measure` calls it now, and `xspectator-track --pose` with the plan's Task 8, so that a GPU
// back end asked for in a CPU build refuses in one place, by name, for both.

#include <cstdint>
#include <memory>
#include <string_view>

#include "xspectator/engine.hpp"
#include "xspectator/pose.hpp"

namespace xspectator {

/// What each back end needs beside its folder or file. Each is read only by the back end it belongs to.
struct PoseSettings {
  int threads = 1;           // cpu: ONNX Runtime's threads
  double noise_px = 0;       // truth: the noise added to x and y
  std::uint64_t seed = 1;    // truth: the noise's seed
  EngineChoice engine{};     // tensorrt: the precision; the input is the model's (preflight F14)
  Scale largest{};           // tensorrt: the largest frame it will be given, which sizes its GPU buffer; required
  int device = 0;            // tensorrt: the CUDA device
};

/// The back end `spec` names, not yet started. Throws PoseError naming "pose" for a spec it does not know, and naming
/// "XSPECTATOR_GPU" for `tensorrt:` in a build without it (`kNoGpu`).
std::unique_ptr<Pose> make_pose(std::string_view spec, const PoseSettings& settings = {});

}  // namespace xspectator
