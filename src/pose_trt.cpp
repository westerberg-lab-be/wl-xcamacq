// Pose on the GPU with TensorRT (include/xspectator/pose_trt.hpp): the rig's live path (design §4.3). The GPU build's only.
//
// `start` finds the engine built for this machine as it is now, checks its record and its tensors, allocates every
// buffer on the GPU and the host, and runs once on zeros so that nothing TensorRT does lazily is left for `run`. `run`
// copies the set's frames to the GPU, preprocesses them there (src/preprocess.cu), runs the batch, and brings the
// heatmaps back for `to_keypoints`: no allocation, no file, no log.

#include <algorithm>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <limits>
#include <vector>

#include "preprocess_gpu.hpp"
#include "trt_common.hpp"
#include "xspectator/pose_trt.hpp"

namespace xspectator {

namespace {

namespace fs = std::filesystem;
constexpr float kNan = std::numeric_limits<float>::quiet_NaN();

void fill_not_measured(std::span<Keypoint> out) noexcept {
  std::fill(out.begin(), out.end(), Keypoint{kNan, kNan, 0.0f});
}

std::vector<char> whole_file(const fs::path& path) {
  std::ifstream in(path, std::ios::binary);
  if (!in) throw PoseError("cannot read " + path.string(), "engine");
  return {std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>()};
}

bool dims_are(const nvinfer1::Dims& d, std::initializer_list<std::int64_t> want) {
  if (d.nbDims != static_cast<int>(want.size())) return false;
  int i = 0;
  for (const auto w : want)
    if (d.d[i++] != w) return false;
  return true;
}

}  // namespace

struct TensorRtPose::Impl {
  std::string dir;
  EngineChoice choice;
  Scale largest;
  int device = 0;
  ModelFacts facts;
  EngineKey key;
  trt::Logger logger;
  trt::Owned<nvinfer1::IRuntime> runtime;
  trt::Owned<nvinfer1::ICudaEngine> engine;
  trt::Owned<nvinfer1::IExecutionContext> context;
  cudaStream_t stream = nullptr;
  std::uint8_t* frames = nullptr;  // GPU: a frame a slot of up to `largest`, slot k at k * frame_bytes
  std::size_t frame_bytes = 0;
  float* input = nullptr;  // GPU: the network's input, (kBatch, channels, input_height, input_width)
  float* heat = nullptr;   // GPU: its outputs
  float* loc = nullptr;
  float* host_heat = nullptr;  // pinned host memory the outputs come back to
  float* host_loc = nullptr;
  gpu::Normalize normalize;
  bool started = false;

  void release() noexcept {
    context.reset();
    engine.reset();
    runtime.reset();
    for (void* p : {static_cast<void*>(frames), static_cast<void*>(input), static_cast<void*>(heat),
                    static_cast<void*>(loc)})
      if (p) cudaFree(p);
    if (host_heat) cudaFreeHost(host_heat);
    if (host_loc) cudaFreeHost(host_loc);
    if (stream) cudaStreamDestroy(stream);
    frames = nullptr;
    input = heat = loc = host_heat = host_loc = nullptr;
    stream = nullptr;
    started = false;
  }
  ~Impl() { release(); }

  // Queues one batch on the stream and waits for it. `present[k]` says whether slot k's frame is in `frames`.
  bool batch(std::span<const FrameRef, kSlots> in, std::array<bool, kSlots>& used) noexcept {
    const ModelFacts& f = facts;
    for (std::size_t k = 0; k < kSlots; ++k) {
      float* slot_in = input + k * f.input_floats();
      const FrameRef& frame = in[k];
      const std::size_t bytes = static_cast<std::size_t>(frame.width) * frame.height;
      const Resized r = resized({frame.width, frame.height}, f);
      used[k] = frame.present && bytes > 0 && frame.pixels.size() == bytes && bytes <= frame_bytes && r.width > 0;
      if (!used[k]) {
        if (cudaMemsetAsync(slot_in, 0, f.input_floats() * sizeof(float), stream) != cudaSuccess) return false;
        continue;
      }
      std::uint8_t* slot_frame = frames + k * frame_bytes;
      if (cudaMemcpyAsync(slot_frame, frame.pixels.data(), bytes, cudaMemcpyHostToDevice, stream) != cudaSuccess)
        return false;
      if (gpu::preprocess(slot_frame, frame.width, frame.height, r.width, r.height, f.input_width, f.input_height,
                          f.channels, normalize, slot_in, stream) != cudaSuccess)
        return false;
    }
    if (!context->enqueueV3(stream)) return false;
    if (cudaMemcpyAsync(host_heat, heat, kBatch * f.heatmap_floats() * sizeof(float), cudaMemcpyDeviceToHost,
                        stream) != cudaSuccess ||
        cudaMemcpyAsync(host_loc, loc, kBatch * f.locref_floats() * sizeof(float), cudaMemcpyDeviceToHost, stream) !=
            cudaSuccess)
      return false;
    return cudaStreamSynchronize(stream) == cudaSuccess;
  }
};

TensorRtPose::TensorRtPose(const std::string& model_dir, EngineChoice choice, Scale largest, int device)
    : impl_(std::make_unique<Impl>()) {
  impl_->dir = model_dir;
  impl_->facts = load_model(model_dir);
  impl_->choice = checked(impl_->facts, choice);  // preflight F14: the input is the model's
  impl_->largest = largest;
  impl_->device = device;
}

TensorRtPose::~TensorRtPose() = default;

const ModelFacts& TensorRtPose::facts() const noexcept { return impl_->facts; }
const EngineKey& TensorRtPose::key() const noexcept { return impl_->key; }

void TensorRtPose::start() {
  auto& m = *impl_;
  const ModelFacts& f = m.facts;
  m.release();
  if (m.largest.width == 0 || m.largest.height == 0)
    throw PoseError("TensorRtPose: the largest frame (the camera file's size) is not set", "largest");
  trt::cuda_or_throw(cudaSetDevice(m.device), "choosing the GPU", "gpu");
  m.key = key_here(f, m.choice, m.device);

  const fs::path stem = fs::path(m.dir) / "engines" / file_name(m.key);
  const fs::path plan = stem.string() + ".plan", record_path = stem.string() + ".json";
  if (!fs::exists(plan) || !fs::exists(record_path))
    throw PoseError("no engine for this model, TensorRT and driver: run xspectator-engine (looked for " + plan.string() +
                        ")",
                    "engine");
  const auto record_text = whole_file(record_path);
  const auto record = nlohmann::json::parse(record_text.begin(), record_text.end(), nullptr, false);
  const std::string differs = first_difference(describe(m.key), record);
  if (!differs.empty())
    throw PoseError(record_path.string() + ": its " + differs + " is not this machine's (" +
                        describe(m.key)[differs].dump() + "): run xspectator-engine",
                    differs);

  const auto bytes = whole_file(plan);
  m.runtime.reset(nvinfer1::createInferRuntime(m.logger));
  if (!m.runtime) throw PoseError("TensorRT's runtime could not be made", "tensorrt");
  m.engine.reset(m.runtime->deserializeCudaEngine(bytes.data(), bytes.size()));
  if (!m.engine) throw PoseError(plan.string() + ": TensorRT could not load it", "engine");

  const std::int64_t k = static_cast<std::int64_t>(f.bodyparts.size());
  if (m.engine->getNbIOTensors() != 3) throw PoseError(plan.string() + ": must have three tensors", "engine");
  for (const char* name : {trt::kInput, trt::kHeatmap, trt::kLocref})
    if (m.engine->getTensorDataType(name) != nvinfer1::DataType::kFLOAT)
      throw PoseError(plan.string() + ": tensor '" + name + "' is not float32", "engine");
  m.context.reset(m.engine->createExecutionContext());
  if (!m.context) throw PoseError(plan.string() + ": no execution context", "engine");
  if (!m.context->setInputShape(trt::kInput, nvinfer1::Dims4{kBatch, f.channels, f.input_height, f.input_width}))
    throw PoseError(plan.string() + ": its input does not take model.json's", "engine");
  if (!dims_are(m.context->getTensorShape(trt::kHeatmap), {kBatch, k, f.heatmap_height, f.heatmap_width}) ||
      !dims_are(m.context->getTensorShape(trt::kLocref), {kBatch, 2 * k, f.heatmap_height, f.heatmap_width}))
    throw PoseError(plan.string() + ": its heatmaps are not model.json's", "engine");

  m.frame_bytes = static_cast<std::size_t>(m.largest.width) * m.largest.height;
  const auto alloc = [&](auto** p, std::size_t n, const char* what) {
    trt::cuda_or_throw(cudaMalloc(reinterpret_cast<void**>(p), n), what, "gpu");
  };
  trt::cuda_or_throw(cudaStreamCreateWithFlags(&m.stream, cudaStreamNonBlocking), "a CUDA stream", "gpu");
  alloc(&m.frames, kBatch * m.frame_bytes, "the frames' GPU buffer");
  alloc(&m.input, kBatch * f.input_floats() * sizeof(float), "the network's input");
  alloc(&m.heat, kBatch * f.heatmap_floats() * sizeof(float), "the heatmaps");
  alloc(&m.loc, kBatch * f.locref_floats() * sizeof(float), "the location refinements");
  trt::cuda_or_throw(cudaMallocHost(reinterpret_cast<void**>(&m.host_heat), kBatch * f.heatmap_floats() * sizeof(float)),
                     "the heatmaps' host buffer", "gpu");
  trt::cuda_or_throw(cudaMallocHost(reinterpret_cast<void**>(&m.host_loc), kBatch * f.locref_floats() * sizeof(float)),
                     "the location refinements' host buffer", "gpu");
  if (!m.context->setTensorAddress(trt::kInput, m.input) || !m.context->setTensorAddress(trt::kHeatmap, m.heat) ||
      !m.context->setTensorAddress(trt::kLocref, m.loc))
    throw PoseError(plan.string() + ": its tensors could not be bound", "engine");

  for (std::size_t c = 0; c < static_cast<std::size_t>(f.channels); ++c) {  // as preprocess computes them
    m.normalize.mean[c] = f.mean[c] * 255.0f;
    m.normalize.scale[c] = 1.0f / (f.std[c] * 255.0f);
  }

  // Once on zeros, so that whatever TensorRT and CUDA set up on a first run is done here and not in `run`.
  std::array<FrameRef, kSlots> none{};
  std::array<bool, kSlots> used{};
  if (!m.batch(none, used)) throw PoseError(plan.string() + ": the first run on the GPU failed", "engine");
  m.logger.quiet();
  m.started = true;
}

bool TensorRtPose::run(std::uint64_t, std::span<const FrameRef, kSlots> frames, std::span<Keypoint> out) noexcept {
  auto& m = *impl_;
  const ModelFacts& f = m.facts;
  if (!m.started || out.size() != f.keypoints()) {
    fill_not_measured(out);
    return false;
  }
  std::array<bool, kSlots> used{};
  if (!m.batch(frames, used)) {
    fill_not_measured(out);
    return false;
  }
  for (std::size_t k = 0; k < kSlots; ++k) {
    const int slot = static_cast<int>(k);
    auto slot_out = out.subspan(f.offset(slot), f.slots[k].names.size());
    if (!used[k]) {
      fill_not_measured(slot_out);
      continue;
    }
    const Raw r = raw(slot);
    to_keypoints(r.heatmaps, r.locrefs, f, slot, {frames[k].width, frames[k].height}, slot_out);
  }
  return true;
}

TensorRtPose::Raw TensorRtPose::raw(int slot) const noexcept {
  const auto& m = *impl_;
  if (!m.started || slot < 0 || slot >= kBatch) return {};
  const auto k = static_cast<std::size_t>(slot);
  return {std::span<const float>(m.host_heat + k * m.facts.heatmap_floats(), m.facts.heatmap_floats()),
          std::span<const float>(m.host_loc + k * m.facts.locref_floats(), m.facts.locref_floats())};
}

std::vector<float> TensorRtPose::input(int slot) const {
  const auto& m = *impl_;
  if (!m.started || slot < 0 || slot >= kBatch) return {};
  std::vector<float> out(m.facts.input_floats());
  trt::cuda_or_throw(cudaMemcpy(out.data(), m.input + static_cast<std::size_t>(slot) * m.facts.input_floats(),
                                out.size() * sizeof(float), cudaMemcpyDeviceToHost),
                     "the network's input back", "gpu");
  return out;
}

}  // namespace xspectator
