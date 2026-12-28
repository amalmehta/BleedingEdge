# In-context imitation: a robot copies a new task from one demonstration, with no retraining

> **Why this topic.** It's the newest topic BleedingEdge flagged that has no deep dive yet. Flags are long shots (see the brief's track record), so read this to learn what the work is, not as a forecast that it will take off.

## In short

In-context imitation means giving a robot policy a demonstration of a new task as input, then having it do that task in its own scene without changing any weights. It is the robot version of few-shot prompting: the demonstration plays the part of the examples in the prompt. People care because the usual alternative, collecting new data and fine-tuning for every task, is slow. The idea dates from 2017, and most of today's systems train on pairs of episodes of the same task. The December 2026 papers ask a sharper question than "does it succeed?". They ask whether the robot is really following the demonstration, and they often find that it isn't.

## Why it's new now

The flag is a burst on very small counts, so treat it as weak evidence.

- Score 2.00, flagged in burst mode, first flagged in the window ending 2026-12-28. It was never a pick.
- Papers: 3.34× in burst terms, which compares the latest 4 weeks with the three 4-week windows before. That is 5 papers, against 1, 1 and 0. The 12-week total is 6. Against the same 12 weeks a year ago the ratio is 3.99×. The [arXiv search](https://arxiv.org/search/?query=%22in-context+imitation%22&searchtype=all) for the exact phrase showed 30 results of any age (checked 28 Dec 2026); it counts differently from the bulk count.
- New repos: 1.5× in burst terms, 4.0× against a year ago, but only 3 in 12 weeks ([GitHub search](https://github.com/search?q=%22in-context+imitation%22+in%3Aname%2Cdescription+created%3A2026-10-05..2026-12-27&type=repositories), checked 28 Dec 2026).
- What sits behind the repo count: no crowd, and one mismatch. One is the official code for a December paper ([RoboKata](https://github.com/gulucaptain/RoboKata)). One is a simulation project for a two-armed robot ([openarm-one-shot-imitation](https://github.com/mohamedsobhi777/openarm-one-shot-imitation)). The third has the topic's name but isn't about it: its README describes a reproduction of an ordinary diffusion policy ([in-context-imitation](https://github.com/ash-made/in-context-imitation)). The first had 1 star and the others none. So two of the three are real.

The phrase also undercounts the field. Related work appears under "one-shot imitation" and "demonstration-conditioned policies", which this count doesn't include.

What changed to make the work possible now:

- **Strong pretrained robot models to build on.** ContextFlow starts from the π0 robot model and adds demonstrations as context ([2609.06852](https://arxiv.org/abs/2609.06852), Section 5.1).
- **World action models.** These predict future video and read actions from it. RoboKata and JEV-WAM both put a demonstration into that kind of model ([2612.11911](https://arxiv.org/abs/2612.11911), [2612.09104](https://arxiv.org/abs/2612.09104)).
- **A harder shared benchmark.** RoboTwin 2.0 has 50 two-armed tasks ([2612.09104](https://arxiv.org/abs/2612.09104), Section 4.1). Object position and appearance vary far more there than in the older LIBERO benchmark ([2612.33305](https://arxiv.org/abs/2612.33305), Section 3.2).
- **Tests of what the robot follows.** OPTIC and RoboKata-Bench, both from December, change one feature of the demonstration at a time ([2612.16879](https://arxiv.org/abs/2612.16879), [2612.11911](https://arxiv.org/abs/2612.11911)).

## Ideas you need first

**1. In-context learning.** A model with fixed weights picks up a task from examples in its input. GPT-3 made this widely known for text: a few worked examples in the prompt, no gradient updates ([Brown et al., 2005.14165](https://arxiv.org/abs/2005.14165)). Think of a cook handed a recipe card, not sent back to cooking school. For robots, the card is a recorded episode: camera images, arm poses and actions.

**2. Paired-episode training.** The skill of reading a demonstration has to be trained. Take two episodes of the same task, show the model the first, and ask it to produce the actions of the second. In general form, the training goal is:

$$\max_\theta \; \mathbb{E}_{(d,\,t)\sim \text{same task}} \left[ \sum_{k} \log \pi_\theta\left(a^{t}_{k} \mid d,\; o^{t}_{\le k}\right) \right]$$

- $d$: the demonstration episode, given as context.
- $t$: the target episode, whose actions the model must reproduce.
- $a^{t}_{k}$: the target's action at step $k$; $o^{t}_{\le k}$: what the robot has observed in the target scene up to step $k$.
- $\pi_\theta$: the policy, with weights $\theta$ that are frozen at test time.

In words: make the second episode's actions likely, given the first episode and the current scene. The sum covers only the target. ICRT found that also predicting the actions inside the prompt made results clearly worse ([2408.15980](https://arxiv.org/abs/2408.15980), Section VI-C). The equation is a summary of the shared idea; flow-based methods use a different loss for the same goal.

**3. Shortcut learning, or which cue gets followed.** A demonstration carries many cues at once. Suppose it shows a hand taking a carrot from slot A. In the new scene the carrot is in slot B and a mushroom is in slot A. Should the robot take the carrot (follow the object) or whatever is in slot A (follow the position)? If the training pairs always kept the carrot in slot A, both rules fit the data equally well, and the model may learn the wrong one. This is the example OPTIC opens with ([2612.16879](https://arxiv.org/abs/2612.16879), Section 1).

**4. Two ways to produce actions.** An autoregressive policy predicts one action token after another, like a language model, so an early mistake feeds the next step. A flow-matching policy starts from random noise and moves the whole chunk of actions towards a likely answer at once. The training method comes from [Lipman et al., 2210.02747](https://arxiv.org/abs/2210.02747). ContextFlow argues the second suits in-context imitation better because errors build up less ([2609.06852](https://arxiv.org/abs/2609.06852), Appendix S4).

## The key papers

Read them in this order. The first two are the roots.

**1. [One-Shot Imitation Learning](https://arxiv.org/abs/1703.07326) (Duan et al., 2017).** It framed the problem as meta-learning, or learning how to learn. A network sees one demonstration and the current state, and is trained to match a second demonstration of the same task. The running example is block stacking, where each task is a different target layout. No headline number in the abstract. It matters because the paired-episode recipe above is this paper's recipe, and JEV-WAM and OPTIC both trace their lineage to it.

**2. [ICRT: In-Context Imitation Learning via Next-Token Prediction](https://arxiv.org/abs/2408.15980) (Fu, Huang, Datta et al., UC Berkeley and Autodesk, 2024).** It brought the language-model recipe to a real robot arm. A causal transformer reads images, poses and actions from teleoperated prompts, then continues the sequence in the new scene. It was pretrained on 10k episodes from the DROID dataset and tuned on the authors' own multi-task data. The abstract gives no headline number, but reports beating other next-token robot models on unseen tasks. Here "unseen" means new objects with familiar motions. It matters as the baseline that later papers compare against.

**3. [Instant Policy](https://arxiv.org/abs/2411.12633) (Vosylius and Johns, Imperial College London, 2024).** It learns from one or two demonstrations by turning the problem into graph generation: demonstrations, current view and future actions become nodes in one graph, and a diffusion process fills in the actions. Its training data is made up. Random but consistent motions around simulated objects stand in for real tasks, so the supply is close to unlimited. No headline number in the abstract. It matters as the clearest case for building structure in, not learning it from scale.

**4. [ContextFlow](https://arxiv.org/abs/2609.06852) (Ding et al., KAUST and collaborators, Sept 2026; ECCV 2026).** It swaps ICRT's token-by-token output for flow matching and compresses long demonstrations into a small set of summary vectors. On unseen LIBERO setups it beats ICRT by 35 percentage points on average, and matches a π0 model fine-tuned for each task. In its most controlled comparison, flow matching alone is worth 10.5 points (Section 5.1). It matters as the strongest argument for the output method, on a benchmark the next paper calls into question.

**5. [What to Follow in In-Context Imitation Learning](https://arxiv.org/abs/2612.16879) (Dai, Mi et al., KAIST, ETH Zurich and KAUST, Dec 2026).** This is the paper to read if you read only one. It builds OPTIC, a benchmark in which only the object or only the position matches the demonstration. Six policies trained in the usual way kept 93.7% of their success when following the position was right, but only 1.7% when following the object was right. Re-pairing the same training episodes raised the 1.7% to 34.2%. It shares authors with ContextFlow, which is one of the policies it tests. It matters because it shows that a good score on a common benchmark can come from replaying a position.

**6. [RoboKata: Watching the Demo, or Ignoring It?](https://arxiv.org/abs/2612.11911) (Zhao et al., National University of Singapore, Fudan and Shanghai Jiao Tong, Dec 2026).** It makes the same complaint about world action models: the best one picks the right object but often leaves the demonstrated route. Its fix lets the action part of the model read the demonstration directly. Counting a success only when the robot passes the demonstrated waypoints, it goes from 51.2% to 63.2%. Plain task success is level with the baseline (80.4% and 81.6%), so the usual metric hides the gap (Section 4.2). It matters because the measurement carries over to other systems.

## How the approaches differ

The main split is over what carries the demonstration into the action.

| Camp | Main idea | Examples | Strength | Weakness |
|---|---|---|---|---|
| End-to-end sequence models | Feed the demonstration in as context and predict actions | [ICRT](https://arxiv.org/abs/2408.15980), [ContextFlow](https://arxiv.org/abs/2609.06852), [JEDI](https://arxiv.org/abs/2610.40356) | Simple; works from camera images | Tends to repeat behaviour seen in training |
| Structure and matching | Work out which parts of the demonstration match the scene, then compute the motion | [Instant Policy](https://arxiv.org/abs/2411.12633), and IMOP as tested in [OPTIC](https://arxiv.org/abs/2612.16879) | Can follow a route it never trained on | Needs 3D input; fails more in execution |
| World action models | Predict future video under the demonstration, then act | [RoboKata](https://arxiv.org/abs/2612.11911), [JEV-WAM](https://arxiv.org/abs/2612.09104) | Can take human video as the prompt | Slow; may imagine the demonstration without acting on it |

The trade-off is between flexibility and faithfulness. OPTIC shows it most directly. When the position was new, end-to-end policies tended to go to a position from training, while the matching-based policy went where the demonstration pointed. That second policy then failed mostly in carrying out the motion. The authors suggest combining the two ([2612.16879](https://arxiv.org/abs/2612.16879), Section 4.5).

The camps also differ on who can demonstrate. ICRT needs the same robot, driven by a person. JEV-WAM turns both hand and robot motion into one shared format, a sequence of virtual gripper poses. On a real arm it scored 55.8% from bare-hand videos and 61.7% from robot prompts, with no paired human-robot data ([2612.09104](https://arxiv.org/abs/2612.09104), Section 4.2).

## Open problems

1. **New motions, not just new objects.** ICRT said in 2024 that generalizing to completely unseen kinds of motion was unclear ([2408.15980](https://arxiv.org/abs/2408.15980), Section VII). JEDI said much the same two years later: it covers new objects and goals built from motions seen in training, and claims no more ([2610.40356](https://arxiv.org/abs/2610.40356), Limitations). JEV-WAM reports 42.0% on one unseen tilting skill, a single early data point ([2612.09104](https://arxiv.org/abs/2612.09104), Section 4.2).
2. **Learning the task, or recognizing it?** OPTIC concludes that the policies it tests mostly use the demonstration to select a behaviour they already have ([2612.16879](https://arxiv.org/abs/2612.16879), Section 4.5). Its own limits are that it covers only object and position, and only in simulation.
3. **Saying which cue matters.** ContextFlow, retrained on OPTIC with a sentence naming the target, follows either cue about equally well (68.5% and 68.3%). How a person should give that signal in everyday use is still open ([2612.16879](https://arxiv.org/abs/2612.16879), Table 3).
4. **Speed and hands.** JEV-WAM lists multi-second delays per control round, and treats the human hand as a simple two-finger gripper ([2612.09104](https://arxiv.org/abs/2612.09104), Section 5).

## Who's working on it

Each entry is shown by a paper's author list or the linked page.

- **UC Berkeley's AUTOLAB** (Ken Goldberg), with Autodesk Research: ICRT ([paper](https://arxiv.org/html/2408.15980), [code](https://github.com/Max-Fu/icrt)).
- **The Robot Learning Lab at Imperial College London** (Edward Johns): Instant Policy ([paper](https://arxiv.org/html/2411.12633), [project page](https://www.robot-learning.uk/instant-policy)). Johns also co-wrote Keypoint Action Tokens, which prompts a text-only language model with demonstrations ([2403.19578](https://arxiv.org/abs/2403.19578)).
- **KAUST** (Mohamed Elhoseiny, Jian Ding), with KAIST and ETH Zurich on OPTIC ([2612.16879](https://arxiv.org/html/2612.16879)): also ContextFlow ([2609.06852](https://arxiv.org/html/2609.06852)).
- **National University of Singapore** (Shuicheng Yan), with Fudan and Shanghai Jiao Tong: RoboKata ([code and weights](https://github.com/gulucaptain/RoboKata)).
- **New York University and NYU Abu Dhabi:** JEDI ([2610.40356](https://arxiv.org/html/2610.40356)).
- **POSTECH:** a study of plain action replay, below ([2612.33305](https://arxiv.org/html/2612.33305)).
- **Wuhan University:** ICI-VLA, which retrieves short demonstrations for a fixed model ([2609.07581](https://arxiv.org/abs/2609.07581)).

I couldn't confirm JEV-WAM's affiliations from its arXiv page, so it isn't listed.

## Get up to speed

About 2 hours, in this order.

1. **60 minutes.** Read [What to Follow in In-Context Imitation Learning](https://arxiv.org/abs/2612.16879), Sections 1, 3 and 4. Its related-work section also maps the field. Stop at Table 1 and explain to yourself why a policy can score well in the Match test and zero in the Object-follow test.
2. **25 minutes.** Read [ICRT](https://arxiv.org/abs/2408.15980), Sections III and IV, for how prompts and targets are built.
3. **20 minutes.** Open the [ICRT repo](https://github.com/Max-Fu/icrt) and step through `tools/inference.ipynb` as reading. Running it needs the released checkpoints, and the setup guide assumes an NVIDIA GPU.
4. **15 minutes.** Read Section 4.2 of [RoboKata](https://arxiv.org/abs/2612.11911) for the gap between task success and strict success.

At the end you should be able to explain: how paired episodes train a policy to read a demonstration; why the choice of pairs decides which cue it follows; and why task success alone can't tell you whether the demonstration was used. If you have worked on reward hacking, the pattern will look familiar: the model meets the training objective by a rule you didn't intend.

Work through [arXiv 2612.16879](https://arxiv.org/abs/2612.16879) with researcher-pal.

## What would make it a dead end

Its 12-week paper count (bulk) never passes 24 by 28 Dec 2027 (4 × today's 6).

A sign from the papers themselves: a method with no learning at all does well on the older benchmark. Pixel-Guided Action Replay finds the most similar-looking frame in a demonstration and replays the actions that followed. With one demonstration per task it reaches 63.45% on LIBERO, but 7.60% on RoboTwin 2.0, where scenes vary more ([2612.33305](https://arxiv.org/abs/2612.33305), Tables 3 and 4). If new methods keep gaining on benchmarks that replay can partly solve, and stay weak when object and position come apart, the field is improving at copying positions, not at understanding demonstrations.
