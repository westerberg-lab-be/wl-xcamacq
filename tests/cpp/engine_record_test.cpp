// The CPU build's half of pose on the GPU (the plan's Task 5): an engine's key, file name and record
// (include/xspectator/engine.hpp), the input coming from model.json only (preflight F14), `make_pose` (preflight F13),
// and the timing and matching `xspectator-measure` does (include/xspectator/measure.hpp). The GPU's own tests, label `gpu`,
// are in pose_trt_test.cpp; the refusal through the program is in tests/test_measure_pose.py.

#include "xspectator/engine.hpp"

#include <gtest/gtest.h>

#include <algorithm>
#include <cmath>
#include <filesystem>
#include <functional>
#include <limits>
#include <set>
#include <string>
#include <thread>
#include <vector>

#include "allocations.hpp"
#include "xspectator/measure.hpp"
#include "xspectator/pose_make.hpp"

namespace fs = std::filesystem;
using namespace xspectator;

namespace {

const fs::path kGolden = fs::path(XSPECTATOR_TESTS) / "golden" / "pose-v1";

EngineKey a_key() {
  EngineKey k;
  k.model_version = "fixture@1";
  k.gpu = "NVIDIA GeForce RTX 4090 (sm_89)";
  k.tensorrt = "11.5.0.63";
  k.driver = "590.10";
  k.cuda = "13.5";
  k.precision = "fp16";
  k.input_width = 96;
  k.input_height = 64;
  k.batch = kBatch;
  return k;
}

// Each member of the key, and a change to it.
const std::vector<std::pair<std::string, std::function<void(EngineKey&)>>>& changes() {
  static const std::vector<std::pair<std::string, std::function<void(EngineKey&)>>> list = {
      {"model_version", [](EngineKey& k) { k.model_version = "fixture@2"; }},
      {"gpu", [](EngineKey& k) { k.gpu = "NVIDIA GeForce RTX 5070 Ti (sm_120)"; }},
      {"tensorrt", [](EngineKey& k) { k.tensorrt = "11.5.0.64"; }},
      {"driver", [](EngineKey& k) { k.driver = "590.11"; }},
      {"cuda", [](EngineKey& k) { k.cuda = "13.4"; }},
      {"precision", [](EngineKey& k) { k.precision = "fp32"; }},
      {"input_width", [](EngineKey& k) { k.input_width = 97; }},
      {"input_height", [](EngineKey& k) { k.input_height = 65; }},
      {"batch", [](EngineKey& k) { k.batch = 3; }},
  };
  return list;
}

}  // namespace

// the_file_name_changes_with_each_part_of_the_key
TEST(EngineRecord, TheFileNameChangesWithEachPartOfTheKey) {
  const EngineKey base = a_key();
  const std::string name = file_name(base);
  EXPECT_EQ(file_name(a_key()), name);  // the same key, the same name
  std::set<std::string> names{name};
  for (const auto& [field, change] : changes()) {
    EngineKey k = a_key();
    change(k);
    const std::string other = file_name(k);
    EXPECT_NE(other, name) << field;
    names.insert(other);
  }
  EXPECT_EQ(names.size(), changes().size() + 1);  // no two of them alike
  // A part made unreadable in the name still changes it: a space and an underscore are both '_' to read.
  EngineKey spaced = a_key(), underscored = a_key();
  spaced.gpu = "a b";
  underscored.gpu = "a_b";
  EXPECT_NE(file_name(spaced), file_name(underscored));
  for (const char c : file_name(spaced))
    EXPECT_TRUE(std::isalnum(static_cast<unsigned char>(c)) || c == '@' || c == '.' || c == '_' || c == '-') << c;
}

// describe holds every field, by its member's name, and nothing else.
TEST(EngineRecord, DescribeHoldsEveryField) {
  const EngineKey k = a_key();
  const nlohmann::json j = describe(k);
  ASSERT_EQ(j.size(), changes().size());
  EXPECT_EQ(j.at("model_version"), k.model_version);
  EXPECT_EQ(j.at("gpu"), k.gpu);
  EXPECT_EQ(j.at("tensorrt"), k.tensorrt);
  EXPECT_EQ(j.at("driver"), k.driver);
  EXPECT_EQ(j.at("cuda"), k.cuda);
  EXPECT_EQ(j.at("precision"), k.precision);
  EXPECT_EQ(j.at("input_width"), k.input_width);
  EXPECT_EQ(j.at("input_height"), k.input_height);
  EXPECT_EQ(j.at("batch"), k.batch);
  for (const auto& [field, change] : changes()) {  // each field is the member it says
    EngineKey other = a_key();
    change(other);
    EXPECT_EQ(first_difference(describe(k), describe(other)), field);
  }
}

TEST(EngineRecord, ARecordIsReadForTheFirstFieldThatDiffers) {
  const nlohmann::json want = describe(a_key());
  EXPECT_EQ(first_difference(want, want), "");
  nlohmann::json extra = want;
  extra["onnx"] = "model.onnx";  // a record may say more than the key
  EXPECT_EQ(first_difference(want, extra), "");
  nlohmann::json missing = want;
  missing.erase("driver");
  EXPECT_EQ(first_difference(want, missing), "driver");
  EXPECT_EQ(first_difference(want, nlohmann::json::parse("[1]")), "batch");  // the record's first field, by name
}

// Preflight F14: the input comes from model.json only; another is refused naming "input".
TEST(EngineChoice, AnInputOtherThanTheModelsIsRefusedByName) {
  const ModelFacts f = load_model(kGolden.string());
  const EngineChoice taken = checked(f, {Precision::fp32, 0, 0});
  EXPECT_EQ(taken.input_width, f.input_width);
  EXPECT_EQ(taken.input_height, f.input_height);
  EXPECT_EQ(checked(f, with_input({}, "96x64")).input_width, 96);
  for (const char* other : {"97x64", "96x65", "192x128"}) {
    try {
      checked(f, with_input({}, other));
      ADD_FAILURE() << other << " was taken";
    } catch (const PoseError& e) {
      EXPECT_EQ(e.field(), "input") << e.what();
      EXPECT_NE(std::string(e.what()).find("model.json"), std::string::npos) << e.what();
    }
  }
  for (const char* bad : {"96", "x64", "96x", "0x64", "96x-1", "96x64x1", "ninety"})
    EXPECT_THROW(with_input({}, bad), PoseError) << bad;
}

TEST(EngineChoice, PrecisionIsFp16OrFp32) {
  EXPECT_EQ(precision_from("fp16"), Precision::fp16);
  EXPECT_EQ(precision_from("fp32"), Precision::fp32);
  EXPECT_EQ(name(Precision::fp16), "fp16");
  EXPECT_EQ(name(Precision::fp32), "fp32");
  try {
    precision_from("int8");
    ADD_FAILURE() << "int8 was taken";
  } catch (const PoseError& e) {
    EXPECT_EQ(e.field(), "precision");
  }
  EXPECT_EQ(EngineChoice{}.precision, Precision::fp16);  // the plan's Call 11: FP16 by default
}

TEST(MakePose, EachBackEndByItsName) {
  const auto cpu = make_pose("cpu:" + kGolden.string());
  EXPECT_NE(dynamic_cast<CpuPose*>(cpu.get()), nullptr);
  const auto truth = make_pose("truth:" + (kGolden / "truth.bin").string());
  EXPECT_NE(dynamic_cast<TruthPose*>(truth.get()), nullptr);
  for (const char* bad : {"gpu:x", "cpu", "cpu:", "", "onnx:x"}) {
    try {
      make_pose(bad);
      ADD_FAILURE() << "'" << bad << "' was taken";
    } catch (const PoseError& e) {
      EXPECT_EQ(e.field(), "pose") << bad;
    }
  }
}

// The C++ half of test_a_gpu_back_end_in_a_cpu_build_refuses_by_name: make_pose itself, which both programs call.
TEST(MakePose, TensorRtInACpuBuildRefusesByName) {
  if (kGpuBuild) GTEST_SKIP() << "a GPU build: TensorRT is here";
  try {
    make_pose("tensorrt:" + kGolden.string());
    ADD_FAILURE() << "a CPU build made a TensorRT back end";
  } catch (const PoseError& e) {
    EXPECT_EQ(e.field(), "XSPECTATOR_GPU");
    EXPECT_NE(std::string(e.what()).find("XSPECTATOR_GPU"), std::string::npos) << e.what();
  }
}

TEST(Measure, NearestRankIsTheSmallestValueAtOrAboveTheShare) {
  std::vector<double> v;
  for (int i = 1000; i >= 1; --i) v.push_back(i);  // 1..1000, unsorted
  EXPECT_EQ(nearest_rank(v, 0.5), 500);
  EXPECT_EQ(nearest_rank(v, 0.99), 990);
  EXPECT_EQ(nearest_rank(v, 0.999), 999);
  EXPECT_EQ(nearest_rank(v, 1.0), 1000);
  EXPECT_EQ(nearest_rank({7.0}, 0.999), 7.0);
  EXPECT_EQ(nearest_rank({}, 0.5), 0.0);
}

namespace {

// A back end that asks the heap for memory in every run, on the thread that runs it, or on another thread.
class Allocating final : public Pose {
 public:
  explicit Allocating(bool on_another_thread) : another_(on_another_thread), facts_(load_model(kGolden.string())) {}
  const ModelFacts& facts() const noexcept override { return facts_; }
  void start() override {}
  bool run(std::uint64_t, std::span<const FrameRef, kSlots>, std::span<Keypoint> out) noexcept override {
    out[0].x = std::numeric_limits<float>::quiet_NaN();  // one keypoint of the set not measured
    // `operator new` called, not a new-expression, which the compiler may leave out with its delete.
    if (another_) {
      std::thread([] {  // a hundred on the worker
        for (int i = 0; i < 100; ++i) ::operator delete(::operator new(8));
      }).join();
    } else {
      ::operator delete(::operator new(8));
    }
    return true;
  }

 private:
  bool another_;
  ModelFacts facts_;
};

}  // namespace

// What xspectator-measure reports as "allocations after start" is what the thread running pose asked for, per timed set.
TEST(Measure, TimingCountsWhatThePoseThreadAllocates) {
  TruthPose truth((kGolden / "truth.bin").string(), 0.5, 1);
  truth.start();
  const Timing quiet = time_pose(truth, {192, 120}, 3, 0);
  EXPECT_EQ(quiet.allocations, 0u);
  EXPECT_EQ(quiet.ms.size(), 3u);
  EXPECT_EQ(quiet.failed, 0u);
  EXPECT_EQ(quiet.not_measured, 0u);

  Allocating here(false);
  const Timing loud = time_pose(here, {64, 48}, 25, 5);
  EXPECT_EQ(loud.allocations, 25u);  // the timed sets only, not the warm-up
  EXPECT_EQ(loud.ms.size(), 25u);
  EXPECT_EQ(loud.not_measured, 1u);
  EXPECT_LE(loud.median, loud.p99);
  EXPECT_LE(loud.p99, loud.p999);
  EXPECT_LE(loud.p999, loud.max);

  Allocating elsewhere(true);
  const Timing other = time_pose(elsewhere, {64, 48}, 10, 0);
  // std::thread asks a few times on the calling thread (three in libc++); the worker's hundred a set are not counted.
  EXPECT_LT(other.allocations, 10u * 100u);
  EXPECT_THROW(time_pose(truth, {192, 120}, 0, 0), PoseError);
}

TEST(Measure, TheGoldenMatchHoldsTheCpuStandInAndCatchesADifference) {
  CpuPose cpu(kGolden.string(), 1);
  cpu.start();
  const RawOutputs raw = [&](int slot) {
    const auto r = cpu.raw(slot);
    return std::pair{r.heatmaps, r.locrefs};
  };
  const GoldenMatch m = match_golden(cpu, raw, kGolden.string());
  EXPECT_TRUE(m.within_tolerance()) << m.heatmap_worst << " " << m.locref_worst;
  EXPECT_EQ(m.compared, kSlots * (cpu.facts().heatmap_floats() + cpu.facts().locref_floats()));
  EXPECT_LT(m.keypoint_px_largest, 0.01);

  // The same outputs, one value off by more than the tolerance: not within it.
  std::vector<float> heat;
  const RawOutputs off = [&](int slot) {
    const auto r = cpu.raw(slot);
    heat.assign(r.heatmaps.begin(), r.heatmaps.end());
    if (slot == 2) heat[5] += 0.01f;
    return std::pair{std::span<const float>(heat), r.locrefs};
  };
  const GoldenMatch bad = match_golden(cpu, off, kGolden.string());
  EXPECT_FALSE(bad.within_tolerance());
  EXPECT_NEAR(bad.heatmap_largest, 0.01, 1e-4);

  // At the tolerance's edge, on the largest value, where its relative part counts most: half of it holds, twice not.
  const auto first = cpu.raw(0).heatmaps;
  const std::size_t at = static_cast<std::size_t>(
      std::max_element(first.begin(), first.end(), [](float a, float b) { return std::abs(a) < std::abs(b); }) -
      first.begin());
  const auto nudged = [&](double share) {
    const RawOutputs by = [&, share](int slot) {
      const auto r = cpu.raw(slot);
      heat.assign(r.heatmaps.begin(), r.heatmaps.end());
      if (slot == 0) heat[at] += static_cast<float>(share * (1e-4 + 1e-3 * std::abs(heat[at])));
      return std::pair{std::span<const float>(heat), r.locrefs};
    };
    return match_golden(cpu, by, kGolden.string());
  };
  ASSERT_GT(std::abs(first[at]), 0.3f);  // large enough that the relative part is most of the tolerance
  EXPECT_TRUE(nudged(0.5).within_tolerance());
  const GoldenMatch twice = nudged(2.0);
  EXPECT_FALSE(twice.within_tolerance());
  EXPECT_NEAR(twice.heatmap_worst, 2.0, 0.05);
}

TEST(Measure, TheFormulaFrameIsTheGoldenFilesOne) {
  const auto f = formula_frame({1920, 1200});
  ASSERT_EQ(f.size(), 1920u * 1200u);
  EXPECT_EQ(f[0], 0);
  EXPECT_EQ(f[1], 7);
  EXPECT_EQ(f[1920], 13);
  const std::int64_t x = 1919, y = 1199;
  EXPECT_EQ(f[static_cast<std::size_t>(y * 1920 + x)], static_cast<std::uint8_t>((x * 7 + y * 13 + (x * y) % 61) % 256));
}
