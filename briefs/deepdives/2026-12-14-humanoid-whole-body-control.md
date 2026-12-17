# Humanoid whole-body control: one learned policy that moves a humanoid's whole body by tracking human motion

> **Why this topic.** It's the newest topic BleedingEdge flagged that has no deep dive yet. Flags are long shots (see the brief's track record), so read this to learn what the work is, not as a forecast that it will take off.

## In short

Humanoid whole-body control is the problem of commanding every joint of a humanoid robot at once (legs, torso, arms, often hands) so it can walk, balance and use its body on a task in one coordinated motion. The approach that most recent papers share is motion tracking: train one neural policy with reinforcement learning (RL) in simulation to copy human motion-capture clips, then use that tracker as the robot's "motor system" for teleoperation, for a planner, or for a vision-language-action model (VLA) on top. The work in late 2026 is about three things: making that tracker cheaper to train, making it handle real loads and contact forces, and connecting it to higher-level policies. For an RL and robotics engineer, it is the place where large-scale imitation, sim-to-real transfer and foundation models meet on real hardware, mostly on one shared robot, the Unitree G1.

## Why it's new now

The flag is a burst in both papers and repos, on small counts. One paper accounts for a large share of the repos.

- Score 1.46, flagged in burst mode, first flagged in the window ending 2026-12-14. It was never a pick.
- What burst means here: the latest 4-week window against the average of the three 4-week windows before it, with 1 added to each side: (c_k + 1) / (mean(c_{k-3..k-1}) + 1), as the brief's own scoring code defines it. The papers ratio is also divided by the same ratio for all of arXiv, so arXiv's own growth doesn't count.
- Papers: 1.55× in burst terms (8 papers in the latest 4 weeks by the brief's bulk count, against 4, 4 and 5 in the three windows before). 17 papers in the last 12 weeks. For context, the trend ratio is 1.56× against the same 12 weeks a year ago. The [arXiv search](https://arxiv.org/search/?query=%22humanoid+whole-body+control%22&searchtype=all) for the exact phrase showed 63 results (checked 14 Dec 2026); it counts differently from the bulk count.
- New repos: 3.75× in burst terms (9 in the latest 4 weeks, against 2, 1 and 2 before). 12 in the last 12 weeks. The trend ratio is 6.5× a year ago. [GitHub search](https://github.com/search?q=%22humanoid+whole-body+control%22+in%3Aname%2Cdescription+created%3A2026-09-21..2026-12-13&type=repositories), 12 results (checked 14 Dec 2026).
- What sits behind the repo count: no name clash and no single event, but one paper dominates. Five of the 12 repos name SuperMimic, a UC Berkeley paper from October: an [unofficial PyTorch version](https://github.com/lucidrains/supermimic-pytorch), an [mjlab port](https://github.com/YHFone/supermimic-mjlab), an [Apple Silicon port](https://github.com/yusenthebot/macmimic), a [reproduction](https://github.com/chiyuweifen-netizen/supermimic) and a [repo](https://github.com/pjm-jpg/humanoid_whole_body_control) described as "holosoma_beyondmimic_supermimic". Three are official code for papers in this set ([AgentMimic](https://github.com/jasoon-chen/AgentMimic), [ECHO](https://github.com/Gamma-Robot/ECHO), [Thor2](https://github.com/BAAI-AETHER/Thor2)). Two are reading lists, one is a TSID resource collection and one is a MuJoCo runtime. So the repo burst is largely one paper's echo, not many independent projects.

What changed to make the work possible now:

- **A large open tracker and dataset.** NVIDIA's SONIC scaled a motion tracker to 42M parameters, 100M+ frames from 700 hours of motion capture, and 21k GPU hours ([2511.07820](https://arxiv.org/abs/2511.07820)). It released training code, checkpoints and a G1 deployment stack ([GR00T-WholeBodyControl](https://github.com/NVlabs/GR00T-WholeBodyControl)), and its public data subset BONES-SEED is what SuperMimic trains on ([2610.28480](https://arxiv.org/abs/2610.28480), Section 4.1). Several new papers start from the SONIC checkpoint: MuscleMan warm-starts from it ([2612.10181](https://arxiv.org/abs/2612.10181)), DiffGR00T trains through it ([2611.32665](https://arxiv.org/abs/2611.32665)), and AgentMimic edits it ([2612.12289](https://arxiv.org/abs/2612.12289)).
- **A shared tracking recipe.** SuperMimic and SONIC both build on the BeyondMimic motion-tracking formulation ([2508.08241](https://arxiv.org/abs/2508.08241)), so results are comparable ([2610.28480](https://arxiv.org/abs/2610.28480), Section 4.1).
- **A shared robot.** SuperMimic ([2610.28480](https://arxiv.org/abs/2610.28480)), ECHO ([2611.25778](https://arxiv.org/abs/2611.25778)), QTOP ([2611.20791](https://arxiv.org/html/2611.20791)), MuscleMan, Thor2 and Motion2Force all report real tests on a Unitree G1.
- **Benchmarks for the layer above.** HumanoidArena (June 2026) tests the interface between a high-level policy and a low-level tracker ([2606.17833](https://arxiv.org/abs/2606.17833)).

## Ideas you need first

**1. Physics-based motion tracking.** A policy sees the robot's state and the next few frames of a reference motion, and outputs joint targets that make the simulated body reproduce that motion under physics. It is like a dancer copying a video while staying upright: the pose must match, but gravity and contact decide what's possible. DeepMimic showed that standard RL can learn this from motion clips and recover from pushes ([Peng et al., 1804.02717](https://arxiv.org/abs/1804.02717)). The reward is a set of terms that each turn a tracking error into a score between 0 and 1. The body-position term in the BeyondMimic reward, as SuperMimic lists it (Table A.2 of [2610.28480](https://arxiv.org/abs/2610.28480)), is:

$$r_{\text{pos}} = \exp\left(-\frac{1}{\sigma^2}\cdot\frac{1}{|T|}\sum_{b \in T}\left\lVert \mathbf{p}^{\text{des}}_b - \mathbf{p}_b \right\rVert^2\right), \quad \sigma = 0.3\ \text{m}$$

- $T$: the set of tracked bodies (pelvis, hands, feet and so on).
- $\mathbf{p}^{\text{des}}_b$: where the reference motion puts body $b$; $\mathbf{p}_b$: where the robot's body $b$ actually is.
- $\sigma$: a length scale. A root-mean-square error of 0.3 m drops the term to about 0.37.

In words: the closer each tracked body is to the reference, the nearer the reward is to 1. Similar terms cover orientation, linear and angular velocity, and the root, plus small penalties for jerky actions and joint limits.

**2. Retargeting and feasibility filtering.** Human motion data comes as a human body model, not robot joint angles. Retargeting maps it onto the robot's skeleton, and filtering throws out clips the robot cannot physically do. H2O is the clear worked example ([2403.04436](https://arxiv.org/abs/2403.04436), Section IV). It fit the human body shape to a Unitree H1 using 12 matching joints, turned about 13k AMASS sequences into about 10k robot sequences, then trained a "privileged" tracker (one that sees the full simulator state) on all of them. The roughly 8.5k clips that tracker could follow were kept. H2O calls this "sim-to-data".

**3. Teacher-student distillation with privileged information.** Train a teacher policy in simulation with information the real robot won't have (exact body positions and velocities). Then train a student that sees only real sensor inputs to copy the teacher's actions on states the student itself visits. That copying method is DAgger (dataset aggregation). OmniH2O does this: its student sees only head and hand poses from a VR headset plus 25 steps of joint history, and is trained by DAgger on the teacher's actions ([2406.08858](https://arxiv.org/abs/2406.08858), Section 3). It's like learning to drive with an instructor who can see the blind spots: the student learns which actions are right without needing the same view.

**4. Hierarchical control: a planner on top, a tracker below.** Instead of one policy that maps camera images straight to 29 joint commands, a high-level policy outputs a compact whole-body target (a pose, a motion snippet or a latent token) and the tracker turns it into stable motion. HumanoidArena frames the problem this way and calls the low-level piece a general motion tracker (GMT) ([2606.17833](https://arxiv.org/abs/2606.17833)). SONIC offers a single token space that VR teleoperation and VLAs can both drive ([2511.07820](https://arxiv.org/abs/2511.07820)). The analogy is a manager and a driver: the manager says "go to the dock", the driver handles the clutch.

## The key papers

Read them in this order. The first two are the roots: one from character animation, one that brought the idea to a real humanoid.

**1. [DeepMimic: example-guided deep RL of physics-based character skills](https://arxiv.org/abs/1804.02717) (Peng, Abbeel, Levine, van de Panne, 2018).** It adapts standard RL to imitate motion clips in simulation, combining an imitation objective with a task objective (walk this way, throw at that target). It covers flips, spins and martial arts on simulated humans, an Atlas robot, a dinosaur and a dragon. No headline number. It matters because every tracker in this set is a descendant: SuperMimic's related work starts with it ([2610.28480](https://arxiv.org/abs/2610.28480), Section 2), and PHC ([2305.06456](https://arxiv.org/abs/2305.06456)) scaled the idea to ten thousand clips with fall recovery for simulated avatars.

**2. [H2O: learning human-to-humanoid real-time whole-body teleoperation](https://arxiv.org/abs/2403.04436) (He, Luo et al., CMU, 2024).** It takes motion tracking from avatars to a full-sized humanoid (Unitree H1), retargeting and filtering AMASS, training in simulation and transferring zero-shot. An RGB camera drives the robot in real time. The authors describe it as the first learning-based real-time whole-body humanoid teleoperation. The follow-up OmniH2O ([2406.08858](https://arxiv.org/abs/2406.08858)) added the teacher-student split and VR input, reaching 94.10% simulated success against 87.52% for H2O (Table 1). It matters because it sets the pipeline that later papers keep: retarget, filter, train a tracker, distill to deployable inputs.

**3. [SONIC: supersizing motion tracking for natural humanoid whole-body control](https://arxiv.org/abs/2511.07820) (Luo et al., NVIDIA, Nov 2025).** It asks whether scaling helps humanoid control as it helped language models. It scales network size (1.2M to 42M parameters), data (700 hours of mocap) and compute (21k GPU hours). Performance improves steadily with compute and data diversity, and the policies generalize to unseen motions. It adds a kinematic planner for tasks such as navigation and a token space for VR teleoperation and VLAs. It matters because it is the shared baseline and starting checkpoint for much of the December work.

**4. [SuperMimic: scaling humanoid whole-body control with one differentiable world model](https://arxiv.org/abs/2610.28480) (Liao et al., UC Berkeley, Oct 2026; CoRL 2026).** It replaces model-free PPO with model-based RL. A neural world model learns the shared dynamics of all motions from simulator logs, and the policy is trained by backpropagating through short imagined rollouts (H = 32 steps). In 3 hours on one GPU it passes the return of SONIC's released checkpoint, which SONIC trained for 7 days on 128 GPUs: more than 1000× fewer GPU-hours. On 129,514 benchmark motions it fails on 25, against 179 for SONIC, and on none after 9.8 hours on two GPUs. It transfers to a real G1. It matters because it is the paper driving the repo burst, and it makes tracker training affordable for a single lab.

**5. [QTOP: scaling humanoid motion tracking with quantile critics](https://arxiv.org/abs/2611.20791) (Peschl, Kianfar, Dijkman, Qualcomm AI Research, Nov 2026).** It argues that tracking many motions is compute-bound because the motions interfere with each other, as in multi-task RL. It adds a distributional advantage estimate from a quantile critic to PPO and reports up to 10% better tracking than on- and off-policy baselines, in simulation and on a real G1. It also fits a scaling law: in its range, dataset size had little effect on performance. It matters as the model-free answer to the same cost problem SuperMimic attacks.

**6. [Thor2: force-aware humanoid whole-body control from aligned motion-force priors](https://arxiv.org/abs/2612.05666) (Li et al., BAAI, Dec 2026).** Motion-capture clips have no forces in them, so trackers trained on them struggle when the robot pushes or carries something. Thor2 records whole-body poses together with 3-axis hand forces, mixes them with open motion data, and learns a residual branch plus a state estimator that infers force from history without hand sensors. On the G1 it raises simulated loaded tracking success to 85.3%, 7.2 points above the strongest baseline, without losing unloaded accuracy. Under a VLA it lifts simulated cart pushing and pulling success by up to 50 points. It matters as the clearest example of this month's shift from copying motion to doing work with it. MuscleMan ([2612.10181](https://arxiv.org/abs/2612.10181)) and Motion2Force ([2612.12764](https://arxiv.org/abs/2612.12764)) attack the same gap, with torque and motor-temperature limits and with synthetic force profiles respectively.

## How the approaches differ

All the papers share the tracking core. They split on how to train it cheaply and how to make it useful.

| Camp | Main idea | Examples | Strength | Weakness |
|---|---|---|---|---|
| Scale model-free RL | Bigger networks, more mocap, more GPUs, better PPO | [SONIC](https://arxiv.org/abs/2511.07820), [QTOP](https://arxiv.org/abs/2611.20791), [GMT](https://arxiv.org/abs/2506.14770) | Simple, proven on hardware, clear scaling trends | Thousands to tens of thousands of GPU hours |
| Add structure or a model | Learn or use the dynamics so gradients are analytic | [SuperMimic](https://arxiv.org/abs/2610.28480), [DKWBC](https://arxiv.org/abs/2611.09605) | Far less compute; separates tracking from balance | World model learned only from simulation; flat ground only so far |
| Adapt the tracker for tasks | Keep a pretrained tracker, add force, context or a VLA on top | [Thor2](https://arxiv.org/abs/2612.05666), [MuscleMan](https://arxiv.org/abs/2612.10181), [ECHO](https://arxiv.org/abs/2611.25778), [DiffGR00T](https://arxiv.org/abs/2611.32665) | Reuses an expensive prior; handles loads and task goals | Results depend on the tracker underneath |

The trade-off is between generality and grounding. A tracker trained only on human kinematics is general but blind to force. Each adapter makes it better at one kind of work (lifting, pushing, following a VLA) but ties performance to the base tracker. HumanoidArena found that hierarchical results are "strongly tracker-conditioned" ([2606.17833](https://arxiv.org/abs/2606.17833)). DiffGR00T's answer is to backpropagate task losses through a frozen tracker, using a learned world model as the differentiable link, which raised four-task average success from 59.2% to 75.6% in simulation ([2611.32665](https://arxiv.org/abs/2611.32665)).

## Open problems

1. **Contact with objects and terrain.** SuperMimic trains only on flat ground and lists terrain and object interaction as ongoing work ([2610.28480](https://arxiv.org/abs/2610.28480), Section 6). Thor2 handles only two-hand end-effector contact on one robot and names forearm and torso contact as future work ([2612.05666](https://arxiv.org/abs/2612.05666), Section V).
2. **Real-world dynamics in the loop.** SuperMimic's world model learns only from simulator transitions, and the authors suggest real-robot data could refine it ([2610.28480](https://arxiv.org/abs/2610.28480), Section 6). ASAP, which learns a correction from real data, needs a motion-capture setup, needed more than 400 clips for its full model, and damaged two G1 robots during testing ([2502.01143](https://arxiv.org/abs/2502.01143), Section VIII).
3. **The interface between planner and tracker.** HumanoidArena reports that transfer across different trackers "remains fragile" ([2606.17833](https://arxiv.org/abs/2606.17833)). DiffGR00T's evidence covers four simulated tasks, and its real-robot runs are qualitative ([2611.32665](https://arxiv.org/abs/2611.32665), Section V).
4. **Whether scaling laws hold.** QTOP fitted its law over only 4 to 24 hours of data and about one order of magnitude less compute than leading trackers, and says it can't yet tell whether the relationship holds at larger scale ([2611.20791](https://arxiv.org/abs/2611.20791), Section V). SONIC lists no formal treatment of safety or energy use, and notes the tracker may lose balance in more extreme conditions ([2511.07820](https://arxiv.org/abs/2511.07820), Section 2.6).

## Who's working on it

Each entry is shown by a paper's author list or the linked page.

- **NVIDIA:** SONIC, with all authors at NVIDIA ([2511.07820](https://arxiv.org/html/2511.07820)), and ASAP with Carnegie Mellon ([2502.01143](https://arxiv.org/html/2502.01143)). Code at [GR00T-WholeBodyControl](https://github.com/NVlabs/GR00T-WholeBodyControl).
- **Carnegie Mellon University:** H2O ([2403.04436](https://arxiv.org/html/2403.04436)), OmniH2O with Shanghai Jiao Tong University ([2406.08858](https://arxiv.org/html/2406.08858)) and ASAP.
- **UC Berkeley** (Koushil Sreenath, Pieter Abbeel): SuperMimic ([2610.28480](https://arxiv.org/abs/2610.28480); affiliation on the [project page](https://supermimic.github.io)).
- **Qualcomm AI Research:** QTOP ([2611.20791](https://arxiv.org/html/2611.20791)).
- **FieldAI, with Carnegie Mellon and Simon Fraser University** (Xue Bin Peng, DeepMimic's first author): MuscleMan ([2612.10181](https://arxiv.org/html/2612.10181)).
- **Beijing Academy of Artificial Intelligence (BAAI):** Thor2 ([2612.05666](https://arxiv.org/html/2612.05666)). Motion2Force shares four authors with Thor2 ([2612.12764](https://arxiv.org/abs/2612.12764)); its affiliations weren't checked here.
- **University of Southern California** (Daniel Seita): AgentMimic, which moves SONIC and SuperMimic policies from the G1 to the larger Unitree H2 by having LLM agents edit network weights ([2612.12289](https://arxiv.org/html/2612.12289)).
- **Shanghai Jiao Tong University:** DiffGR00T ([2611.32665](https://arxiv.org/html/2611.32665)).
- **Zhejiang University, TeleAI (China Telecom), ShanghaiTech, Shanghai Jiao Tong and Gamma Robotics:** ECHO ([2611.25778](https://arxiv.org/html/2611.25778)).

Unitree makes the G1 and H2 that almost every paper here uses, but it doesn't appear among the affiliations checked for this piece.

## Get up to speed

About 2 hours, in this order.

1. **40 minutes.** Read [SuperMimic](https://arxiv.org/abs/2610.28480) Section 2 (related work, which lays out the lineage from DeepMimic to SONIC and its Table 1 of methods), Section 3 (world model and policy learning) and Appendix A (observation, action, reward). Work through it with the researcher-pal skill.
2. **20 minutes.** Read the [SONIC](https://arxiv.org/abs/2511.07820) abstract and its Section 2.6 discussion, to see what scale bought and what it didn't.
3. **40 minutes.** Set up the MuJoCo environment from [GR00T-WholeBodyControl](https://github.com/NVlabs/GR00T-WholeBodyControl), download a released SONIC checkpoint and run it in simulation. The repo's own advice is to test in simulation before any real robot. If you'd rather read training code, the [unofficial SuperMimic port](https://github.com/lucidrains/supermimic-pytorch) is compact.
4. **20 minutes.** Skim [Thor2](https://arxiv.org/abs/2612.05666) or [MuscleMan](https://arxiv.org/abs/2612.10181) for how a pretrained tracker is adapted to carry load.

At the end you should be able to explain: what a motion-tracking reward measures and why it avoids per-task reward design; why retargeted human clips need filtering before training; why model-free trackers cost tens of thousands of GPU hours and how a differentiable world model cuts that; and why kinematic-only data falls short once the robot pushes or lifts.

Work through [arXiv 2610.28480](https://arxiv.org/abs/2610.28480) with researcher-pal.

## What would make it a dead end

Its 12-week paper count (bulk) never passes 68 by 14 Dec 2027 (4 × today's 17).

A sign from the papers themselves: the limits now being reported are physical, not algorithmic. ASAP's agile motions overheated motors and damaged two robots ([2502.01143](https://arxiv.org/abs/2502.01143), Section VIII). MuscleMan exists because sustained load heats G1 motors until they shut down mid-task ([2612.10181](https://arxiv.org/abs/2612.10181)), and AgentMimic found that weight edits can't add leg torque a robot lacks ([2612.12289](https://arxiv.org/html/2612.12289), Section VI). QTOP found tracking still mainly compute-limited in its range, with dataset size barely mattering ([2611.20791](https://arxiv.org/abs/2611.20791)). If cheaper training keeps producing better motion copying while hardware limits and fragile planner-tracker interfaces keep capping useful work, the tracker-first approach is stalling.
