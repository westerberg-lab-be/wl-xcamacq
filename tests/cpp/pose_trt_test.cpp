// Pose on the GPU with TensorRT (include/xspectator/pose_trt.hpp), ctest label `gpu`: these run only on a machine with an
// NVIDIA GPU, and their stage 0 lines read "waiting" until they have (the plan's Task 5). Each builds its engine in a
// copy of the golden model folder (tests/golden/pose-v1/), as xspectator-engine would.
//
// `match_against_deeplabcut` needs a model folder holding `dlc_keypoints.json` (tools/export_onnx.py) in
// XSPECTATOR_DLC_MODEL and its frames, as 8-bit PGM, in XSPECTATOR_DLC_FRAMES; without them it is skipped and says so.

#include "xspectator/pose_trt.hpp"

#include <dlfcn.h>
#include <gtest/gtest.h>

#include <cmath>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <random>
#include <string>
#include <vector>

#include <nlohmann/json.hpp>

#include "allocations.hpp"
#include "xspectator/engine.hpp"
#include "xspectator/measure.hpp"

namespace fs = std::filesystem;
using namespace xspectator;

namespace {

const fs::path kGolden = fs::path(XSPECTATOR_TESTS) / "golden" / "pose-v1";
constexpr Scale kFrame{192, 120};  // inputs.bin's frames

// A copy of the golden model folder, without engines; removed with the object.
struct ModelCopy {
  fs::path dir;
  ModelCopy() {
    dir = fs::temp_directory_path() / ("xspectator-trt-" + std::to_string(std::random_device{}()));
    fs::create_directories(dir);
    for (const char* name : {"model.json", "model.onnx", "model_fp16.onnx"}) fs::copy_file(kGolden / name, dir / name);
  }
  ~ModelCopy() { fs::remove_all(dir); }
};

RawOutputs raw_of(TensorRtPose& pose) {
  return [&pose](int slot) {
    const auto r = pose.raw(slot);
    return std::pair{r.heatmaps, r.locrefs};
  };
}

std::vector<float> floats(const fs::path& path) {
  std::ifstream in(path, std::ios::binary);
  const std::vector<char> bytes{std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>()};
  std::vector<float> out(bytes.size() / 4);
  std::memcpy(out.data(), bytes.data(), out.size() * 4);
  return out;
}

}  // namespace

// trt_fp32_matches_the_golden_network_outputs: Task 4's tolerance, 1e-4 + 1e-3 x |PyTorch's|, on every heatmap and
// location refinement; the GPU's preprocessing is the CPU's to 1e-6, as the judge's is.
TEST(TensorRt, Fp32MatchesTheGoldenNetworkOutputs) {
  ModelCopy model;
  build_engine(model.dir.string(), {Precision::fp32, 0, 0});
  TensorRtPose pose(model.dir.string(), {Precision::fp32, 0, 0}, kFrame);
  pose.start();
  const GoldenMatch m = match_golden(pose, raw_of(pose), kGolden.string());
  EXPECT_TRUE(m.within_tolerance()) << "heatmaps " << m.heatmap_worst << ", locrefs " << m.locref_worst
                                    << " of the tolerance";
  EXPECT_LT(m.keypoint_px_largest, 0.01);
  EXPECT_LT(m.likelihood_largest, 1e-4);

  const auto want = floats(kGolden / "preprocessed_192x120.bin");
  const std::size_t n = pose.facts().input_floats();
  for (int k = 0; k < kBatch; ++k) {
    const auto got = pose.input(k);
    ASSERT_EQ(got.size(), n);
    for (std::size_t i = 0; i < n; ++i) ASSERT_NEAR(got[i], want[k * n + i], 1e-6) << "slot " << k << " at " << i;
  }
}

// trt_fp16_difference_is_recorded: the largest difference is written, not judged; its tolerance is set in the stage 0
// record (design §4.3). Written to trt-fp16-difference.json in ctest's working folder and to the test's properties.
TEST(TensorRt, Fp16DifferenceIsRecorded) {
  ModelCopy model;
  build_engine(model.dir.string(), {Precision::fp16, 0, 0});
  TensorRtPose pose(model.dir.string(), {Precision::fp16, 0, 0}, kFrame);
  pose.start();
  const GoldenMatch m = match_golden(pose, raw_of(pose), kGolden.string());
  ASSERT_GT(m.compared, 0u);
  for (const double v : {m.heatmap_largest, m.locref_largest, m.keypoint_px_largest, m.likelihood_largest})
    EXPECT_TRUE(std::isfinite(v));
  const nlohmann::json record = {{"key", describe(pose.key())},
                                 {"heatmap_largest", m.heatmap_largest},
                                 {"locref_largest", m.locref_largest},
                                 {"heatmap_worst_against_fp32_tolerance", m.heatmap_worst},
                                 {"locref_worst_against_fp32_tolerance", m.locref_worst},
                                 {"keypoint_px_largest", m.keypoint_px_largest},
                                 {"likelihood_largest", m.likelihood_largest},
                                 {"judged", false}};
  std::ofstream("trt-fp16-difference.json") << record.dump(2) << "\n";
  RecordProperty("heatmap_largest", std::to_string(m.heatmap_largest));
  RecordProperty("keypoint_px_largest", std::to_string(m.keypoint_px_largest));
  std::printf("FP16 against PyTorch's FP32: %s\n", record.dump().c_str());
}

// an_engine_from_another_driver_is_refused_by_name: one built under another driver has another name, so it is not
// found; one put under this machine's name whose record says another driver is refused naming "driver".
TEST(TensorRt, AnEngineFromAnotherDriverIsRefusedByName) {
  ModelCopy model;
  const BuiltEngine built = build_engine(model.dir.string(), {Precision::fp32, 0, 0});
  nlohmann::json record;
  std::ifstream(built.record) >> record;

  EngineKey other;
  other.model_version = record["model_version"];
  other.gpu = record["gpu"];
  other.tensorrt = record["tensorrt"];
  other.driver = "0.0";  // another driver
  other.cuda = record["cuda"];
  other.precision = record["precision"];
  other.input_width = record["input_width"];
  other.input_height = record["input_height"];
  other.batch = record["batch"];
  const fs::path folder = model.dir / "engines";
  fs::rename(built.plan, folder / (file_name(other) + ".plan"));
  fs::rename(built.record, folder / (file_name(other) + ".json"));
  TensorRtPose pose(model.dir.string(), {Precision::fp32, 0, 0}, kFrame);
  try {
    pose.start();
    ADD_FAILURE() << "an engine built under another driver was loaded";
  } catch (const PoseError& e) {
    EXPECT_EQ(e.field(), "engine");
    EXPECT_NE(std::string(e.what()).find("no engine for this model, TensorRT and driver: run xspectator-engine"),
              std::string::npos)
        << e.what();
  }

  // Under this machine's name, but its record says the other driver.
  fs::rename(folder / (file_name(other) + ".plan"), built.plan);
  record["driver"] = "0.0";
  std::ofstream(built.record) << record.dump(2);
  try {
    pose.start();
    ADD_FAILURE() << "an engine whose record names another driver was loaded";
  } catch (const PoseError& e) {
    EXPECT_EQ(e.field(), "driver") << e.what();
  }
}

// run_allocates_nothing_after_start: 1,000 sets, not one `operator new` of ours on the thread that runs pose. TensorRT
// 11.5's own `enqueueV3` asks for memory on every call, inside NVIDIA's closed libnvinfer (first seen on a GPU
// 2026-12-23), which nothing here can stop: those are counted apart, by the library that asked, and written down.
TEST(TensorRt, RunAllocatesNothingAfterStart) {
  ModelCopy model;
  build_engine(model.dir.string(), {Precision::fp16, 0, 0});
  TensorRtPose pose(model.dir.string(), {Precision::fp16, 0, 0}, kFrame);
  pose.start();
  const auto pixels = formula_frame(kFrame);
  std::array<FrameRef, kSlots> in;
  for (auto& f : in) f = {pixels, 192, 120, true};
  in[3].present = false;
  std::vector<Keypoint> out(pose.facts().keypoints());
  std::size_t ok = 0;
  arm_allocations_on_this_thread();
  for (std::uint64_t s = 0; s < 1000; ++s) ok += pose.run(s, in, out) ? 1 : 0;
  disarm_allocations();
  EXPECT_EQ(ok, 1000u);
  ASSERT_LE(allocations(), kCallersKept) << "more than are kept: not all could be named";
  std::size_t tensorrt = 0, ours = 0;
  std::string first;
  for (void* const caller : allocation_callers()) {
    Dl_info in{};
    const std::string library = dladdr(caller, &in) && in.dli_fname ? in.dli_fname : "unknown";
    if (fs::path(library).filename().string().starts_with("libnvinfer.so")) {
      ++tensorrt;
    } else if (++ours == 1) {
      first = library;
    }
  }
  EXPECT_EQ(ours, 0u) << "the first from " << first;
  RecordProperty("tensorrt_allocations_in_1000_sets", std::to_string(tensorrt));
  std::printf("heap requests in 1,000 sets: ours %zu, inside TensorRT %zu\n", ours, tensorrt);
}

// match_against_deeplabcut: each bodypart's difference from DeepLabCut's own keypoints, reported for stage 0 to judge.
TEST(TensorRt, MatchAgainstDeepLabCut) {
  const char* model_dir = std::getenv("XSPECTATOR_DLC_MODEL");
  const char* frames_dir = std::getenv("XSPECTATOR_DLC_FRAMES");
  if (!model_dir || !frames_dir || !fs::exists(fs::path(model_dir) / "dlc_keypoints.json"))
    GTEST_SKIP() << "needs XSPECTATOR_DLC_MODEL (a model folder with dlc_keypoints.json) and XSPECTATOR_DLC_FRAMES";
  build_engine(model_dir, {Precision::fp32, 0, 0});
  TensorRtPose pose(model_dir, {Precision::fp32, 0, 0}, largest_dlc_frame(model_dir));
  pose.start();
  const auto rows = match_deeplabcut(pose, raw_of(pose), model_dir, frames_dir);
  nlohmann::json report = nlohmann::json::array();
  for (const auto& r : rows) {
    EXPECT_GT(r.frames, 0u) << r.bodypart;
    report.push_back({{"bodypart", r.bodypart}, {"frames", r.frames}, {"median_px", r.median_px},
                      {"largest_px", r.largest_px}, {"largest_likelihood", r.largest_likelihood}});
  }
  std::ofstream("trt-against-deeplabcut.json") << report.dump(2) << "\n";
  std::printf("TensorRT FP32 against DeepLabCut: %s\n", report.dump().c_str());
}
