# Surface inspection: moving a sensor over a part so every square millimetre gets checked

> **Why this topic.** It's the newest topic BleedingEdge flagged that has no deep dive yet. Flags are long shots (see the brief's track record), so read this to learn what the work is, not as a forecast that it will take off.

## In short

Surface inspection is the job of checking a part, a wall or a structure for defects such as scratches, dents, cracks and corrosion. In robotics it splits into two linked problems: where to put the sensor (a camera, a laser line scanner or a touch sensor) so the whole surface is measured well, and how to decide from the data whether something is wrong. The robotics papers in this flag are about the first problem: coverage planning for drones and arms, learned sensor trajectories, tactile sensors that roll or slide over a surface, and trajectory repair when an obstacle blocks a planned scan. The second problem, defect detection from images, is a large computer-vision field of its own, and it is what most of the GitHub repos behind this flag are about. Be clear-eyed: this flag is mostly noise. The paper count is tiny (3 in 12 weeks) and almost all of the 49 repos are image-classification projects, not robots.

## Why it's new now

The short answer: it isn't, much. The flag comes from small counts and one loose phrase.

- Score 2.06, flagged in trend mode, first flagged 2026-12-21. Trend mode compares the last 12 weeks with the same 12 weeks a year earlier, as (count + 1) / (count a year ago + 1), as the brief's own scoring code defines it. The paper ratio is also divided by the same ratio for all of arXiv.
- Papers: 2.32× in trend terms, on 3 papers in the last 12 weeks against none in the same weeks a year ago. The [arXiv search](https://arxiv.org/search/?query=%22surface+inspection%22&searchtype=all) for the exact phrase showed 55 results in total (checked 21 Dec 2026). The three it lists from this window are one robotics paper ([Close&Safe, 2611.26031](https://arxiv.org/abs/2611.26031)), one 3D defect-detection paper ([2611.02744](https://arxiv.org/abs/2611.02744)) and one paper on spotting damaged bananas with a YOLO detector ([2610.23661](https://arxiv.org/abs/2610.23661)). Only one of the three is about robots.
- New repos: 10× in trend terms, on 49 repos in the last 12 weeks against 4 in the same weeks a year ago. [GitHub search](https://github.com/search?q=%22surface+inspection%22+in%3Aname%2Cdescription+created%3A2026-09-28..2026-12-20&type=repositories), 49 results (checked 21 Dec 2026).

**What sits behind the repo count: a name clash with industrial computer vision.** I read all 49 names and descriptions (checked 21 Dec 2026). No owner appears twice, so no single event, course or organisation drives it. Instead:

- 13 are steel or metal defect classifiers, often on the same few public datasets: for example [steel-surface-inspection](https://github.com/Abdullah9ALghamdi9/steel-surface-inspection), [Steel-Surface-Inspection-Lab](https://github.com/mahdi-gholampour/Steel-Surface-Inspection-Lab) and [DefectX](https://github.com/jeyavicky/DefectX).
- 31 are other image-based defect or quality projects: citrus, chips, tyres, knitted fabric, potholes, dam cracks, aircraft skin photos, explainable-AI notebooks and anomaly-detection demos on the MVTec AD benchmark ([surfaceguard](https://github.com/Swapnil-byte-798/surfaceguard), [VisionInspect-AI](https://github.com/rashmita-21/VisionInspect-AI)). One is paper code for [2611.02744](https://github.com/Abdullah-Nasir-Chowdhury/subspace-surface-inspection).
- 2 are plain name clashes: an "API contract surface" tool ([treaty](https://github.com/smarty/treaty)) and a product-planning fork ([aanebed-v6](https://github.com/akadaan310/aanebed-v6)).
- 3 involve a robot: a [drone for aircraft inspection](https://github.com/dinabenaissia/RAPTOR-aircraft-inspection-drone), [coverage path planning for an aircraft's upper surface](https://github.com/xiongaoxin0202/aircraft-upper-surface-ccp) and [data from a mobile-robot floor inspection study](https://github.com/j28524205-hash/floor-finish-inspection-data).

Nearly all have 0 stars; the most starred, a [citrus inspection runtime](https://github.com/francisco-cst-oliveira/citrus-inspection-vision), has 17. So the 10× repo rise is a rise in small vision portfolio projects that use the phrase, not in robotic inspection. Read the flag as noise for robotics.

What did change for the robotics side is quieter, and it predates the flag:

- **Fast tactile sensing over large areas.** An event-camera roller sensor scans at up to 0.5 m/s with mean error under 100 microns ([2507.19914](https://arxiv.org/abs/2507.19914)), where earlier roller and belt sensors stayed well below 0.1 m/s.
- **Learned scanning.** RL now plans laser-scanner trajectories from a CAD model ([2409.03429](https://arxiv.org/abs/2409.03429)), and vision-language embeddings now pick scanner settings from a text instruction ([2605.03909](https://arxiv.org/abs/2605.03909)).
- **Anomaly detection trained only on good parts**, which is what most repos use, matured with PatchCore on MVTec AD ([2106.08265](https://arxiv.org/abs/2106.08265)).

## Ideas you need first

**1. Coverage path planning.** Coverage path planning (CPP) finds a path that brings the sensor's footprint over every part of a surface, usually while keeping the path short. The classic pattern is the boustrophedon ("as the ox ploughs"): parallel back-and-forth passes, like mowing a lawn in strips. For inspection, coverage alone isn't enough. Each viewpoint must also give a good measurement, so planners add terms for distance, angle and measurement uncertainty ([2201.04310](https://arxiv.org/abs/2201.04310)). The RL paper below starts from boustrophedon passes and adjusts each one ([2409.03429](https://arxiv.org/abs/2409.03429), Introduction).

**2. A laser profilometer and its "sweet spot".** A laser triangulation profiler projects a line of laser light onto the part and reads its shape with a camera, giving one height profile per frame. Moving the sensor stacks profiles into a 3D scan. It only works well within a working range around an optimal distance, and when it faces the surface square-on. The RL paper writes this as a reward with three terms ([2409.03429](https://arxiv.org/abs/2409.03429), Eqs. 11 to 14):

$$R(s,a) = w_d R_D + w_\alpha R_\alpha + w_{\Delta s} R_{\Delta s}, \qquad R_D = -\frac{(W_d - D)^2}{(Z_r/2)^2}, \qquad R_\alpha = \max\!\left(-1,\, -\frac{\alpha^2}{\alpha_{max}^2}\right)$$

- $D$: the measured distance from sensor to surface; $W_d$: the sensor's optimal working distance; $Z_r$: its working range.
- $\alpha$: the angle between the laser and the surface normal; $\alpha_{max}$: the largest angle allowed.
- $R_{\Delta s}$: a third term of the same shape that keeps the spacing between profiles near its optimal value; $w_d, w_\alpha, w_{\Delta s}$: weights.

In words: each term is 0 at the ideal and falls toward −1 as the sensor drifts off its sweet spot, so the agent learns to hug the surface at the right height and angle while moving forward evenly.

**3. Vision-based tactile sensors.** A vision-based tactile sensor (VBTS) is a soft gel skin with a camera behind it. When the skin presses on a surface, the camera sees the dent and software turns it into local 3D shape or contact force. Think of pressing your thumb into modelling clay and reading the shape from behind. DIGIT made such sensors small and cheap and open-sourced the design ([2005.14679](https://arxiv.org/abs/2005.14679)). The catch for inspection is area: these sensors see a few square centimetres at a time, so covering a fuselage means many slow press-and-lift steps ([2507.19914](https://arxiv.org/abs/2507.19914)).

**4. Anomaly detection from good parts only.** Factories have many images of good parts and few of defects. So the standard method fits a model of "normal" only and flags whatever looks far from it. PatchCore keeps a memory bank of feature vectors for small image patches from good parts (taken from a network pre-trained on ImageNet). A test image scores high if some patch is far from every patch in the bank ([2106.08265](https://arxiv.org/abs/2106.08265)). At least two of the 49 repos say in their descriptions that they build on it.

## The key papers

Read them in this order. The first is a root from computer vision, the rest are the robotics work.

**1. Towards Total Recall in Industrial Anomaly Detection (PatchCore), 2021.** [arXiv 2106.08265](https://arxiv.org/abs/2106.08265). It fits a detector using only defect-free images, with a memory bank of patch features pruned to a small, representative subset. On the MVTec AD benchmark it reports image-level detection AUROC of up to 99.6%, more than halving the error of the next best method. It matters because it is the detection half of surface inspection: once a robot has captured good images, this is the usual way to decide what's wrong. It also helps explain the repo count, since several of the 49 repos are PatchCore or MVTec AD demos.

**2. Reinforcement Learning Approach to Optimizing Profilometric Sensor Trajectories for Surface Inspection, 2024.** [arXiv 2409.03429](https://arxiv.org/abs/2409.03429). It trains a PPO agent ([1707.06347](https://arxiv.org/abs/1707.06347)) in a simulator built from the part's CAD model to adjust a laser profiler's height and tilt along each pass. It tested on unseen parts in simulation and ran one trajectory, planned offline, on a real UR3e arm. No headline number. It matters because it is the clearest example of the RL camp: the reward above turns sensor physics into an objective, and the policy generalises across part shapes.

**3. ASIP-Planner: Adaptive Planning for UAV Surface Inspection in Partially Known Indoor Environments, 2026.** [arXiv 2605.11119](https://arxiv.org/abs/2605.11119). A drone plans viewpoints from a floorplan, groups wall surfaces into clusters, then adapts its view angle online when it meets obstacles the floorplan didn't show. In its Table I, coverage is about 99.6 to 99.9% for it and for two baselines alike. Its paths are shorter: for example 218.85 m against 359.73 m and 353.37 m in the first scene type. It matters as the state of the art for the geometric camp, and as a warning: coverage is already saturated in simulation, so the gains are in path length and robustness.

**4. They See Me Rolling: High-Speed Event Vision-Based Tactile Roller Sensor for Large Surface Inspection, 2025.** [arXiv 2507.19914](https://arxiv.org/abs/2507.19914). It puts an event camera (a camera whose pixels report brightness changes as they happen, with no frames and no motion blur) inside a rolling gel skin. It reports scanning at up to 0.5 m/s with mean absolute error below 100 microns, 11 times faster than prior continuous tactile methods. A Bayesian fusion step cuts error by 25.2% against the base event-stereo method. It matters because it attacks the area problem of tactile sensing head-on.

**5. VBT-MPC: Vision-Based Tactile MPC for Contour Following, 2026.** [arXiv 2605.20392](https://arxiv.org/abs/2605.20392). It mounts a tactile sensor on an arm and runs model predictive control (MPC: re-solve a short-horizon optimal control problem at every step) directly on contour features in the tactile image. Constraints keep the sensor in contact and the contour in view. No headline number in the abstract. It matters because it shows how to follow an edge or seam by touch alone, without a separate pose estimator or force controller.

**6. Close&Safe: Maximal Task Preservation for Redundant Manipulators via C-Space Boundary Detour, 2026.** [arXiv 2611.26031](https://arxiv.org/abs/2611.26031). For tasks like wiping, polishing and scanning, the path itself is the task. When an unmodelled obstacle blocks part of it, Close&Safe keeps the path exactly where it can, and detours only over the blocked part, along the obstacle's boundary in joint space. It reports recovering 52.4 to 78% of the nominal path in simulation and on a Franka arm. It matters because a blocked scan leaves a coverage gap, and this is the newest paper in the flag window.

## How the approaches differ

The robotics work splits into three camps by how the sensor meets the surface and how the motion is chosen.

| Camp | Sensor and contact | How motion is chosen | Strength | Weakness |
|---|---|---|---|---|
| Geometric coverage planning | Camera or laser, no contact | Viewpoint sampling and sequencing from a map or CAD model ([2605.11119](https://arxiv.org/abs/2605.11119), [2201.04310](https://arxiv.org/abs/2201.04310)) | Covers large structures; works from drones | Needs a prior map; coverage gains already small |
| Learned sensor control | Laser profiler or tuned scanner, no contact | RL policy or learned recommender ([2409.03429](https://arxiv.org/abs/2409.03429), [2605.03909](https://arxiv.org/abs/2605.03909)) | Adapts to part shape and task | Trained in simulation; thin real-world tests |
| Contact and tactile inspection | Gel-skin tactile sensor in contact | Feedback control, MPC or ergodic coverage ([2605.20392](https://arxiv.org/abs/2605.20392), [2402.04862](https://arxiv.org/abs/2402.04862)) | Micron-scale shape, works on shiny or dark parts | Small footprint, wear, slow on large areas |

The trade-off is reach against resolution. Non-contact methods cover a building or a fuselage quickly but see less detail. Tactile methods resolve fine dents but cover little ground. Hybrids try to get both: one pipeline uses vision to find candidate defects and then tactile scanning on just those regions. It found 85% of defects with vision alone and 100% after the tactile stage ([2309.04590](https://arxiv.org/abs/2309.04590)). A fourth, smaller line uses swarms of tiny robots that sense vibration across a surface ([2507.07724](https://arxiv.org/abs/2507.07724)).

## Open problems

- **Free-form 3D surfaces from the air.** ASIP-Planner works on floorplan-derived, vertically extruded walls. Its authors say arbitrary free-form 3D surfaces would need more general surface decomposition and viewpoint sampling, and tighter coupling between planning and online perception ([2605.11119](https://arxiv.org/abs/2605.11119), Conclusion).
- **Large parts and real hardware for learned scanning.** The RL scanner was validated on a real arm only for a small part with a single pass, because the UR3e's reach was too short for multi-pass scans ([2409.03429](https://arxiv.org/abs/2409.03429), Discussion).
- **Force, wear and false positives in tactile scanning.** The roller sensor's authors list force and contact-angle control, elastomer wear over long use, smooth surfaces that produce few events, and noise that looks like defects ([2507.19914](https://arxiv.org/abs/2507.19914), Section VII). VBT-MPC names moving objects and explicit normal-force regulation as next steps ([2605.20392](https://arxiv.org/abs/2605.20392), Conclusions).
- **Moving obstacles and timing during a scan.** Close&Safe preserves the path in space only, not its speed profile, and assumes static obstacles ([2611.26031](https://arxiv.org/abs/2611.26031), Conclusion).

## Who's working on it

All of these come from the papers' own author lists and affiliation lines.

- **Carnegie Mellon University**, Department of Mechanical Engineering (authors include Kenji Shimada): UAV inspection planning ([2605.11119](https://arxiv.org/abs/2605.11119)), following the same team's 2025 version ([2504.09294](https://arxiv.org/abs/2504.09294)).
- **Khalifa University**, Advanced Research and Innovation Center (ARIC), Abu Dhabi: the event-camera tactile roller. Its acknowledgements describe ARIC as a joint centre with Aerospace Holding Company ([2507.19914](https://arxiv.org/abs/2507.19914)).
- **University of Alicante** (AUROVA Lab) and **Worcester Polytechnic Institute**: tactile contour following ([2605.20392](https://arxiv.org/abs/2605.20392), [project page](https://aurova-projects.github.io/VBT-MPC/)).
- **University of Oviedo** with the company **CIN Systems** (Gijón, Spain): RL scanning trajectories ([2409.03429](https://arxiv.org/abs/2409.03429)).
- **Indian Institute of Science**, with co-authors at IIT Ropar and NYU Abu Dhabi: trajectory repair ([2611.26031](https://arxiv.org/abs/2611.26031)).
- **Idiap Research Institute and EPFL** (authors include Sylvain Calinon): tactile ergodic coverage on curved surfaces ([2402.04862](https://arxiv.org/abs/2402.04862)).
- **University of Groningen** (authors include Bahar Haghighat): vibration-sensing robot swarms ([2507.07724](https://arxiv.org/abs/2507.07724)).
- **Amazon (AWS)**: PatchCore was done during a research internship there, per the paper's footnote ([2106.08265](https://arxiv.org/abs/2106.08265)).

I couldn't confirm the affiliations for the scanner-settings paper ([2605.03909](https://arxiv.org/abs/2605.03909)) or the visual-tactile pipeline paper ([2309.04590](https://arxiv.org/abs/2309.04590)) from what I opened, so they're left out.

## Get up to speed

About 2 hours, robotics first, then the detection side.

1. **30 minutes: the RL scanner** ([2409.03429](https://arxiv.org/abs/2409.03429)). Read the Introduction and Section II (state, action and reward). You should be able to explain why each reward term is shaped like an inverted parabola and why the action is clipped toward the surface.
2. **25 minutes: ASIP-Planner** ([2605.11119](https://arxiv.org/abs/2605.11119)). Read the method overview and Table I. Explain why every method reaches about 99.5 to 99.9% coverage, and where the real difference lies.
3. **25 minutes: the tactile roller** ([2507.19914](https://arxiv.org/abs/2507.19914)). Read the Introduction and Section VII. Explain why event cameras remove the speed limit of frame-based tactile sensors, and what they lose on smooth surfaces.
4. **40 minutes: PatchCore, with code.** Skim [2106.08265](https://arxiv.org/abs/2106.08265) Section 3, then run the official [patchcore-inspection](https://github.com/amazon-research/patchcore-inspection) repo on one MVTec AD category. Explain how a memory bank of good-part patches turns into a defect heat map.

At the end you should be able to place any new surface-inspection paper in one of the three camps, and say whether it improves where the sensor goes or what the data says.

Work through [arXiv 2409.03429](https://arxiv.org/abs/2409.03429) with researcher-pal.

## What would make it a dead end

Its 12-week paper count (bulk) never passes 20 by 21 Dec 2027 (the floor of 20 applies, since 4 × today's count is less).

A sign from the papers that it may stall: on coverage, the newest planners and their baselines are already tied. In ASIP-Planner's own benchmark, all three methods reach about 99.5 to 99.9% coverage in every scene type ([2605.11119](https://arxiv.org/abs/2605.11119), Table I). With coverage saturated in simulation, progress has to come from real-world robustness or new sensors, and the real-world tests so far are small: one short single-pass scan on a UR3e ([2409.03429](https://arxiv.org/abs/2409.03429)) and two demonstrated strokes on a Franka ([2611.26031](https://arxiv.org/abs/2611.26031)).
