// What `xspectator-measure` does (include/xspectator/measure.hpp). A tool's; never in a session.

#include "xspectator/measure.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <numeric>
#include <sstream>

#include <nlohmann/json.hpp>

#include "allocations.hpp"

namespace xspectator {

namespace {

namespace fs = std::filesystem;
using Json = nlohmann::json;

std::vector<char> whole_file(const fs::path& path, const std::string& field) {
  std::ifstream in(path, std::ios::binary);
  if (!in) throw PoseError("cannot read " + path.string(), field);
  return {std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>()};
}

std::vector<float> floats(const fs::path& path, std::size_t want) {
  const auto bytes = whole_file(path, path.filename().string());
  if (bytes.size() != want * 4)
    throw PoseError(path.string() + " holds " + std::to_string(bytes.size()) + " bytes, not " +
                        std::to_string(want * 4),
                    path.filename().string());
  std::vector<float> out(want);
  std::memcpy(out.data(), bytes.data(), bytes.size());  // little-endian, as every machine this builds on
  return out;
}

Json json_file(const fs::path& path) {
  const auto text = whole_file(path, path.filename().string());
  try {
    return Json::parse(text.begin(), text.end());
  } catch (const Json::exception& e) {
    throw PoseError(path.string() + " is not JSON: " + e.what(), path.filename().string());
  }
}

// An 8-bit binary PGM (P5, largest value 255): the frames the DeepLabCut match reads.
std::vector<std::uint8_t> read_pgm(const fs::path& path, int& width, int& height) {
  const auto bytes = whole_file(path, "frames");
  std::istringstream in(std::string(bytes.begin(), bytes.end()));
  std::string magic;
  int maxval = 0;
  in >> magic;
  const auto skip = [&] {  // whitespace and comments between header fields
    for (;;) {
      in >> std::ws;
      if (in.peek() != '#') return;
      std::string line;
      std::getline(in, line);
    }
  };
  skip();
  in >> width;
  skip();
  in >> height;
  skip();
  in >> maxval;
  in.get();  // the one whitespace byte before the pixels
  if (magic != "P5" || !in || maxval != 255 || width < 1 || height < 1)
    throw PoseError(path.string() + ": not an 8-bit binary PGM (P5, 255); convert the frame to one", "frames");
  const auto at = static_cast<std::size_t>(in.tellg());
  const std::size_t n = static_cast<std::size_t>(width) * height;
  if (bytes.size() < at + n) throw PoseError(path.string() + ": fewer pixels than its header says", "frames");
  return {bytes.begin() + static_cast<std::ptrdiff_t>(at), bytes.begin() + static_cast<std::ptrdiff_t>(at + n)};
}

}  // namespace

std::vector<std::uint8_t> formula_frame(Scale size) {
  std::vector<std::uint8_t> out(static_cast<std::size_t>(size.width) * size.height);
  for (std::int64_t y = 0; y < size.height; ++y)
    for (std::int64_t x = 0; x < size.width; ++x)
      out[static_cast<std::size_t>(y * size.width + x)] = static_cast<std::uint8_t>((x * 7 + y * 13 + (x * y) % 61) % 256);
  return out;
}

double nearest_rank(std::vector<double> values, double share) {
  if (values.empty()) return 0;
  std::sort(values.begin(), values.end());
  const auto rank = static_cast<std::size_t>(std::ceil(share * static_cast<double>(values.size())));
  return values[std::clamp<std::size_t>(rank, 1, values.size()) - 1];
}

Timing time_pose(Pose& pose, Scale frame, int sets, int warmup) {
  if (sets < 1 || warmup < 0) throw PoseError("sets must be 1 or more and warmup 0 or more", "sets");
  const auto pixels = formula_frame(frame);
  std::array<FrameRef, kSlots> in;
  for (auto& f : in)
    f = {pixels, static_cast<std::uint16_t>(frame.width), static_cast<std::uint16_t>(frame.height), true};
  std::vector<Keypoint> out(pose.facts().keypoints());
  Timing t;
  t.ms.resize(static_cast<std::size_t>(sets));  // before counting: nothing here asks during the timed sets
  for (int i = 0; i < warmup; ++i) (void)pose.run(static_cast<std::uint64_t>(i), in, out);  // untimed, uncounted
  using Clock = std::chrono::steady_clock;
  arm_allocations_on_this_thread();
  for (int i = 0; i < sets; ++i) {
    const auto start = Clock::now();
    const bool ok = pose.run(static_cast<std::uint64_t>(warmup + i), in, out);
    const auto end = Clock::now();
    t.ms[static_cast<std::size_t>(i)] = std::chrono::duration<double, std::milli>(end - start).count();
    t.failed += ok ? 0 : 1;
  }
  disarm_allocations();
  t.allocations = allocations();
  t.not_measured = static_cast<std::size_t>(
      std::count_if(out.begin(), out.end(), [](const Keypoint& k) { return !std::isfinite(k.x); }));
  t.median = nearest_rank(t.ms, 0.5);
  t.p99 = nearest_rank(t.ms, 0.99);
  t.p999 = nearest_rank(t.ms, 0.999);
  t.max = *std::max_element(t.ms.begin(), t.ms.end());
  return t;
}

GoldenMatch match_golden(Pose& pose, const RawOutputs& raw, const std::string& golden_dir) {
  const fs::path dir(golden_dir);
  const ModelFacts& f = pose.facts();
  const Json want = json_file(dir / "keypoints.json");
  const int w = want.at("frame").at(0).get<int>(), h = want.at("frame").at(1).get<int>();
  const auto pixels = whole_file(dir / "inputs.bin", "inputs.bin");
  const std::size_t one = static_cast<std::size_t>(w) * h;
  if (pixels.size() != kSlots * one) throw PoseError(golden_dir + ": inputs.bin is not " + std::to_string(kSlots) + " frames", "inputs.bin");
  const auto heat = floats(dir / "heatmaps.bin", kBatch * f.heatmap_floats());
  const auto loc = floats(dir / "locrefs.bin", kBatch * f.locref_floats());

  std::array<FrameRef, kSlots> in;
  for (std::size_t k = 0; k < kSlots; ++k)
    in[k] = {std::span<const std::uint8_t>(reinterpret_cast<const std::uint8_t*>(pixels.data()) + k * one, one),
             static_cast<std::uint16_t>(w), static_cast<std::uint16_t>(h), true};
  std::vector<Keypoint> out(f.keypoints());
  if (!pose.run(0, in, out)) throw PoseError("the back end failed on the golden frames", "run");

  GoldenMatch m;
  const auto compare = [&](std::span<const float> ours, std::span<const float> theirs, double& largest,
                           double& worst) {
    if (ours.size() != theirs.size()) throw PoseError("the back end's outputs are not the golden size", "run");
    for (std::size_t i = 0; i < ours.size(); ++i, ++m.compared) {
      const double d = std::abs(static_cast<double>(ours[i]) - theirs[i]);
      largest = std::max(largest, std::isnan(d) ? INFINITY : d);
      worst = std::max(worst, std::isnan(d) ? INFINITY : d / (1e-4 + 1e-3 * std::abs(theirs[i])));
    }
  };
  for (int k = 0; k < kBatch; ++k) {
    const auto [hm, lr] = raw(k);
    const auto kk = static_cast<std::size_t>(k);
    compare(hm, std::span<const float>(heat).subspan(kk * f.heatmap_floats(), f.heatmap_floats()), m.heatmap_largest,
            m.heatmap_worst);
    compare(lr, std::span<const float>(loc).subspan(kk * f.locref_floats(), f.locref_floats()), m.locref_largest,
            m.locref_worst);
  }
  std::size_t i = 0;
  for (const auto& slot : want.at("slots"))
    for (const auto& p : slot.at("keypoints")) {
      if (i >= out.size()) throw PoseError("keypoints.json holds more keypoints than the model", "keypoints.json");
      m.keypoint_px_largest = std::max({m.keypoint_px_largest, std::abs(out[i].x - p[0].get<double>()),
                                        std::abs(out[i].y - p[1].get<double>())});
      m.likelihood_largest = std::max(m.likelihood_largest, std::abs(out[i].likelihood - p[2].get<double>()));
      ++i;
    }
  if (i != out.size()) throw PoseError("keypoints.json holds fewer keypoints than the model", "keypoints.json");
  return m;
}

Scale largest_dlc_frame(const std::string& model_dir) {
  const Json dlc = json_file(fs::path(model_dir) / "dlc_keypoints.json");
  Scale s;
  for (const auto& frame : dlc.at("frames")) {
    s.width = std::max(s.width, frame.at("width").get<std::uint32_t>());
    s.height = std::max(s.height, frame.at("height").get<std::uint32_t>());
  }
  return s;
}

std::vector<KeypointDifference> match_deeplabcut(Pose& pose, const RawOutputs& raw, const std::string& model_dir,
                                                 const std::string& frames_dir) {
  const Json dlc = json_file(fs::path(model_dir) / "dlc_keypoints.json");
  ModelFacts all = pose.facts();  // slot 0 reads every bodypart, in the network's order
  const auto bodyparts = dlc.at("bodyparts").get<std::vector<std::string>>();
  if (bodyparts != all.bodyparts)
    throw PoseError("dlc_keypoints.json's bodyparts are not model.json's", "dlc_keypoints.json");
  all.slots[0].names = all.bodyparts;
  all.slots[0].channels.resize(all.bodyparts.size());
  std::iota(all.slots[0].channels.begin(), all.slots[0].channels.end(), 0);

  std::vector<std::vector<double>> px(bodyparts.size());
  std::vector<KeypointDifference> out(bodyparts.size());
  std::vector<Keypoint> keypoints(pose.facts().keypoints()), mine(bodyparts.size());
  for (const auto& frame : dlc.at("frames")) {
    int w = 0, h = 0;
    const auto pixels = read_pgm(fs::path(frames_dir) / frame.at("file").get<std::string>(), w, h);
    if (w != frame.at("width").get<int>() || h != frame.at("height").get<int>())
      throw PoseError(frame.at("file").get<std::string>() + " is not the size dlc_keypoints.json says", "frames");
    std::array<FrameRef, kSlots> in{};
    in[0] = {pixels, static_cast<std::uint16_t>(w), static_cast<std::uint16_t>(h), true};
    if (!pose.run(0, in, keypoints)) throw PoseError("the back end failed on " + frame.at("file").get<std::string>(), "run");
    const auto [hm, lr] = raw(0);
    to_keypoints(hm, lr, all, 0, {static_cast<std::uint32_t>(w), static_cast<std::uint32_t>(h)}, mine);
    const auto& theirs = frame.at("keypoints");
    for (std::size_t j = 0; j < bodyparts.size(); ++j) {
      const double x = theirs.at(j).at(0).get<double>(), y = theirs.at(j).at(1).get<double>();
      if (std::isnan(mine[j].x) || std::isnan(x)) continue;
      const double d = std::hypot(mine[j].x - x, mine[j].y - y);
      px[j].push_back(d);
      out[j].largest_px = std::max(out[j].largest_px, d);
      out[j].largest_likelihood =
          std::max(out[j].largest_likelihood, std::abs(mine[j].likelihood - theirs.at(j).at(2).get<double>()));
    }
  }
  for (std::size_t j = 0; j < bodyparts.size(); ++j) {
    out[j].bodypart = bodyparts[j];
    out[j].frames = px[j].size();
    out[j].median_px = nearest_rank(px[j], 0.5);
  }
  return out;
}

}  // namespace xspectator
