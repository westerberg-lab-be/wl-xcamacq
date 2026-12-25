#pragma once

// Pose: one set's frames in, every slot's keypoints out, behind one interface (design §4.3).
//
// The model folder is docs/contracts/model-folder.md; the truth file of the simulated rig is docs/contracts/truth.md.
// `preprocess` and `to_keypoints` are DeepLabCut 3's own steps as read from its source (the contract cites the files);
// wl_xspectator/poseref.py is the reference reading in numpy, and tests/golden/pose-v1/ holds the two to one answer.
//
// Back ends here: `CpuPose` (ONNX Runtime on the CPU, a stand-in for tests and tools) and `TruthPose` (the simulated
// rig's truth plus noise). TensorRT on the GPU is the plan's Task 5. Every pixel is a full-sensor pixel of the camera
// that took it, x right, y down; how a pixel's center falls is DeepLabCut's, as the contract says.

#include <array>
#include <cstddef>
#include <cstdint>
#include <memory>
#include <span>
#include <stdexcept>
#include <string>
#include <vector>

#include "xspectator/message.hpp"

namespace xspectator {

inline constexpr std::size_t kSlots = message::kSlots;
inline constexpr int kBatch = static_cast<int>(kSlots);  // one batch is one set's frames, a slot each

/// x, y in full-sensor pixels and a likelihood; NaN, NaN, 0 where not measured. The message's own keypoint.
using Keypoint = message::Keypoint;

/// One camera's frame of a set: 8-bit mono pixels, row after row, `width` x `height`. Not owned.
struct FrameRef {
  std::span<const std::uint8_t> pixels;
  std::uint16_t width = 0, height = 0;
  bool present = false;
};

/// The size of the frame that heatmaps came from, in sensor pixels: what keypoints are scaled back to (preflight F7).
struct Scale {
  std::uint32_t width = 0, height = 0;
};

/// A model folder that cannot be used, or a back end that cannot start. `field` names what was wrong, when one was.
class PoseError : public std::runtime_error {
 public:
  explicit PoseError(const std::string& what, std::string field = {})
      : std::runtime_error(what), field_(std::move(field)) {}
  const std::string& field() const noexcept { return field_; }

 private:
  std::string field_;
};

/// One slot's camera role and the keypoints the model gives for it, in the order they are sent.
struct SlotKeypoints {
  std::string role;
  std::vector<std::string> names;
  std::vector<int> channels;  // each name's heatmap channel in `bodyparts`
};

/// What `model.json` says (docs/contracts/model-folder.md). Nothing in it defaults.
struct ModelFacts {
  std::string name, version, animal, starting_model, dlc_version, backbone, onnx_from;
  int input_width = 0, input_height = 0, channels = 0;
  std::vector<float> mean, std;  // one per channel, as DeepLabCut's Normalize takes them (0-1 units)
  double stride = 0, locref_scale = 0;
  bool apply_sigmoid = false, clip_scores = false;
  int heatmap_width = 0, heatmap_height = 0;
  std::vector<std::string> bodyparts;  // the network's heatmap channels, in order
  std::array<SlotKeypoints, kSlots> slots;

  /// "<name>@<version>", the message table's `model` (preflight F6).
  std::string model() const { return name + "@" + version; }
  /// Keypoints of all slots together, and where slot k's begin in that order (the table's).
  std::size_t keypoints() const noexcept;
  std::size_t offset(int slot) const noexcept;
  /// Floats of one frame's network input, heatmaps and location refinements.
  std::size_t input_floats() const noexcept {
    return static_cast<std::size_t>(channels) * input_width * input_height;
  }
  std::size_t heatmap_floats() const noexcept {
    return bodyparts.size() * static_cast<std::size_t>(heatmap_width) * heatmap_height;
  }
  std::size_t locref_floats() const noexcept { return 2 * heatmap_floats(); }
};

/// Reads `dir/model.json`. Throws PoseError naming the field that is missing or wrong, and the file.
ModelFacts load_model(const std::string& dir);

/// Turns one set's frames into keypoints.
class Pose {
 public:
  virtual ~Pose() = default;
  virtual const ModelFacts& facts() const noexcept = 0;
  /// Allocates everything `run` uses. Throws PoseError if the back end cannot start.
  virtual void start() = 0;
  /// `frames[k]` is slot k's frame of `set`. `out` holds every slot's keypoints in table order, `facts().keypoints()`
  /// of them; an absent frame gives NaN, NaN, 0. `false` means it failed, and then `out` is all NaN, NaN, 0.
  virtual bool run(std::uint64_t set, std::span<const FrameRef, kSlots> frames, std::span<Keypoint> out) noexcept = 0;
};

/// One frame to the network's input, `facts.input_floats()` floats, channel after channel: DeepLabCut 3's inference
/// transform with `resize` to the model's input, keeping the ratio (scale to fit, pad right and below with 0), then
/// Normalize (docs/contracts/model-folder.md, "Preprocessing"). A frame that is not `width` x `height` pixels, or an
/// `out` of the wrong size, fills `out` with NaN.
void preprocess(const FrameRef& frame, const ModelFacts& facts, std::span<float> out) noexcept;

/// One slot's keypoints, `facts.slots[slot].names.size()` of them, from one frame's heatmaps (`facts.heatmap_floats()`)
/// and location refinements (`facts.locref_floats()`): DeepLabCut 3's HeatmapPredictor, then its rescale to the frame
/// of size `scale` (the contract's "Keypoints"). Wrong sizes, a NaN in a channel, or an empty scale give NaN, NaN, 0.
void to_keypoints(std::span<const float> heatmaps, std::span<const float> locrefs, const ModelFacts& facts, int slot,
                  Scale scale, std::span<Keypoint> out) noexcept;

/// The model input size a frame is resized to, keeping its ratio, and the factors back: DeepLabCut's
/// KeepAspectRatioResize ("pad") and its AugmentImage scales. Width or height 0 if the frame is empty.
struct Resized {
  int width = 0, height = 0;
  double scale_x = 0, scale_y = 0;  // sensor pixels per model pixel
};
Resized resized(Scale frame, const ModelFacts& facts) noexcept;

/// ONNX Runtime on the CPU, outputs bound to buffers made in `start`. **Not on the rig's live path:** a stand-in for
/// tests, tools and a session without a GPU. ONNX Runtime may itself allocate inside `run`; nothing here claims it
/// does not.
class CpuPose final : public Pose {
 public:
  CpuPose(const std::string& model_dir, int threads);
  ~CpuPose() override;
  CpuPose(const CpuPose&) = delete;
  CpuPose& operator=(const CpuPose&) = delete;

  const ModelFacts& facts() const noexcept override;
  void start() override;
  bool run(std::uint64_t set, std::span<const FrameRef, kSlots> frames, std::span<Keypoint> out) noexcept override;

  /// The network's own outputs for batch entry `slot` from the last `run`. Empty before `start`. For the golden test
  /// (preflight F8); nothing else reads them.
  struct Raw {
    std::span<const float> heatmaps, locrefs;
  };
  Raw raw(int slot) const noexcept;

 private:
  struct Impl;
  std::unique_ptr<Impl> impl_;
};

/// The simulated rig's truth (docs/contracts/truth.md) plus Gaussian noise of `noise_px` on x and y; likelihood 1
/// where the truth says visible and 0.05 where not: a simulation's numbers, not a model's. Set `s` is record `s` of the
/// file; a set past the file's end fails.
class TruthPose final : public Pose {
 public:
  TruthPose(const std::string& truth_path, double noise_px, std::uint64_t seed);

  const ModelFacts& facts() const noexcept override { return facts_; }
  void start() override;
  bool run(std::uint64_t set, std::span<const FrameRef, kSlots> frames, std::span<Keypoint> out) noexcept override;

  /// The simulation's trigger at which set 0 was taken (the file's `first_trigger`).
  std::uint64_t first_trigger() const noexcept { return first_trigger_; }

  static constexpr float kVisible = 1.0f, kHidden = 0.05f;

 private:
  double gaussian() noexcept;

  std::string path_;
  double noise_px_;
  std::uint64_t seed_, state_;
  bool spare_ready_ = false, started_ = false;
  double spare_ = 0;
  ModelFacts facts_;
  std::uint64_t first_trigger_ = 0, sets_ = 0;
  std::vector<float> truth_;  // per set, per keypoint in table order: x, y, visible
};

/// The truth file's facts, without its records: for TruthPose and the tests.
struct TruthFile {
  std::uint64_t first_trigger = 0, sets = 0;
  std::array<SlotKeypoints, kSlots> slots;  // channels empty
  std::size_t keypoints() const noexcept;
  std::size_t body_offset = 0;  // where the records begin in the file
};
TruthFile read_truth_header(const std::string& path);  // throws PoseError naming the field

}  // namespace xspectator
