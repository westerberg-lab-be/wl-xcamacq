#pragma once

// What the engine builder (src/engine.cpp) and TensorRtPose (src/pose_trt.cpp) share. Private to the GPU build.

#include <atomic>
#include <cstdio>
#include <memory>
#include <string>

#include <NvInfer.h>
#include <cuda_runtime_api.h>

#include "xspectator/pose.hpp"

namespace xspectator::trt {

/// TensorRT's messages: warnings and errors to stderr while building or loading. Once quiet (TensorRtPose after
/// `start`, on the live path), nothing is written: a message is only counted.
class Logger final : public nvinfer1::ILogger {
 public:
  void log(Severity severity, const char* text) noexcept override {
    if (severity > Severity::kWARNING) return;
    if (quiet_.load(std::memory_order_relaxed)) {
      unheard_.fetch_add(1, std::memory_order_relaxed);
      return;
    }
    std::fprintf(stderr, "TensorRT: %s\n", text);
  }
  void quiet() noexcept { quiet_.store(true); }
  std::size_t unheard() const noexcept { return unheard_.load(); }

 private:
  std::atomic<bool> quiet_{false};
  std::atomic<std::size_t> unheard_{0};
};

/// TensorRT's objects are deleted with `delete` since TensorRT 10.
template <typename T>
using Owned = std::unique_ptr<T>;

/// Throws PoseError naming `field` when a CUDA call failed.
inline void cuda_or_throw(cudaError_t error, const char* what, const char* field) {
  if (error != cudaSuccess) throw PoseError(std::string(what) + ": CUDA said " + cudaGetErrorString(error), field);
}

/// The TensorRT library's version as it is loaded now: "major.minor.patch.build".
inline std::string tensorrt_version() {
  return std::to_string(getInferLibMajorVersion()) + "." + std::to_string(getInferLibMinorVersion()) + "." +
         std::to_string(getInferLibPatchVersion()) + "." + std::to_string(getInferLibBuildVersion());
}

/// The network's tensor names (docs/contracts/model-folder.md, "The network").
inline constexpr const char* kInput = "image";
inline constexpr const char* kHeatmap = "heatmap";
inline constexpr const char* kLocref = "locref";

}  // namespace xspectator::trt
