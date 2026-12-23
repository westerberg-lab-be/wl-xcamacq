// xspectator-engine: builds a model folder's TensorRT engine on this machine's GPU (include/xspectator/engine.hpp).
//
//   xspectator-engine --model DIR --precision fp16|fp32 [--input WxH] [--device D]
//
// Writes `DIR/engines/<file_name>.plan` and `<file_name>.json`, the record naming the model, TensorRT, driver, CUDA,
// GPU, precision and input (design §4.3). Run beforehand, when the model, TensorRT or the driver changes; **never
// during a session** (the plan's Call 11). The input is `model.json`'s (preflight F14): `--input`, when given, must
// equal it or the run refuses, naming it.
//
// In a build without XSPECTATOR_GPU it checks its arguments and the model, then exits 1 saying so.
// Exit 0 built, 1 refused (the reason on stderr), 2 a wrong command line.

#include <iostream>
#include <map>
#include <string>

#include "xspectator/engine.hpp"

namespace {

using namespace xspectator;

constexpr const char* kUsage = "usage: xspectator-engine --model DIR --precision fp16|fp32 [--input WxH] [--device D]\n";

int run(int argc, char** argv) {
  std::map<std::string, std::string> a;
  for (int i = 1; i < argc; i += 2) {
    const std::string key = argv[i];
    if ((key != "--model" && key != "--precision" && key != "--input" && key != "--device") || i + 1 >= argc) {
      std::cerr << "xspectator-engine: unexpected '" << key << "'\n" << kUsage;
      return 2;
    }
    a[key.substr(2)] = argv[i + 1];
  }
  if (!a.count("model") || !a.count("precision")) {
    std::cerr << "xspectator-engine: --model and --precision are required\n" << kUsage;
    return 2;
  }
  EngineChoice choice;
  choice.precision = precision_from(a["precision"]);
  if (a.count("input")) choice = with_input(choice, a["input"]);
  const ModelFacts facts = load_model(a["model"]);
  choice = checked(facts, choice);
  const int device = a.count("device") ? std::stoi(a["device"]) : 0;
#ifdef XSPECTATOR_GPU
  const BuiltEngine built = build_engine(a["model"], choice, device);
  std::cout << "xspectator-engine: wrote " << built.plan << "\nxspectator-engine: wrote " << built.record << "\n";
  return 0;
#else
  (void)device;
  throw PoseError(kNoGpu, "XSPECTATOR_GPU");
#endif
}

}  // namespace

int main(int argc, char** argv) {
  try {
    return run(argc, argv);
  } catch (const PoseError& e) {
    std::cerr << "xspectator-engine: " << e.what() << (e.field().empty() ? "" : " [" + e.field() + "]") << "\n";
    return 1;
  } catch (const std::exception& e) {
    std::cerr << "xspectator-engine: " << e.what() << "\n";
    return 1;
  }
}
