// `make_pose` (include/xcamacq/pose_make.hpp): a back end's name to a Pose.

#include <string>

#include "xcamacq/pose_make.hpp"

#ifdef XCAMACQ_GPU
#include "xcamacq/pose_trt.hpp"
#endif

namespace xcamacq {

std::unique_ptr<Pose> make_pose(std::string_view spec, const PoseSettings& settings) {
  const auto colon = spec.find(':');
  const std::string kind(spec.substr(0, colon));
  const std::string where = colon == std::string_view::npos ? std::string() : std::string(spec.substr(colon + 1));
  if (colon == std::string_view::npos || where.empty())
    throw PoseError("pose must be truth:FILE, cpu:DIR or tensorrt:DIR, not '" + std::string(spec) + "'", "pose");
  if (kind == "truth") return std::make_unique<TruthPose>(where, settings.noise_px, settings.seed);
  if (kind == "cpu") return std::make_unique<CpuPose>(where, settings.threads);
  if (kind == "tensorrt") {
#ifdef XCAMACQ_GPU
    return std::make_unique<TensorRtPose>(where, settings.engine, settings.largest, settings.device);
#else
    throw PoseError(std::string("tensorrt: ") + kNoGpu, "XCAMACQ_GPU");
#endif
  }
  throw PoseError("pose must be truth:FILE, cpu:DIR or tensorrt:DIR, not '" + std::string(spec) + "'", "pose");
}

}  // namespace xcamacq
