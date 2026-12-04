# Image Plugin

**Version**: 2.3.0

Image and asset generation with two backends, local Stable Diffusion through
ComfyUI workflows and hosted generation through fal.ai, plus the tool layer for
driving Blender from scripts, the craft layer for building 3D assets, and
headshot briefs for any image route that takes a reference photo.

## When to use it

Use this plugin when the output is a Stable Diffusion prompt, parameter set or
ComfyUI workflow, or a generated asset: an image, a transparent sprite, a
texture, a 3D model or rig, a sound effect, music, a voice line or a video.

The plugin owns the choice between its two backends:

- **Local first.** Placeholder and alpha art, quick iteration and anything
  where rough quality is acceptable use local ComfyUI (`image-generation`).
- **fal on demand.** Hosted fal.ai generation (`image-fal`) is paid per job.
  Use it only when the user asks for fal, or for finished-quality assets and
  media local ComfyUI cannot produce here (3D, rigging, audio, video). Every
  submission needs a price lookup, a stated estimate and the user's go-ahead.

The full routing rule and price gate live in `skills/fal/SKILL.md`. For a
direct bitmap-generation tool supplied by a harness, use that tool instead.

Blender work (`image-blender`) is separate from generation: it covers running
Blender headless, `bpy` scripting, render setup and devices, colour management,
import and export, and proving a run worked. Modelling and art judgement belong
to the craft skill (`image-3d-craft`), which loads `image-blender` for the
mechanics; installing Blender belongs to the packages layer, and a project's
style to that project's own documents.

Headshots (`image-headshot`) are a brief and a set of checks, not a backend:
the skill says what a portrait made from someone's photo must keep and how to
judge a result, then runs on a harness's own image tool or a fal edit model
through `image-fal`, whichever can take the reference photo.

## Invocation by harness

The plugin has no command or agent. Ask for the task naturally or name the
skill (`image-generation`, `image-fal`, `image-blender`, `image-3d-craft` or
`image-headshot`) on Claude, Codex, Copilot, OpenCode or Pi.

```text
Use image-generation to turn this scene into an SDXL prompt and negative prompt.
Use image-generation to build a ComfyUI txt2img → upscale workflow.
Refine this prompt for the named LoRA without changing the composition.
Use image-fal to price a transparent drone sprite, then wait for my go-ahead.
Use image-fal to turn art/drone-concept.png into a GLB model.
Use image-blender to render scene.blend headless on the GPU and show which device ran.
Use image-blender to export the selected objects of scene.blend to GLB and check the file.
Use image-3d-craft to set a texel density and polycount budget for this prop at a 5 m camera.
Use image-3d-craft to check crate.blend for floating and penetrating parts before export.
Use image-headshot to make an editorial black-and-white headshot from me.jpg.
```

## Skills

### generation (installs as `image-generation`)

Stable Diffusion prompt engineering and ComfyUI workflow design. Use when you need:

- Image generation prompts from concept descriptions
- ComfyUI workflow JSON construction
- LoRA/model selection guidance
- Prompt iteration based on output feedback

Skill contents:

- `skills/generation/SKILL.md` — reference (weighting syntax, sampler/CFG/resolution tables, LoRA stacking) and procedures (prompt construction, workflow JSON, parameters, API submission)
- `skills/generation/examples.md` — worked examples (concept-to-prompt, img2img refinement, LoRA research)
- `skills/generation/templates/` — prompt templates for other generators: `dalle.md`, `midjourney.md`, `runway.md`, `sora.md`

### fal (installs as `image-fal`)

Paid hosted generation through fal.ai's REST API: finished-quality images,
transparent sprites, seamless and PBR textures, image-to-3D, rigging, sound
effects, music, voice and video. Requires `FAL_KEY`, exported from
`~/.asha/secrets.env` by the `asha` wrapper (see `secrets.example`).

- Free reads: model search, endpoint schemas, prices and fal's historical
  per-call estimates, and a spend total of the generation log.
- Paid jobs run through `skills/fal/scripts/fal_api.py` (Python standard
  library, no SDK or MCP server). It re-prices each job and refuses one whose
  estimate exceeds the amount the user approved, sends the key only to fal's
  API hosts (including the status and result URLs fal returns), uploads only
  files named with `--file`, never retries a paid submission, and logs model,
  request id, price and output files to `Work/fal/generations.jsonl`.

Skill contents:

- `skills/fal/SKILL.md` — routing rule, price gate, upload and key rules, generation log, starting endpoints
- `skills/fal/scripts/fal_api.py` — the fal REST helper

### blender (installs as `image-blender`)

The tool layer for Blender 5.2 LTS: headless invocation (`-b`,
`--factory-startup`, `--python-exit-code`), `bpy` script shape, Cycles, EEVEE
and Workbench settings, choosing and proving the Cycles device on any vendor,
colour management, glTF, FBX, OBJ, USD and STL import and export, 4.x to 5.x
API traps, and the checks that prove a run worked. Every snippet ran on 5.2.3.

Skill contents:

- `skills/blender/SKILL.md` — invocation, etiquette, script shape, render, colour, I/O, traps, verification
- `skills/blender/references/` — `invocation.md`, `render.md`, `io.md`, `version-traps.md`
- `skills/blender/scripts/cycles_devices.py` — probe Cycles backends and enable one in the running process
- `skills/blender/scripts/smoke.py` — render, export and re-import a tiny scene to prove an install

### 3d-craft (installs as `image-3d-craft`)

The craft layer for real-time and game 3D assets, in any style: blockout and
modelling routes, topology and edge flow, scale, units and pivots, UVs and
texel density, PBR, flat-colour, vertex-colour and unlit materials, lighting
for previews and look development, AO and normal baking, polycount and LOD
budgets, collision, export hygiene, and checking an asset in Godot. It loads
`image-blender` for mechanics and leaves a project's style to the project.
Blender claims were run on 5.2.3 and Godot claims on 4.7.2.

Skill contents:

- `skills/3d-craft/SKILL.md` — the brief, the stage gates, everyday rules, the done checks
- `skills/3d-craft/references/` — `modelling.md`, `uvs.md`, `materials.md`, `lighting-baking.md`, `budgets.md`, `godot.md`
- `skills/3d-craft/scripts/godot_report.gd` — Godot report on imported scenes: surfaces, LODs, vertex colours, UV2, materials, collision, bounds

### headshot (installs as `image-headshot`)

Professional headshots from a reference photo, in a chosen style, that keep the
subject's face, age and proportions unchanged. The skill holds the brief and
the checks; generation goes through any route that takes an input image (a
harness's own image tool, or a fal edit model through `image-fal` and its price
gate), never local text-to-image, which cannot keep a face.

- Inputs: one to three reference photos of someone who agreed to it, and
  per-job subject notes (`{subject}`, `{keep}`, `{expression}`, `{wardrobe}`)
  that never enter the skill.
- An identity block and identity constraints shared by every style, and one
  file per look.
- Every result is checked against the reference before it is shown: identity,
  AI-portrait tells, the style's own checks, and the pixel aspect ratio.

Skill contents:

- `skills/headshot/SKILL.md` — inputs, route choice, prompt assembly, candidates and cost, checks, report
- `skills/headshot/references/editorial-mono.md` — high-contrast black-and-white studio portrait, 4:5 (the default style)

## Installation

```bash
./install.sh --only image --target claude
./install.sh --only image --target codex
./install.sh --only image --target copilot
```

## Usage

`image-generation` triggers when you describe concepts needing translation to
SD prompts, request ComfyUI workflow creation, or mention Stable Diffusion,
ComfyUI, LoRA, or image prompts. `image-fal` triggers when you ask for fal, or
for finished-quality assets, 3D models, rigs, audio or video. `image-blender`
triggers on Blender, bpy, headless renders, .blend files, Cycles devices and
glTF or FBX export. `image-3d-craft` triggers on topology, UV unwrapping, texel
density, PBR materials, lighting an asset, baking, LODs, polycount budgets and
preparing an asset for a game engine. `image-headshot` triggers on a headshot,
profile photo or studio portrait made from someone's photo.

```text
Design a prompt for: ethereal forest scene with bioluminescent mushrooms
Create a ComfyUI workflow for: txt2img with upscaling
```

Supply the target model family, checkpoint, LoRAs, output dimensions, and
available ComfyUI nodes when they matter. If omitted, the skill states its
assumptions rather than inventing a locally installed model or node.

## Version History

- **2.3.0**: Added the `headshot` skill (`image-headshot`): identity-preserving headshots from a reference photo on any image route that takes one, with an editorial monochrome style
- **2.2.0**: Added the `blender` skill (`image-blender`), the tool layer for scripting Blender 5.2 LTS headless, and the `3d-craft` skill (`image-3d-craft`), the craft layer for game 3D assets
- **2.1.0**: Added the `fal` skill (`image-fal`) for paid hosted fal.ai generation, with the local-first routing rule and a per-job price gate
- **2.0.0**: Converted `image-engineer` agent to `generation` skill (`image-generation`); moved generator templates into the skill directory
- **1.1.0**: Agent-based release
