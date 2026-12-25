# What wl-xspectator asks of wl-xgameover

Nothing here is done in wl-xgameover by us. Training, frame picking, labeling and model versions are wl-xgameover's (design
§4.3); this file says only what the camera PC needs to receive.

## 1. A trained model reaches the camera PC as a model folder (the design's §4.3; the plan's Task 4)

**What we ask:** each trained pose model comes to the camera PC as a folder of `docs/contracts/model-folder.md`.
- `model.onnx`, the network.
- `model.json`, every field filled; nothing in it defaults.
  - `animal` is the animal's ID, or `"shared"` for the starting model a new animal uses.
  - `starting_model` is the public model it started from, as its key in the lab's reference library (the PI's decision
    of 2026-12-19: start from a public pretrained model, cited in the library).
  - `version` is wl-xgameover's own numbering, which this system records with every session.
- `dlc_keypoints.json`: DeepLabCut's own keypoints, made by DeepLabCut itself on **200 of the model's own held-out
  frames** (frames it was not trained on). The match test (the plan's Task 5) compares the live path's keypoints with
  these, and stage 0 sets its tolerance (design §4.3).

**How:** `tools/export_onnx.py` makes such a folder from a DeepLabCut 3 training snapshot and its
`pytorch_config.yaml`. wl-xgameover may run it as it is, or adopt it (the plan's Call 18). It takes:
- `--input WxH`, the size the network runs at on the camera PC, set by the timing grid (the plan's Call 17);
- `--slots`, which keypoints each camera sends. That list is settled with the PI when the training is designed
  (design §4.3).

**What the live path can run:** a bottom-up, single-animal DeepLabCut 3 model with one heatmap head and location
refinement, whose inference transform is Normalize only (the tool adds the resize). The tool refuses anything else, by
name.

**Which frames, and how many:**
- **Which frames are picked, how they are labeled, and when a model is good enough** are wl-xgameover's, with the PI.
- **200 held-out frames** is this ask's number for the match test, with no measurement behind it. wl-xgameover may answer
  with another.

**Where it lands on the camera PC:** under the animal's ID, a folder per version. The console's "load the animal's
model" (design §5) and its warning that a new animal runs on the shared model (design §4.3) are the plan's Task 12.
