#pragma once

// Pose on the GPU with TensorRT: the rig's live path (design §4.3). Built only with XSPECTATOR_GPU.
//
// The engine is built beforehand by `xspectator-engine` (include/xspectator/engine.hpp), never here. `start` loads the one
// whose key matches this machine now, or refuses. The set's frames are copied to the GPU and preprocessed there, as
// `preprocess` does on the CPU (src/preprocess.cu), run as one batch, and the heatmaps come back to `to_keypoints`.

#ifndef XSPECTATOR_GPU
#error "pose_trt.hpp is the GPU build's: configure with -DXSPECTATOR_GPU=ON"
#endif

#include <memory>
#include <string>

#include "xspectator/engine.hpp"
#include "xspectator/pose.hpp"

namespace xspectator {

class TensorRtPose final : public Pose {
 public:
  /// `largest` is the largest frame `run` will be given (the camera file's size): the frames' GPU buffer is made for it
  /// in `start`, since nothing is allocated after. A larger frame is not measured.
  TensorRtPose(const std::string& model_dir, EngineChoice choice, Scale largest, int device = 0);
  ~TensorRtPose() override;
  TensorRtPose(const TensorRtPose&) = delete;
  TensorRtPose& operator=(const TensorRtPose&) = delete;

  const ModelFacts& facts() const noexcept override;
  /// Loads the engine whose key is this machine's (`key_here`), checks its record and its tensors against
  /// `model.json`, and allocates everything. Throws PoseError("no engine for this model, TensorRT and driver: run
  /// xspectator-engine", "engine") when there is none, and names the field when its record differs.
  void start() override;
  bool run(std::uint64_t set, std::span<const FrameRef, kSlots> frames, std::span<Keypoint> out) noexcept override;

  /// The key of the engine `start` loaded.
  const EngineKey& key() const noexcept;

  /// The network's own outputs for batch entry `slot` from the last `run`, back on the host. Empty before `start`.
  /// For the match tests; nothing else reads them.
  struct Raw {
    std::span<const float> heatmaps, locrefs;
  };
  Raw raw(int slot) const noexcept;

  /// The network's input for batch entry `slot` from the last `run`, copied back from the GPU on asking. For the test
  /// that the GPU's preprocessing is the CPU's; never on the live path (it allocates).
  std::vector<float> input(int slot) const;

 private:
  struct Impl;
  std::unique_ptr<Impl> impl_;
};

}  // namespace xspectator
