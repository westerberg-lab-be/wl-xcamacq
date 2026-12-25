// Building a TensorRT engine on this machine's GPU, and the key it is built under (include/xspectator/engine.hpp). The GPU
// build's only; run by `xspectator-engine` beforehand, never during a session (the plan's Call 11).
//
// TensorRT 11 builds every network strongly typed: there is no FP16 builder flag, and the precision is the network's
// own (NVIDIA's TensorRT 11.0.0 release notes and its 10.x-to-11.x migration guide, read 2026-12-19). So FP16 builds
// from `model_fp16.onnx`, the same network with its weights and arithmetic in float16 and its input and outputs in
// float32 (docs/contracts/model-folder.md), and FP32 from `model.onnx` with TF32 off.

#include <dlfcn.h>

#include <filesystem>
#include <fstream>
#include <string>

#include <NvOnnxParser.h>

#include "trt_common.hpp"
#include "xspectator/engine.hpp"

namespace xspectator {

namespace {

namespace fs = std::filesystem;

// The NVIDIA driver's version, by NVML, opened when asked: linking NVML would make every program of the GPU build need
// the driver to start, and CI's GPU build runs its CPU tests on a machine with none. The three functions and their
// return of 0 for success are NVML's documented C interface (nvml.h of the CUDA toolkit).
std::string driver_version() {
  void* nvml = dlopen("libnvidia-ml.so.1", RTLD_NOW | RTLD_LOCAL);
  if (!nvml) throw PoseError("the NVIDIA driver's NVML library (libnvidia-ml.so.1) cannot be opened", "driver");
  using Init = int (*)();
  using Version = int (*)(char*, unsigned int);
  const auto init = reinterpret_cast<Init>(dlsym(nvml, "nvmlInit_v2"));
  const auto version = reinterpret_cast<Version>(dlsym(nvml, "nvmlSystemGetDriverVersion"));
  const auto shutdown = reinterpret_cast<Init>(dlsym(nvml, "nvmlShutdown"));
  char text[96] = {};
  const bool ok = init && version && shutdown && init() == 0 && version(text, sizeof text) == 0;
  if (init && shutdown && ok) shutdown();
  dlclose(nvml);
  if (!ok || text[0] == '\0') throw PoseError("NVML did not give the driver's version", "driver");
  return text;
}

std::string cuda_version(int v) { return std::to_string(v / 1000) + "." + std::to_string(v % 1000 / 10); }

void write_whole(const fs::path& path, const void* data, std::size_t size) {
  const fs::path part = path.string() + ".part";
  {
    std::ofstream out(part, std::ios::binary | std::ios::trunc);
    out.write(static_cast<const char*>(data), static_cast<std::streamsize>(size));
    if (!out) throw PoseError("cannot write " + part.string(), "engines");
  }
  fs::rename(part, path);  // a reader never sees half a file
}

}  // namespace

EngineKey key_here(const ModelFacts& facts, EngineChoice choice, int device) {
  choice = checked(facts, choice);
  cudaDeviceProp props{};
  trt::cuda_or_throw(cudaGetDeviceProperties(&props, device), "the GPU's properties", "gpu");
  int runtime = 0;
  trt::cuda_or_throw(cudaRuntimeGetVersion(&runtime), "the CUDA runtime's version", "cuda");
  EngineKey key;
  key.model_version = facts.model();
  key.gpu = std::string(props.name) + " (sm_" + std::to_string(props.major) + std::to_string(props.minor) + ")";
  key.tensorrt = trt::tensorrt_version();
  key.driver = driver_version();
  key.cuda = cuda_version(runtime);
  key.precision = std::string(name(choice.precision));
  key.input_width = choice.input_width;
  key.input_height = choice.input_height;
  key.batch = kBatch;
  return key;
}

BuiltEngine build_engine(const std::string& model_dir, EngineChoice choice, int device) {
  const ModelFacts facts = load_model(model_dir);
  choice = checked(facts, choice);
  trt::cuda_or_throw(cudaSetDevice(device), "choosing the GPU", "gpu");
  const EngineKey key = key_here(facts, choice, device);
  const char* onnx_name = choice.precision == Precision::fp16 ? "model_fp16.onnx" : "model.onnx";
  const fs::path onnx = fs::path(model_dir) / onnx_name;
  if (!fs::exists(onnx))
    throw PoseError(onnx.string() + " is missing: " + std::string(name(choice.precision)) +
                        " builds from it (tools/export_onnx.py and tools/make_timing_net.py write it)",
                    onnx_name);

  trt::Logger logger;
  trt::Owned<nvinfer1::IBuilder> builder(nvinfer1::createInferBuilder(logger));
  if (!builder) throw PoseError("TensorRT's builder could not be made", "tensorrt");
  trt::Owned<nvinfer1::INetworkDefinition> network(builder->createNetworkV2(0));
  trt::Owned<nvonnxparser::IParser> parser(nvonnxparser::createParser(*network, logger));
  if (!network || !parser) throw PoseError("TensorRT's network or ONNX parser could not be made", "tensorrt");
  if (!parser->parseFromFile(onnx.c_str(), static_cast<int>(nvinfer1::ILogger::Severity::kWARNING))) {
    std::string why;
    for (int i = 0; i < parser->getNbErrors(); ++i) why += std::string(i ? "; " : "") + parser->getError(i)->desc();
    throw PoseError(onnx.string() + ": TensorRT's ONNX parser refused it: " + why, onnx_name);
  }
  if (network->getNbInputs() != 1 || std::string(network->getInput(0)->getName()) != trt::kInput ||
      network->getInput(0)->getType() != nvinfer1::DataType::kFLOAT)
    throw PoseError(onnx.string() + ": must have one float32 input, named 'image'", onnx_name);

  const nvinfer1::Dims4 shape{kBatch, facts.channels, facts.input_height, facts.input_width};
  trt::Owned<nvinfer1::IBuilderConfig> config(builder->createBuilderConfig());
  nvinfer1::IOptimizationProfile* profile = builder->createOptimizationProfile();  // owned by the builder
  if (!config || !profile) throw PoseError("TensorRT's builder configuration could not be made", "tensorrt");
  for (const auto which : {nvinfer1::OptProfileSelector::kMIN, nvinfer1::OptProfileSelector::kOPT,
                           nvinfer1::OptProfileSelector::kMAX})
    if (!profile->setDimensions(trt::kInput, which, shape))
      throw PoseError(onnx.string() + ": its input does not take (" + std::to_string(kBatch) + ", channels, input_height, input_width) of "
                                      "model.json",
                      onnx_name);
  config->addOptimizationProfile(profile);
  if (choice.precision == Precision::fp32) config->clearFlag(nvinfer1::BuilderFlag::kTF32);  // FP32 means FP32

  trt::Owned<nvinfer1::IHostMemory> plan(builder->buildSerializedNetwork(*network, *config));
  if (!plan || plan->size() == 0) throw PoseError(onnx.string() + ": TensorRT could not build an engine", "engine");

  const fs::path folder = fs::path(model_dir) / "engines";
  fs::create_directories(folder);
  const std::string stem = file_name(key);
  BuiltEngine built{(folder / (stem + ".plan")).string(), (folder / (stem + ".json")).string()};
  write_whole(built.plan, plan->data(), plan->size());
  nlohmann::json record = describe(key);
  record["onnx"] = onnx_name;
  const std::string text = record.dump(2) + "\n";
  write_whole(built.record, text.data(), text.size());
  return built;
}

}  // namespace xspectator
