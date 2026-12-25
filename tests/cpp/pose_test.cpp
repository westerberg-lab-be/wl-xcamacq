// Pose in C++ (include/xspectator/pose.hpp), held to the golden files of tests/golden/pose-v1/: PyTorch's own outputs of
// the fixture network, and the numpy judge's preprocessing and keypoints (tools/make_fixture_net.py,
// wl_xspectator/poseref.py). The Python halves of the shared tests are in tests/test_pose.py.

#include "xspectator/pose.hpp"

#include <gtest/gtest.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <functional>
#include <limits>
#include <random>
#include <string>
#include <vector>

#include <nlohmann/json.hpp>

#include "allocations.hpp"

namespace fs = std::filesystem;
using namespace xspectator;
using Json = nlohmann::json;

namespace {

const fs::path kGolden = fs::path(XSPECTATOR_TESTS) / "golden" / "pose-v1";
constexpr int kFrameW = 192, kFrameH = 120;  // inputs.bin's frames
constexpr int kBigW = 1920, kBigH = 1200;    // the example camera's size, literal (preflight F10)

std::vector<char> read(const fs::path& path) {
  std::ifstream in(path, std::ios::binary);
  return {std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>()};
}

std::vector<float> floats(const fs::path& path) {
  const auto bytes = read(path);
  std::vector<float> out(bytes.size() / 4);
  std::memcpy(out.data(), bytes.data(), out.size() * 4);  // little-endian, as every machine this builds on
  return out;
}

std::vector<std::uint8_t> frames() {
  const auto bytes = read(kGolden / "inputs.bin");
  return {bytes.begin(), bytes.end()};
}

// The 1920 x 1200 frame tools/make_fixture_net.py's big_frame() makes from the same formula.
std::vector<std::uint8_t> big_frame() {
  std::vector<std::uint8_t> out(static_cast<std::size_t>(kBigW) * kBigH);
  for (std::int64_t y = 0; y < kBigH; ++y)
    for (std::int64_t x = 0; x < kBigW; ++x)
      out[static_cast<std::size_t>(y * kBigW + x)] = static_cast<std::uint8_t>((x * 7 + y * 13 + (x * y) % 61) % 256);
  return out;
}

std::array<FrameRef, kSlots> golden_frames(const std::vector<std::uint8_t>& pixels) {
  std::array<FrameRef, kSlots> out;
  const std::size_t one = static_cast<std::size_t>(kFrameW) * kFrameH;
  for (std::size_t k = 0; k < kSlots; ++k)
    out[k] = {std::span<const std::uint8_t>(pixels).subspan(k * one, one), kFrameW, kFrameH, true};
  return out;
}

Json keypoints_json() {
  const auto text = read(kGolden / "keypoints.json");
  return Json::parse(text.begin(), text.end());
}

bool not_measured(const Keypoint& p) { return std::isnan(p.x) && std::isnan(p.y) && p.likelihood == 0.0f; }

// A copy of the golden model folder whose model.json `change` edits; removed with the object.
struct EditedModel {
  fs::path dir;
  template <typename F>
  explicit EditedModel(F change) {
    dir = fs::temp_directory_path() / ("xspectator-model-" + std::to_string(std::random_device{}()));
    fs::create_directories(dir);
    fs::copy_file(kGolden / "model.onnx", dir / "model.onnx");
    const auto text = read(kGolden / "model.json");
    Json j = Json::parse(text.begin(), text.end());
    change(j);
    std::ofstream(dir / "model.json") << j.dump(2);
  }
  ~EditedModel() { fs::remove_all(dir); }
};

// A truth file of the contract (docs/contracts/truth.md), written here as Python's truth.encode writes it.
void write_truth(const fs::path& path, std::uint64_t first_trigger, const std::array<SlotKeypoints, kSlots>& slots,
                 const std::vector<std::array<float, 3>>& records) {
  Json header = {{"first_trigger", first_trigger}, {"sets", 0}, {"slots", Json::array()}};
  std::size_t k = 0;
  for (const auto& s : slots) {
    header["slots"].push_back({{"role", s.role}, {"keypoints", s.names}});
    k += s.names.size();
  }
  header["sets"] = records.size() / std::max<std::size_t>(k, 1);
  const std::string text = header.dump();
  std::ofstream out(path, std::ios::binary);
  const std::uint32_t length = static_cast<std::uint32_t>(text.size());
  const std::uint16_t version = 2, reserved = 0;
  out.write("XSTR", 4);
  out.write(reinterpret_cast<const char*>(&version), 2);
  out.write(reinterpret_cast<const char*>(&reserved), 2);
  out.write(reinterpret_cast<const char*>(&length), 4);
  out.write(text.data(), static_cast<std::streamsize>(text.size()));
  const std::array<float, 6> no_head = [] {
    std::array<float, 6> head{};
    head.fill(std::numeric_limits<float>::quiet_NaN());
    return head;
  }();
  std::size_t written = 0;
  for (const auto& r : records) {
    const std::uint8_t tail[4] = {static_cast<std::uint8_t>(r[2] > 0 ? 1 : 0), 0, 0, 0};
    out.write(reinterpret_cast<const char*>(&r[0]), 4);
    out.write(reinterpret_cast<const char*>(&r[1]), 4);
    out.write(reinterpret_cast<const char*>(tail), 4);
    if (++written % k == 0) out.write(reinterpret_cast<const char*>(no_head.data()), sizeof no_head);
  }
}

std::array<SlotKeypoints, kSlots> two_each() {
  std::array<SlotKeypoints, kSlots> slots;
  const char* roles[] = {"face_left", "face_right", "body_left", "body_right", "face_front"};
  for (std::size_t k = 0; k < kSlots; ++k) slots[k] = {roles[k], {"a", "b"}, {}};
  return slots;
}

}  // namespace

// test_cpu_pose_matches_the_golden_network_outputs: every heatmap and location refinement ONNX Runtime gives for the
// golden frames is within 1e-4 + 1e-3 x |PyTorch's|, and the keypoints of `run` are the judge's from those outputs.
TEST(PoseGolden, CpuPoseMatchesTheGoldenNetworkOutputs) {
  CpuPose pose(kGolden.string(), 1);
  pose.start();
  const auto pixels = frames();
  const auto in = golden_frames(pixels);
  std::vector<Keypoint> out(pose.facts().keypoints());
  ASSERT_TRUE(pose.run(0, in, out));

  const auto heat = floats(kGolden / "heatmaps.bin"), loc = floats(kGolden / "locrefs.bin");
  const auto& f = pose.facts();
  ASSERT_EQ(heat.size(), kSlots * f.heatmap_floats());
  ASSERT_EQ(loc.size(), kSlots * f.locref_floats());
  std::size_t compared = 0;
  for (int k = 0; k < kBatch; ++k) {
    const auto raw = pose.raw(k);
    ASSERT_EQ(raw.heatmaps.size(), f.heatmap_floats());
    ASSERT_EQ(raw.locrefs.size(), f.locref_floats());
    for (std::size_t i = 0; i < raw.heatmaps.size(); ++i, ++compared) {
      const float want = heat[k * f.heatmap_floats() + i];
      ASSERT_LE(std::abs(raw.heatmaps[i] - want), 1e-4 + 1e-3 * std::abs(want)) << "heatmap " << k << ":" << i;
    }
    for (std::size_t i = 0; i < raw.locrefs.size(); ++i, ++compared) {
      const float want = loc[k * f.locref_floats() + i];
      ASSERT_LE(std::abs(raw.locrefs[i] - want), 1e-4 + 1e-3 * std::abs(want)) << "locref " << k << ":" << i;
    }
  }
  EXPECT_EQ(compared, kSlots * (f.heatmap_floats() + f.locref_floats()));

  // The whole path: the network's outputs here differ from PyTorch's by far less than the peaks' margins
  // (make_fixture_net prints the smallest), so the keypoints are the judge's to within the locref's difference.
  const Json want = keypoints_json();
  std::size_t i = 0;
  for (const auto& slot : want["slots"])
    for (const auto& p : slot["keypoints"]) {
      EXPECT_NEAR(out[i].x, p[0].get<double>(), 0.01) << i;
      EXPECT_NEAR(out[i].y, p[1].get<double>(), 0.01) << i;
      EXPECT_NEAR(out[i].likelihood, p[2].get<double>(), 1e-4) << i;
      ++i;
    }
  EXPECT_EQ(i, out.size());
}

// test_cpp_and_python_make_the_same_keypoints (C++ half): from the golden heatmaps, C++ gives the judge's keypoints
// to 1e-4 px and 1e-6 in likelihood.
TEST(PoseGolden, CppAndPythonMakeTheSameKeypoints) {
  const ModelFacts f = load_model(kGolden.string());
  const auto heat = floats(kGolden / "heatmaps.bin"), loc = floats(kGolden / "locrefs.bin");
  const Json want = keypoints_json();
  ASSERT_EQ(want["frame"][0].get<int>(), kFrameW);
  ASSERT_EQ(want["frame"][1].get<int>(), kFrameH);
  std::size_t compared = 0;
  for (int k = 0; k < kBatch; ++k) {
    const auto& slot = want["slots"][static_cast<std::size_t>(k)];
    ASSERT_EQ(slot["role"].get<std::string>(), f.slots[static_cast<std::size_t>(k)].role);
    ASSERT_EQ(slot["names"].get<std::vector<std::string>>(), f.slots[static_cast<std::size_t>(k)].names);
    std::vector<Keypoint> out(f.slots[static_cast<std::size_t>(k)].names.size());
    to_keypoints(std::span<const float>(heat).subspan(k * f.heatmap_floats(), f.heatmap_floats()),
                 std::span<const float>(loc).subspan(k * f.locref_floats(), f.locref_floats()), f, k,
                 {kFrameW, kFrameH}, out);
    for (std::size_t i = 0; i < out.size(); ++i, ++compared) {
      const auto& p = slot["keypoints"][i];
      EXPECT_NEAR(out[i].x, p[0].get<double>(), 1e-4) << k << ":" << i;
      EXPECT_NEAR(out[i].y, p[1].get<double>(), 1e-4) << k << ":" << i;
      EXPECT_NEAR(out[i].likelihood, p[2].get<double>(), 1e-6) << k << ":" << i;
    }
  }
  EXPECT_EQ(compared, f.keypoints());
}

// test_preprocessing_matches_the_judge (C++ half): within 1e-6 of numpy's, at the network's own size (no resize), at
// the small camera's (192 x 120, halved and padded), doubled from 48 x 32, and at the example camera's (1920 x 1200,
// by its formula).
TEST(PoseGolden, PreprocessingMatchesTheJudge) {
  const ModelFacts f = load_model(kGolden.string());
  const auto check = [&](const FrameRef& frame, std::span<const float> want, const char* what) {
    std::vector<float> got(f.input_floats());
    preprocess(frame, f, got);
    ASSERT_EQ(want.size(), got.size()) << what;
    for (std::size_t i = 0; i < got.size(); ++i) ASSERT_NEAR(got[i], want[i], 1e-6) << what << " at " << i;
  };
  const auto pixels = frames();
  const auto small = floats(kGolden / "preprocessed_192x120.bin");
  const auto in = golden_frames(pixels);
  for (std::size_t k = 0; k < kSlots; ++k)
    check(in[k], std::span<const float>(small).subspan(k * f.input_floats(), f.input_floats()), "192 x 120");

  std::vector<std::uint8_t> crop;  // frame 0's top-left 96 x 64
  for (int y = 0; y < f.input_height; ++y)
    for (int x = 0; x < f.input_width; ++x) crop.push_back(pixels[static_cast<std::size_t>(y * kFrameW + x)]);
  check({crop, static_cast<std::uint16_t>(f.input_width), static_cast<std::uint16_t>(f.input_height), true},
        floats(kGolden / "preprocessed_96x64.bin"), "96 x 64");

  std::vector<std::uint8_t> up;  // frame 0's top-left 48 x 32, doubled: the edges clamp
  for (int y = 0; y < 32; ++y)
    for (int x = 0; x < 48; ++x) up.push_back(pixels[static_cast<std::size_t>(y * kFrameW + x)]);
  check({up, 48, 32, true}, floats(kGolden / "preprocessed_48x32.bin"), "48 x 32");

  const auto big = big_frame();
  check({big, kBigW, kBigH, true}, floats(kGolden / "preprocessed_1920x1200.bin"), "1920 x 1200");

  // A frame whose pixels are not width x height is never read: the input is NaN.
  std::vector<float> got(f.input_floats());
  preprocess({std::span<const std::uint8_t>(big).first(100), kBigW, kBigH, true}, f, got);
  EXPECT_TRUE(std::all_of(got.begin(), got.end(), [](float v) { return std::isnan(v); }));
}

// test_a_peak_placed_at_a_known_place_is_found_there (C++ half): one peak at 20 places, each with a location
// refinement of a known offset, under both of DeepLabCut's likelihood settings, at two frame sizes. The cited formula
// (models/predictors/single_predictor.py, data/postprocessor.py RescaleAndOffset):
//   x = (cell_x * stride + stride / 2 + locref_x * locref_std) * (frame width / resized width), and so for y.
TEST(Keypoints, APeakPlacedAtAKnownPlaceIsFoundThere) {
  ModelFacts f = load_model(kGolden.string());
  const std::size_t cells = static_cast<std::size_t>(f.heatmap_width) * f.heatmap_height;
  for (const bool sigmoid : {true, false}) {
    f.apply_sigmoid = sigmoid;
    f.clip_scores = !sigmoid;  // the class's defaults, then the head config's (config/base/head_bodyparts.yaml)
    // Each size with its factors back, worked by hand: s = min(64 / h, 96 / w); the image becomes int(w s) x int(h s).
    // The third scales x and y back differently: s = 0.96, 100 x 60 becomes 96 x 57 (57.6 truncated).
    struct Case {
      Scale size;
      double back_x, back_y;
    };
    for (const Case& c : {Case{{kFrameW, kFrameH}, 2.0, 2.0}, Case{{kBigW, kBigH}, 20.0, 20.0},
                          Case{{100, 60}, 100.0 / 96, 60.0 / 57}}) {
      const Scale size = c.size;
      const Resized r = resized(size, f);
      ASSERT_DOUBLE_EQ(r.scale_x, c.back_x);
      ASSERT_DOUBLE_EQ(r.scale_y, c.back_y);
      for (int place = 0; place < 20; ++place) {
        const int slot = place % kBatch;
        const auto& s = f.slots[static_cast<std::size_t>(slot)];
        const std::size_t which = static_cast<std::size_t>(place) % s.names.size();
        const auto channel = static_cast<std::size_t>(s.channels[which]);
        const int cx = (place * 5) % f.heatmap_width, cy = (place * 3) % f.heatmap_height;
        const double dx = -3.8 + 0.4 * place, dy = 3.7 - 0.37 * place;  // px, inside a cell of 8
        std::vector<float> heat(f.heatmap_floats(), -2.0f), loc(f.locref_floats(), 0.25f);
        const std::size_t at = static_cast<std::size_t>(cy) * f.heatmap_width + cx;
        heat[channel * cells + at] = 1.5f;
        heat[channel * cells + (at + 1) % cells] = 1.25f;  // a runner-up next to it, never chosen
        loc[2 * channel * cells + at] = static_cast<float>(dx / f.locref_scale);
        loc[(2 * channel + 1) * cells + at] = static_cast<float>(dy / f.locref_scale);
        std::vector<Keypoint> out(s.names.size());
        to_keypoints(heat, loc, f, slot, size, out);
        const double locx = static_cast<double>(static_cast<float>(dx / f.locref_scale)) * f.locref_scale;
        const double locy = static_cast<double>(static_cast<float>(dy / f.locref_scale)) * f.locref_scale;
        const double want_x = (cx * f.stride + f.stride / 2 + locx) * c.back_x;
        const double want_y = (cy * f.stride + f.stride / 2 + locy) * c.back_y;
        EXPECT_NEAR(out[which].x, want_x, 1e-3) << "place " << place << " sigmoid " << sigmoid;
        EXPECT_NEAR(out[which].y, want_y, 1e-3) << "place " << place << " sigmoid " << sigmoid;
        const float want_l = sigmoid ? 1.0f / (1.0f + std::exp(-1.5f)) : 1.0f;  // 1.5 clipped to 1
        EXPECT_FLOAT_EQ(out[which].likelihood, want_l) << "place " << place;
        // Every other keypoint of the slot sees only the flat -2: its first cell, and its own score.
        for (std::size_t i = 0; i < out.size(); ++i)
          if (s.channels[i] != s.channels[which]) {
            EXPECT_NEAR(out[i].x, (f.stride / 2 + 0.25 * f.locref_scale) * c.back_x, 1e-3);
            EXPECT_NEAR(out[i].y, (f.stride / 2 + 0.25 * f.locref_scale) * c.back_y, 1e-3);
            EXPECT_FLOAT_EQ(out[i].likelihood, sigmoid ? 1.0f / (1.0f + std::exp(2.0f)) : 0.0f);
          }
      }
    }
  }
}

TEST(Keypoints, ANanChannelOrAWrongSizeIsNotMeasured) {
  const ModelFacts f = load_model(kGolden.string());
  std::vector<float> heat(f.heatmap_floats(), 0.0f), loc(f.locref_floats(), 0.0f);
  heat[static_cast<std::size_t>(f.slots[0].channels[1]) * f.heatmap_width * f.heatmap_height + 7] = std::nanf("");
  std::vector<Keypoint> out(f.slots[0].names.size());
  to_keypoints(heat, loc, f, 0, {kFrameW, kFrameH}, out);
  EXPECT_FALSE(not_measured(out[0]));
  EXPECT_TRUE(not_measured(out[1]));
  to_keypoints(std::span<const float>(heat).first(10), loc, f, 0, {kFrameW, kFrameH}, out);
  EXPECT_TRUE(std::all_of(out.begin(), out.end(), not_measured));
  to_keypoints(heat, loc, f, 0, {0, 0}, out);
  EXPECT_TRUE(std::all_of(out.begin(), out.end(), not_measured));
}

// test_an_absent_frame_gives_nan_and_zero: both back ends, the absent slot only.
TEST(Pose, AnAbsentFrameGivesNanAndZero) {
  CpuPose cpu(kGolden.string(), 1);
  TruthPose truth((kGolden / "truth.bin").string(), 0.0, 1);
  const auto pixels = frames();
  for (Pose* pose : std::initializer_list<Pose*>{&cpu, &truth}) {
    pose->start();
    auto in = golden_frames(pixels);
    in[1].present = false;
    std::vector<Keypoint> out(pose->facts().keypoints());
    ASSERT_TRUE(pose->run(0, in, out));
    for (std::size_t k = 0; k < kSlots; ++k) {
      const auto& f = pose->facts();
      for (std::size_t i = 0; i < f.slots[k].names.size(); ++i) {
        const Keypoint& p = out[f.offset(static_cast<int>(k)) + i];
        EXPECT_EQ(not_measured(p), k == 1) << pose->facts().name << " slot " << k << " keypoint " << i;
      }
    }
  }
}

TEST(Pose, ARunThatFailsLeavesEverythingNotMeasured) {
  CpuPose cpu(kGolden.string(), 1);
  const auto pixels = frames();
  const auto in = golden_frames(pixels);
  std::vector<Keypoint> out(cpu.facts().keypoints(), Keypoint{1, 2, 3});
  EXPECT_FALSE(cpu.run(0, in, out));  // before start
  EXPECT_TRUE(std::all_of(out.begin(), out.end(), not_measured));
  cpu.start();
  std::vector<Keypoint> short_out(3, Keypoint{1, 2, 3});
  EXPECT_FALSE(cpu.run(0, in, short_out));
  EXPECT_TRUE(std::all_of(short_out.begin(), short_out.end(), not_measured));
}

// test_a_model_folder_missing_a_field_is_refused_by_name (C++ half): every field, one at a time.
TEST(ModelFile, AMissingFieldIsRefusedByName) {
  const auto text = read(kGolden / "model.json");
  const Json golden = Json::parse(text.begin(), text.end());
  std::size_t fields = 0;
  for (const auto& [key, value] : golden.items()) {
    ++fields;
    EditedModel model([&](Json& j) { j.erase(key); });
    try {
      load_model(model.dir.string());
      ADD_FAILURE() << "a model.json without '" << key << "' was taken";
    } catch (const PoseError& e) {
      EXPECT_EQ(e.field(), key);
      EXPECT_NE(std::string(e.what()).find("'" + key + "' is missing"), std::string::npos) << e.what();
    }
  }
  EXPECT_EQ(fields, 20u);  // the contract's fields
}

TEST(ModelFile, AWrongValueIsRefusedByName) {
  const std::vector<std::pair<std::string, std::function<void(Json&)>>> cases = {
      {"stride", [](Json& j) { j["stride"] = -8; }},
      {"input_width", [](Json& j) { j["input_width"] = 96.5; }},
      {"channels", [](Json& j) { j["channels"] = 2; }},
      {"mean", [](Json& j) { j["mean"] = {0.5, 0.5}; }},
      {"std", [](Json& j) { j["std"][1] = 0; }},
      {"clip_scores", [](Json& j) { j["apply_sigmoid"] = false; j["clip_scores"] = false; }},
      {"onnx_from", [](Json& j) { j["onnx_from"] = "somewhere"; }},
      {"starting_model", [](Json& j) { j["starting_model"] = ""; }},
      {"slots", [](Json& j) { j["slots"].erase(3); }},
      {"slots[1].role", [](Json& j) { j["slots"][1]["role"] = "face_left"; }},
      {"slots[2].keypoints", [](Json& j) { j["slots"][2]["keypoints"].push_back("tail"); }},
      {"bodyparts", [](Json& j) { j["bodyparts"].push_back("nose"); }},
      {"bodyparts[0]", [](Json& j) { j["bodyparts"][0] = "a_name_of_seventeen"; }},
      {"version", [](Json& j) { j["version"] = std::string(60, 'v'); }},
      {"extra", [](Json& j) { j["extra"] = 1; }},
  };
  for (const auto& [field, change] : cases) {
    EditedModel model(change);
    try {
      load_model(model.dir.string());
      ADD_FAILURE() << "a model.json with a wrong '" << field << "' was taken";
    } catch (const PoseError& e) {
      EXPECT_EQ(e.field(), field) << e.what();
    }
  }
}

TEST(ModelFile, AnOnnxFileThatDisagreesWithModelJsonIsRefusedAtStart) {
  EditedModel model([](Json& j) { j["heatmap_width"] = 14; });
  CpuPose pose(model.dir.string(), 1);
  try {
    pose.start();
    ADD_FAILURE() << "an ONNX file of another heatmap size was taken";
  } catch (const PoseError& e) {
    EXPECT_EQ(e.field(), "model.onnx");
    EXPECT_NE(std::string(e.what()).find("heatmap"), std::string::npos) << e.what();
  }
}

// The golden truth file, written by Python's truth.encode, read here: every number, the hidden one, first_trigger.
TEST(TruthPose, ReadsTheGoldenTruthFile) {
  TruthPose pose((kGolden / "truth.bin").string(), 0.0, 1);
  EXPECT_EQ(pose.first_trigger(), 7u);
  const auto& f = pose.facts();
  ASSERT_EQ(f.keypoints(), 17u);
  EXPECT_EQ(f.slots[2].role, "body_left");
  EXPECT_EQ(f.slots[3].names, (std::vector<std::string>{"hand_r", "hand_l"}));
  pose.start();
  const auto pixels = frames();
  const auto in = golden_frames(pixels);
  std::vector<Keypoint> out(f.keypoints());
  for (std::uint64_t set = 0; set < 3; ++set) {
    ASSERT_TRUE(pose.run(set, in, out));
    for (std::size_t i = 0; i < out.size(); ++i) {
      const float n = static_cast<float>(set * 17 + i);
      EXPECT_EQ(out[i].x, n * 1.5f + 10.25f);
      EXPECT_EQ(out[i].y, n * -0.75f + 100.5f);
      EXPECT_EQ(out[i].likelihood, (set == 1 && i == 2) ? TruthPose::kHidden : TruthPose::kVisible);
    }
  }
  EXPECT_FALSE(pose.run(3, in, out));  // past the file's end
  EXPECT_TRUE(std::all_of(out.begin(), out.end(), not_measured));
}

TEST(TruthPose, ADamagedTruthFileIsRefusedByName) {
  const auto bytes = read(kGolden / "truth.bin");
  const fs::path path = fs::temp_directory_path() / ("xspectator-truth-" + std::to_string(std::random_device{}()));
  const auto refused = [&](std::vector<char> data, const std::string& field) {
    std::ofstream(path, std::ios::binary).write(data.data(), static_cast<std::streamsize>(data.size()));
    try {
      TruthPose pose(path.string(), 0.0, 1);
      pose.start();
      ADD_FAILURE() << "taken with a bad " << field;
    } catch (const PoseError& e) {
      EXPECT_EQ(e.field(), field) << e.what();
    }
  };
  auto magic = bytes;
  magic[0] = 'Y';
  refused(magic, "magic");
  auto version = bytes;
  version[4] = 1;  // the version before
  refused(version, "version");
  refused(std::vector<char>(bytes.begin(), bytes.end() - 1), "records");
  auto visible = bytes;
  visible.at(visible.size() - 28) = 2;  // the last keypoint's visible byte, before the set's head
  refused(visible, "record 2");
  auto head = bytes;
  const float nan = std::numeric_limits<float>::quiet_NaN();
  std::memcpy(&head.at(head.size() - 4), &nan, 4);  // a tilt not known beside five numbers that are
  refused(head, "head");
  fs::remove(path);
}

// truth_pose_adds_the_asked_noise: sigma within 5% of noise_px over 10,000 sets, seed 1, and centered on the truth.
TEST(TruthPose, AddsTheAskedNoise) {
  const fs::path path = fs::temp_directory_path() / ("xspectator-noise-" + std::to_string(std::random_device{}()));
  const auto slots = two_each();
  constexpr std::size_t kSets = 10'000, kPer = 2 * kSlots;
  std::vector<std::array<float, 3>> records;
  for (std::size_t s = 0; s < kSets; ++s)
    for (std::size_t i = 0; i < kPer; ++i)
      records.push_back({100.0f + static_cast<float>(i), 50.0f + static_cast<float>(s % 97), 1.0f});
  write_truth(path, 0, slots, records);
  const double noise = 0.5;
  TruthPose pose(path.string(), noise, 1);
  pose.start();
  const std::vector<std::uint8_t> pixels(1);
  std::array<FrameRef, kSlots> in;
  for (auto& frame : in) frame.present = true;
  std::vector<Keypoint> out(kPer);
  double sum = 0, sum2 = 0;
  std::size_t n = 0;
  for (std::size_t s = 0; s < kSets; ++s) {
    ASSERT_TRUE(pose.run(s, in, out));
    for (std::size_t i = 0; i < kPer; ++i) {
      for (const double d : {out[i].x - records[s * kPer + i][0], out[i].y - records[s * kPer + i][1]}) {
        sum += d;
        sum2 += d * d;
        ++n;
      }
    }
  }
  const double mean = sum / n, sigma = std::sqrt(sum2 / n - mean * mean);
  EXPECT_NEAR(sigma, noise, 0.05 * noise);
  EXPECT_NEAR(mean, 0.0, 0.01);
  fs::remove(path);
}

// truth_pose_allocates_nothing_after_start: 10,000 sets, not one heap allocation.
TEST(TruthPose, AllocatesNothingAfterStart) {
  const fs::path path = fs::temp_directory_path() / ("xspectator-alloc-" + std::to_string(std::random_device{}()));
  std::vector<std::array<float, 3>> records(10'000 * 2 * kSlots, {1.0f, 2.0f, 1.0f});
  write_truth(path, 0, two_each(), records);
  TruthPose pose(path.string(), 0.5, 1);
  pose.start();
  std::array<FrameRef, kSlots> in;
  for (auto& frame : in) frame.present = true;
  in[2].present = false;
  std::vector<Keypoint> out(2 * kSlots);
  std::size_t ok = 0;
  {
    CountAllocations counting;
    for (std::uint64_t s = 0; s < 10'000; ++s) ok += pose.run(s, in, out) ? 1 : 0;
    EXPECT_EQ(counting.count(), 0u);
  }
  EXPECT_EQ(ok, 10'000u);
  fs::remove(path);
}
