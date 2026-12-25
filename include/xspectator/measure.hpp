#pragma once

// What `xspectator-measure` does, as functions its tests can call: time a pose back end, and match it against the golden
// network outputs or against DeepLabCut's own keypoints. A tool's; never in a session.
//
// Built into `xspectator-measure` and the test programs only, which link the counting `operator new`
// (tests/cpp/allocations.cpp): the timing counts what the thread that runs pose asks of the heap.

#include <cstddef>
#include <cstdint>
#include <functional>
#include <string>
#include <vector>

#include "xspectator/pose.hpp"

namespace xspectator {

/// A back end's raw outputs for batch entry `slot` from its last run (CpuPose::raw, TensorRtPose::raw).
using RawOutputs = std::function<std::pair<std::span<const float>, std::span<const float>>(int slot)>;

/// One 8-bit frame of `size` whose pixel (x, y) is `(7x + 13y + (xy mod 61)) mod 256`: the golden files' formula
/// (tools/make_fixture_net.py's big_frame), so a timing runs on the same pixels everywhere.
std::vector<std::uint8_t> formula_frame(Scale size);

/// Times taken by `run`, in ms, over `sets` sets after `warmup` untimed ones, a set's frames of `frame` each.
struct Timing {
  std::vector<double> ms;  // one per timed set, in order
  std::size_t failed = 0;  // sets whose `run` said false
  /// Keypoints of the last timed set that were not measured. Finding a peak stops at the first NaN, so a network that
  /// gives NaN (an untrained one past float16's range) is timed too fast: its row is no measurement.
  std::size_t not_measured = 0;
  /// `operator new` calls by the thread that ran pose, over the timed sets. Another thread's are not counted (a
  /// library's own workers); C's `malloc` and CUDA's allocators are not seen.
  std::size_t allocations = 0;
  double median = 0, p99 = 0, p999 = 0, max = 0;  // nearest rank: the smallest time at or above that share of sets
};
/// `pose` must be started. Runs on the calling thread.
Timing time_pose(Pose& pose, Scale frame, int sets, int warmup);

/// The nearest-rank percentile `share` (0 to 1) of `values`, which need not be sorted; 0 for none.
double nearest_rank(std::vector<double> values, double share);

/// A back end against tests/golden/pose-v1/'s layout: PyTorch's own heatmaps and location refinements for
/// `inputs.bin`, and the judge's keypoints from them (`keypoints.json`).
struct GoldenMatch {
  double heatmap_largest = 0, locref_largest = 0;    // the largest |ours - PyTorch's|
  double heatmap_worst = 0, locref_worst = 0;        // the largest |ours - PyTorch's| / (1e-4 + 1e-3 |PyTorch's|)
  double keypoint_px_largest = 0, likelihood_largest = 0;
  std::size_t compared = 0;
  /// Task 4's tolerance on the network's outputs, 1e-4 + 1e-3 x |PyTorch's|, held by every one: worst <= 1.
  bool within_tolerance() const noexcept { return heatmap_worst <= 1 && locref_worst <= 1 && compared > 0; }
};
/// `pose` must be started. Throws PoseError naming the golden file that is missing or the wrong size.
GoldenMatch match_golden(Pose& pose, const RawOutputs& raw, const std::string& golden_dir);

/// One bodypart's difference from DeepLabCut's own keypoint over the frames of `dlc_keypoints.json`
/// (tools/export_onnx.py), reported for stage 0 to judge: nothing here says whether it is small enough.
struct KeypointDifference {
  std::string bodypart;
  std::size_t frames = 0;  // frames where both gave a keypoint
  double median_px = 0, largest_px = 0, largest_likelihood = 0;
};
/// Each frame of `model_dir/dlc_keypoints.json`, read from `frames_dir` (8-bit binary PGM), is run alone in slot 0 and
/// every bodypart's keypoint is found from slot 0's heatmaps. `pose` must be started, with room for the largest frame.
std::vector<KeypointDifference> match_deeplabcut(Pose& pose, const RawOutputs& raw, const std::string& model_dir,
                                                 const std::string& frames_dir);

/// The largest frame `model_dir/dlc_keypoints.json` lists: what a GPU back end must be made with room for.
Scale largest_dlc_frame(const std::string& model_dir);

}  // namespace xspectator
