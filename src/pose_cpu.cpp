// Pose on the CPU with ONNX Runtime: the stand-in for tests, tools and a session without a GPU. Not on the rig's
// live path (design §4.3: TensorRT there, the plan's Task 5). The four frames are one batch, as on the GPU.

#include <algorithm>
#include <cstdint>
#include <filesystem>
#include <limits>
#include <string>
#include <vector>

#include <onnxruntime_cxx_api.h>

#include "xspectator/pose.hpp"

namespace xspectator {

namespace {

constexpr float kNan = std::numeric_limits<float>::quiet_NaN();

// The tensor names the model folder's contract fixes.
constexpr const char* kInput = "image";
constexpr const char* kHeatmap = "heatmap";
constexpr const char* kLocref = "locref";

// One environment for the process, as ONNX Runtime asks; it outlives every session.
Ort::Env& environment() {
  static Ort::Env env(ORT_LOGGING_LEVEL_WARNING, "xspectator");
  return env;
}

void fill_not_measured(std::span<Keypoint> out) noexcept {
  std::fill(out.begin(), out.end(), Keypoint{kNan, kNan, 0.0f});
}

// A dimension of -1 (left open in the file) takes any size; any other must be the one expected.
bool shape_is(const std::vector<std::int64_t>& got, const std::vector<std::int64_t>& want) {
  if (got.size() != want.size()) return false;
  for (std::size_t i = 0; i < got.size(); ++i)
    if (got[i] != -1 && got[i] != want[i]) return false;
  return true;
}

std::string shape_text(const std::vector<std::int64_t>& s) {
  std::string out = "(";
  for (std::size_t i = 0; i < s.size(); ++i) out += (i ? ", " : "") + std::to_string(s[i]);
  return out + ")";
}

}  // namespace

struct CpuPose::Impl {
  std::string dir;
  int threads = 1;
  ModelFacts facts;
  std::unique_ptr<Ort::Session> session;
  std::unique_ptr<Ort::IoBinding> binding;
  std::vector<float> input, heatmaps, locrefs;
  std::vector<Ort::Value> values;  // the bound tensors, over the vectors above
};

CpuPose::CpuPose(const std::string& model_dir, int threads) : impl_(std::make_unique<Impl>()) {
  if (threads < 1) throw PoseError("CpuPose: threads must be at least 1", "threads");
  impl_->dir = model_dir;
  impl_->threads = threads;
  impl_->facts = load_model(model_dir);
}

CpuPose::~CpuPose() = default;

const ModelFacts& CpuPose::facts() const noexcept { return impl_->facts; }

void CpuPose::start() {
  auto& m = *impl_;
  const auto file = std::filesystem::path(m.dir) / "model.onnx";
  const ModelFacts& f = m.facts;
  try {
    Ort::SessionOptions options;
    options.SetIntraOpNumThreads(m.threads);
    options.SetInterOpNumThreads(1);
    m.session = std::make_unique<Ort::Session>(environment(), file.c_str(), options);

    Ort::AllocatorWithDefaultOptions names;
    const std::int64_t k = static_cast<std::int64_t>(f.bodyparts.size());
    const std::vector<std::int64_t> in_shape{kBatch, f.channels, f.input_height, f.input_width};
    const std::vector<std::int64_t> heat_shape{kBatch, k, f.heatmap_height, f.heatmap_width};
    const std::vector<std::int64_t> loc_shape{kBatch, 2 * k, f.heatmap_height, f.heatmap_width};

    if (m.session->GetInputCount() != 1 || std::string(m.session->GetInputNameAllocated(0, names).get()) != kInput)
      throw PoseError(file.string() + ": must have one input, named 'image'", "model.onnx");
    const auto in_got = m.session->GetInputTypeInfo(0).GetTensorTypeAndShapeInfo().GetShape();
    if (!shape_is(in_got, in_shape))
      throw PoseError(file.string() + ": input 'image' is " + shape_text(in_got) + ", model.json says " +
                          shape_text(in_shape), "model.onnx");
    bool heat_found = false, loc_found = false;
    for (std::size_t i = 0; i < m.session->GetOutputCount(); ++i) {
      const std::string name = m.session->GetOutputNameAllocated(i, names).get();
      const auto got = m.session->GetOutputTypeInfo(i).GetTensorTypeAndShapeInfo().GetShape();
      const auto& want = name == kHeatmap ? heat_shape : loc_shape;
      if (name != kHeatmap && name != kLocref) continue;
      if (!shape_is(got, want))
        throw PoseError(file.string() + ": output '" + name + "' is " + shape_text(got) + ", model.json says " +
                            shape_text(want), "model.onnx");
      (name == kHeatmap ? heat_found : loc_found) = true;
    }
    if (!heat_found || !loc_found)
      throw PoseError(file.string() + ": must have outputs named 'heatmap' and 'locref'", "model.onnx");

    m.input.assign(kBatch * f.input_floats(), 0.0f);
    m.heatmaps.assign(kBatch * f.heatmap_floats(), 0.0f);
    m.locrefs.assign(kBatch * f.locref_floats(), 0.0f);
    const auto cpu = Ort::MemoryInfo::CreateCpu(OrtArenaAllocator, OrtMemTypeDefault);
    m.values.clear();
    m.values.push_back(Ort::Value::CreateTensor<float>(cpu, m.input.data(), m.input.size(), in_shape.data(),
                                                       in_shape.size()));
    m.values.push_back(Ort::Value::CreateTensor<float>(cpu, m.heatmaps.data(), m.heatmaps.size(),
                                                       heat_shape.data(), heat_shape.size()));
    m.values.push_back(Ort::Value::CreateTensor<float>(cpu, m.locrefs.data(), m.locrefs.size(), loc_shape.data(),
                                                       loc_shape.size()));
    m.binding = std::make_unique<Ort::IoBinding>(*m.session);
    m.binding->BindInput(kInput, m.values[0]);
    m.binding->BindOutput(kHeatmap, m.values[1]);
    m.binding->BindOutput(kLocref, m.values[2]);
  } catch (const Ort::Exception& e) {
    m.binding.reset();
    m.session.reset();
    throw PoseError(file.string() + ": ONNX Runtime refused it: " + e.what(), "model.onnx");
  }
}

bool CpuPose::run(std::uint64_t, std::span<const FrameRef, kSlots> frames, std::span<Keypoint> out) noexcept {
  auto& m = *impl_;
  const ModelFacts& f = m.facts;
  if (!m.binding || out.size() != f.keypoints()) {
    fill_not_measured(out);
    return false;
  }
  for (std::size_t k = 0; k < kSlots; ++k) {
    auto slot_in = std::span<float>(m.input).subspan(k * f.input_floats(), f.input_floats());
    if (frames[k].present)
      preprocess(frames[k], f, slot_in);
    else
      std::fill(slot_in.begin(), slot_in.end(), 0.0f);  // nothing is read back from an absent slot
  }
  try {
    m.session->Run(Ort::RunOptions{nullptr}, *m.binding);
  } catch (...) {
    fill_not_measured(out);
    return false;
  }
  for (std::size_t k = 0; k < kSlots; ++k) {
    const int slot = static_cast<int>(k);
    auto slot_out = out.subspan(f.offset(slot), f.slots[k].names.size());
    if (!frames[k].present) {
      fill_not_measured(slot_out);
      continue;
    }
    const Raw r = raw(slot);
    to_keypoints(r.heatmaps, r.locrefs, f, slot, {frames[k].width, frames[k].height}, slot_out);
  }
  return true;
}

CpuPose::Raw CpuPose::raw(int slot) const noexcept {
  const auto& m = *impl_;
  if (!m.binding || slot < 0 || slot >= kBatch) return {};
  const auto k = static_cast<std::size_t>(slot);
  return {std::span<const float>(m.heatmaps).subspan(k * m.facts.heatmap_floats(), m.facts.heatmap_floats()),
          std::span<const float>(m.locrefs).subspan(k * m.facts.locref_floats(), m.facts.locref_floats())};
}

}  // namespace xspectator
