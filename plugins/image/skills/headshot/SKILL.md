---
name: image-headshot
description: "Turn a photo of a real person into a professional headshot that keeps their face, age and proportions unchanged, in a chosen style (an editorial black-and-white studio portrait by default), on any image route that takes a reference photo: a harness's own image tool or a hosted edit model through image-fal. Holds the identity rules, the style briefs, how to assemble the prompt, and the checks every result must pass before it is shown. Use when asked for a headshot, profile photo, professional or studio portrait, speaker, author or LinkedIn photo made from someone's photo, or to restyle a portrait without changing who is in it."
---

# Headshots from a reference photo

What a headshot must keep, what it may change, and how to judge a result.
This skill is the brief and the checks only. Generation goes through whatever
route can take the reference photo, and each look lives in its own style file
under `references/`.

## Inputs

Collect these before building a prompt:

- **Reference photos.** One to three photos of the subject: the face clearly
  visible, at least one facing the camera, even light, no heavy filters. More
  angles give an edit model more of the face to hold on to.
- **Whose face.** The person asking, or someone who has agreed to it. Do not
  make a headshot from a photo of a person found elsewhere.
- **Subject notes,** filled for each job and never written into this skill:

  | Slot | Meaning | Default |
  |---|---|---|
  | `{subject}` | How the prompt names the subject | the person in the reference photo |
  | `{keep}` | Features a model may try to "fix" that must stay | any glasses, moles, scars, freckles, grey hair and natural asymmetry the reference shows, and nothing it does not show |
  | `{expression}` | The expression to keep | their natural resting expression |
  | `{wardrobe}` | Clothing, when not the style's default | the style file's default |

- **Style.** A file under `references/`; `editorial-mono` unless the user names
  another.
- **Output.** The style's aspect ratio and size unless the user names others.

## Choose the route

The job needs a model that takes the reference photo as input and edits it.
Text-only generation cannot keep a face, whatever the prompt says.

1. **A harness's own image tool,** when its description says it accepts an
   input image. One that takes only text cannot do this job.
2. **A hosted edit model through `image-fal`,** whose route table names the
   edit endpoint for references. Its price gate applies in full: estimate,
   go-ahead, `--approved-cost`. An upload puts the photo in fal storage, where
   anyone holding the URL can read it; a face is private material, so say so
   and get a yes for these photos before uploading.
3. **Not `image-generation`.** Its ComfyUI workflows have no
   identity-preserving step, so they would produce a lookalike, not the
   subject.

When no available route accepts an input image, say so and stop.

## Build the prompt

Write one prose prompt, in this order:

1. The style file's **Goal**, with `{subject}` filled.
2. The **identity block** below, with the slots filled.
3. The style file's look sections: composition and camera, lighting,
   background, expression, wardrobe, grade.
4. The **identity constraints** below, then the style file's own constraints.
5. The style file's **Output** line.

Identity block:

> Subject and identity: {subject}. Keep their exact facial features, facial
> structure, skin tone, eye colour, hair and hairline completely unchanged:
> same age, same build, instantly recognisable to people who know them. Keep
> {keep}. Change only the framing, lighting, background, wardrobe and tonal
> grade.

Identity constraints:

> Do not alter their identity, age or facial proportions. No beauty-filter
> smoothing or plastic skin, no reshaped features, no whitened or straightened
> teeth, no symmetry correction. No text, logos or watermarks. Avoid
> AI-portrait tells: waxy skin, dead eyes, fused hair strands, over-sharpened
> halos.

Describe a look; do not name a living photographer or a publication to
imitate. Some models refuse or weaken such a request, and the style file's
description already carries the look.

Set aspect ratio, size and the number of candidates through the route's own
fields where it has them (read the endpoint's schema or the tool's
description), not only in the prose. When a route cannot make the style's
aspect ratio, generate the nearest taller frame and crop afterwards without
cutting into the margin above the head, and keep the uncropped file.

## Candidates and cost

Identity drift is the usual failure, and one attempt is often not enough. Ask
for two to four candidates in one job where the route allows it, and quote
that count in any price. On a paid route a regeneration is a new job with its
own estimate and go-ahead; never loop paid regenerations on your own.

## Check every result before showing it

View the reference and the result side by side. Only a failure a viewer
would notice (not recognisably the subject, or an AI tell) sends a result
back; report the rest as notes.

Identity:

- Face shape, eye spacing and shape, nose, mouth, jaw and chin match the
  reference; the subject is recognisable at a glance.
- Hairline, hair colour, length and parting, and ears are unchanged; grey or
  thinning hair stays where the reference has it.
- Age is kept: lines, folds and skin texture are still there.
- Every `{keep}` item is still there; teeth are neither whitened nor
  straightened.

AI tells:

- Skin shows pores and texture, not wax or plastic.
- Both eyes are sharp and alive: catchlights sit in the same place in each
  eye, irises are round, pupils match.
- Hair has separate strands at its edges, with no fused clumps and no bright
  halo against the background.
- No over-sharpened edges, garbled necklines or seams, melted or extra ears,
  stray text or watermark, and no hands unless asked for.

Style: every item in the style file's **Checks**.

Size: the file's pixel dimensions give the requested aspect ratio; read them
with any image tool rather than judging by eye.

## Report

Give the passing results with their paths, and each failing one with the items
it failed. For a paid route add the request ids and the estimated cost. Leave
the choice between passing results to the user. When none pass, name the
failed items and propose one change (another reference angle, a slot that
needs filling, a style line that fights the identity block) instead of
resubmitting.

## Styles

- [`references/editorial-mono.md`](references/editorial-mono.md): a
  high-contrast black-and-white studio portrait, head and shoulders, one
  large softbox, a graduated grey backdrop, a dark crew-neck, 4:5 vertical.
  The default.

A new style is a new file under `references/` with the same sections as
`editorial-mono.md` (Goal, Composition and camera, Lighting, Background,
Expression, Wardrobe, Grade, Constraints, Output, Checks), named in this
list.
