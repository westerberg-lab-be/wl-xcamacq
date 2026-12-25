// xspectator-measure: times and matches pose's back ends (include/xspectator/measure.hpp). A tool's; never in a session.
//
//   xspectator-measure pose  --engine cpu|tensorrt --model DIR --size WxH --sets N --warmup W [--precision fp16|fp32]
//                         [--threads T] [--device D]
//   xspectator-measure match --engine cpu|tensorrt --model DIR --golden DIR [--precision fp16|fp32] [--threads T]
//                         [--device D]
//   xspectator-measure about
//
// `about` prints what the program was built with: {"built_with_gpu": true|false}.
// `pose` runs `--warmup` sets untimed and then `--sets` timed, a set's frames of `--size` each (the camera file's size,
// preflight F10), and prints one JSON object: what ran, the times in ms (median, 99%, 99.9%, largest) and the heap
// allocations of the thread that ran pose. `tools/measure_pose.py` writes the record from it.
// `match --golden DIR` takes tests/golden/pose-v1/'s layout (PyTorch's outputs, Task 4's tolerance) or, when DIR holds
// no `heatmaps.bin`, the frames of `--model`'s `dlc_keypoints.json` (8-bit PGM), and reports each bodypart's
// difference from DeepLabCut's own for stage 0 to judge.
//
// The CPU stand-in runs FP32 only. In a build without XSPECTATOR_GPU, `--engine tensorrt` exits 1 saying so.
// Exit 0 done, 1 refused (the reason on stderr), 2 a wrong command line. Later tasks add subcommands.

#include <algorithm>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <stdexcept>
#include <string>

#include <nlohmann/json.hpp>

#include "xspectator/engine.hpp"
#include "xspectator/measure.hpp"
#include "xspectator/pose_make.hpp"
#ifdef XSPECTATOR_GPU
#include "xspectator/pose_trt.hpp"
#endif

namespace {

using namespace xspectator;
using Json = nlohmann::json;

constexpr const char* kUsage =
    "usage: xspectator-measure pose --engine cpu|tensorrt --model DIR --size WxH --sets N --warmup W "
    "[--precision fp16|fp32] [--threads T] [--device D]\n"
    "       xspectator-measure match --engine cpu|tensorrt --model DIR --golden DIR [--precision fp16|fp32] "
    "[--threads T] [--device D]\n"
    "       xspectator-measure about\n";

struct Usage : std::runtime_error {
  using std::runtime_error::runtime_error;
};

struct Args {
  std::map<std::string, std::string> values;
  const std::string& need(const std::string& key) const {
    const auto it = values.find(key);
    if (it == values.end()) throw Usage("--" + key + " is required");
    return it->second;
  }
  std::string get(const std::string& key, const std::string& otherwise) const {
    const auto it = values.find(key);
    return it == values.end() ? otherwise : it->second;
  }
  int whole(const std::string& key, const std::string& otherwise) const {
    const std::string text = otherwise.empty() ? need(key) : get(key, otherwise);
    try {
      std::size_t used = 0;
      const int v = std::stoi(text, &used);
      if (used == text.size()) return v;
    } catch (const std::exception&) {
    }
    throw Usage("--" + key + " must be a whole number, not '" + text + "'");
  }
};

Args parse(int argc, char** argv, int from, std::initializer_list<const char*> known) {
  Args args;
  for (int i = from; i < argc; i += 2) {
    std::string key = argv[i];
    if (key.rfind("--", 0) != 0 || i + 1 >= argc) throw Usage("expected --name value, at '" + key + "'");
    key = key.substr(2);
    if (std::find_if(known.begin(), known.end(), [&](const char* k) { return key == k; }) == known.end())
      throw Usage("unknown option --" + key);
    args.values[key] = argv[i + 1];
  }
  return args;
}

// The back end, made through make_pose (preflight F13), so a GPU back end in a CPU build refuses in one place.
struct Engine {
  std::string kind;
  Precision precision = Precision::fp32;
  std::unique_ptr<Pose> pose;
  RawOutputs raw;
};

Engine make(const Args& a, Scale largest) {
  Engine e;
  e.kind = a.need("engine");
  if (e.kind != "cpu" && e.kind != "tensorrt") throw Usage("--engine must be cpu or tensorrt, not '" + e.kind + "'");
  PoseSettings s;
  s.threads = a.whole("threads", "1");
  s.device = a.whole("device", "0");
  s.largest = largest;
  if (e.kind == "tensorrt") {
    if (!kGpuBuild) make_pose("tensorrt:" + a.get("model", "-"), s);  // refuses, by name, before anything is read
    e.precision = precision_from(a.need("precision"));
  } else {
    e.precision = precision_from(a.get("precision", "fp32"));
    if (e.precision != Precision::fp32)
      throw PoseError("the CPU stand-in runs fp32 only", "precision");
  }
  s.engine.precision = e.precision;
  e.pose = make_pose(e.kind + ":" + a.need("model"), s);
  Pose* p = e.pose.get();
  if (auto* cpu = dynamic_cast<CpuPose*>(p)) {
    e.raw = [cpu](int slot) {
      const auto r = cpu->raw(slot);
      return std::pair{r.heatmaps, r.locrefs};
    };
  }
#ifdef XSPECTATOR_GPU
  if (auto* gpu = dynamic_cast<TensorRtPose*>(p)) {
    e.raw = [gpu](int slot) {
      const auto r = gpu->raw(slot);
      return std::pair{r.heatmaps, r.locrefs};
    };
  }
#endif
  e.pose->start();
  return e;
}

Json what_ran(const Engine& e) {
  const ModelFacts& f = e.pose->facts();
  Json j = {{"engine", e.kind},
            {"built_with_gpu", kGpuBuild},
            {"model", f.model()},
            {"backbone", f.backbone},
            {"input", {f.input_width, f.input_height}},
            {"precision", std::string(name(e.precision))},
            {"batch", kBatch},
            {"key", nullptr}};
#ifdef XSPECTATOR_GPU
  if (const auto* gpu = dynamic_cast<const TensorRtPose*>(e.pose.get())) j["key"] = describe(gpu->key());
#endif
  return j;
}

Scale size_of(const std::string& text) {
  const EngineChoice c = with_input({}, text);
  return {static_cast<std::uint32_t>(c.input_width), static_cast<std::uint32_t>(c.input_height)};
}

int pose_command(int argc, char** argv) {
  const Args a = parse(argc, argv, 2, {"engine", "model", "size", "sets", "warmup", "precision", "threads", "device"});
  const Scale frame = size_of(a.need("size"));
  const int sets = a.whole("sets", ""), warmup = a.whole("warmup", "");
  Engine e = make(a, frame);
  const Timing t = time_pose(*e.pose, frame, sets, warmup);
  Json out = what_ran(e);
  out["frame"] = {frame.width, frame.height};
  out["sets"] = sets;
  out["warmup"] = warmup;
  out["failed"] = t.failed;
  out["keypoints_not_measured"] = t.not_measured;
  out["ms"] = {{"median", t.median}, {"p99", t.p99}, {"p999", t.p999}, {"max", t.max}};
  out["allocations_after_start"] = t.allocations;
  out["allocations_counted"] = "operator new on the thread that ran pose, over the timed sets";
  std::cout << out.dump(2) << "\n";
  return 0;
}

int match_command(int argc, char** argv) {
  const Args a = parse(argc, argv, 2, {"engine", "model", "golden", "precision", "threads", "device"});
  const std::string golden = a.need("golden"), model = a.need("model");
  const bool pytorch = std::filesystem::exists(std::filesystem::path(golden) / "heatmaps.bin");
  Scale largest;
  if (pytorch) {
    std::ifstream in(std::filesystem::path(golden) / "keypoints.json");
    const Json k = Json::parse(in, nullptr, false);
    if (k.is_discarded() || !k.contains("frame"))
      throw PoseError(golden + ": keypoints.json is missing or not JSON", "keypoints.json");
    largest = {k["frame"][0].get<std::uint32_t>(), k["frame"][1].get<std::uint32_t>()};
  } else if (a.need("engine") == "tensorrt" && !kGpuBuild) {
    largest = {1, 1};  // make() refuses before anything is read
  } else {
    largest = largest_dlc_frame(model);
  }
  Engine e = make(a, largest);
  Json out = what_ran(e);
  if (pytorch) {
    const GoldenMatch m = match_golden(*e.pose, e.raw, golden);
    out["against"] = "PyTorch's outputs (" + golden + ")";
    out["heatmap_largest"] = m.heatmap_largest;
    out["locref_largest"] = m.locref_largest;
    out["heatmap_worst_against_tolerance"] = m.heatmap_worst;
    out["locref_worst_against_tolerance"] = m.locref_worst;
    out["keypoint_px_largest"] = m.keypoint_px_largest;
    out["likelihood_largest"] = m.likelihood_largest;
    out["compared"] = m.compared;
    out["tolerance"] = "1e-4 + 1e-3 x |PyTorch's|";
    out["within_tolerance"] = m.within_tolerance();
  } else {
    out["against"] = "DeepLabCut's own keypoints (dlc_keypoints.json), not judged here";
    Json rows = Json::array();
    for (const auto& d : match_deeplabcut(*e.pose, e.raw, model, golden))
      rows.push_back({{"bodypart", d.bodypart}, {"frames", d.frames}, {"median_px", d.median_px},
                      {"largest_px", d.largest_px}, {"largest_likelihood", d.largest_likelihood}});
    out["bodyparts"] = rows;
  }
  std::cout << out.dump(2) << "\n";
  return 0;
}

}  // namespace

int main(int argc, char** argv) {
  const std::string command = argc > 1 ? argv[1] : "";
  try {
    if (command == "about") {  // what this program was built with, for tools/measure_pose.py and the tests
      std::cout << Json{{"built_with_gpu", kGpuBuild}}.dump() << "\n";
      return 0;
    }
    if (command == "pose") return pose_command(argc, argv);
    if (command == "match") return match_command(argc, argv);
    throw Usage(command.empty() ? "a subcommand is required" : "unknown subcommand '" + command + "'");
  } catch (const Usage& e) {
    std::cerr << "xspectator-measure: " << e.what() << "\n" << kUsage;
    return 2;
  } catch (const PoseError& e) {
    std::cerr << "xspectator-measure: " << e.what() << (e.field().empty() ? "" : " [" + e.field() + "]") << "\n";
    return 1;
  } catch (const std::exception& e) {
    std::cerr << "xspectator-measure: " << e.what() << "\n";
    return 1;
  }
}
