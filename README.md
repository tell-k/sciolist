# sciolist

English | [日本語](README.ja.md)

An [Agent Skill](https://agentskills.io/) that turns source material (PDFs, PowerPoint, Word, Markdown, plain text, images, web pages) into a series of narrated explainer videos and a single page for watching, searching and taking notes. A *sciolist* is someone who pretends to know more than they do; to keep you from becoming one, every part of the page links back to the original source.

- **Explainer videos**: 5–10 minutes per chapter, with the first page of the chapter, key-point slides, figures from the source, a recap, and a quiz with a 3-second countdown
- **"How to use" and "read next" videos**: added first and last. "Read next" covers only works that the source itself mentions. Turn them off with `extras` in `course.yaml`
- **Viewing page**: table of contents with progress marks, videos, notes, transcripts and source text, full-text search, links to the exact page or heading in the source, and notes export as Markdown. One HTML file, no server needed

> **Note:** sciolist produces Japanese material. The skill instructions, narration, page text and script messages are in Japanese. The source itself may be in English.

## Architecture

![Architecture diagram. The numbers follow the flow from source material to videos and the viewing page](docs/img/architecture.svg)

The numbers follow the flow from handing over the source material to getting the videos and the viewing page.

| No. | Flow | What happens |
|---|---|---|
| 1 | You → agent | Hand over the material and ask for explainer videos |
| 2 | Source material → import | `add` copies it into `sources/`; `ingest` extracts text, figures and headings. The original files are not changed |
| 3 | Import → agent | The agent reads the extracted text and figures |
| 4 | Agent ⇄ you | Application, outline, design and page layout are proposed for your approval |
| 5 | Agent → source texts | Decisions go into `course.yaml`, chapter scripts into `src/chNN.yaml` |
| 6 | Source texts → check and build | `check` finds errors and estimates the length; `build` makes the videos. `build` does not run until everything is approved |
| 7 | Check and build ⇄ digesta | Chapter scripts and slides go in, videos come out |
| 8 | digesta ⇄ Gemini API | The narration script and the music prompt are sent, audio comes back |
| 9 | Check and build → output | Videos and the viewing page (`index.html`) are placed in `output/` |
| 10 | Output → agent | The agent checks the readings, the picture and the links to the source, then reports |

Reading the diagram:

- Only the narration script, the music prompt, and the synthesized narration (to check its readings) go to the Gemini API. The source files are not sent there. What the agent reads does go to that agent's model provider.
- Step 8 runs only with `external_api: allow`. With `deny`, macOS voices are used and there is no music.
- The dashed line is for later changes. Edit the texts and rebuild, and only the changed parts are redone. You can also ask the agent to make the edits.

## What it asks before building

Some choices depend on the material and the audience, so sciolist asks instead of assuming. Speech synthesis and video builds do not start until all four are approved, and each can be changed later.

| | What you decide | If you change it later |
|---|---|---|
| Application | Which line of work the ideas are translated into for the audience (or none) | Only those slides are rebuilt |
| Outline | How many videos, and how the source is split | Reordering needs no rebuild |
| Design | A video theme written for each course to match the look of the source, chosen from rendered sample sheets | Video is redrawn, narration is kept |
| Page | Sections and their order, from a draft page | Videos are kept |

## Requirements

- An agent that supports Agent Skills (tested with [Claude Code](https://code.claude.com/))
- macOS or Linux
- [uv](https://docs.astral.sh/uv/) and ffmpeg
- [digesta](https://github.com/tell-k/digesta) 0.20.0 or later, which builds the videos
- A Gemini API key for narration and background music (shared with digesta's settings). Without it, macOS voices are used and there is no music (required on Linux)
- LibreOffice, only for PowerPoint and Word sources
- tesseract with Japanese data (`jpn`, `jpn_vert`), only for scanned PDFs
- Google Chrome, for the screenshots in the "how to use" video (optional)

## Install

```
/plugin marketplace add tell-k/agent-skills
/plugin install digesta@tell-k
/plugin install sciolist@tell-k
```

For other agents:

```
npx skills add tell-k/digesta
npx skills add tell-k/sciolist
```

## Usage

```
/sciolist:sciolist my-course handbook.pdf https://example.com/guide
```

Pass one source, several, or a whole folder.

## Data sent to external services

- The narration script and the music prompt are sent to Google's Gemini API. sciolist asks once per course. The source files themselves are not sent.
- Narration is synthesized in batches, about 3–5 calls per video. Calls are counted before a build, and the build stops before exceeding the limit.

## Rights to the source

The deliverable is one zip for your own use (`pack`). It holds the videos, the page, and every source file you passed in, and the page lets you search the source text. Scanned PDFs get their text by OCR, and the page says that it may contain errors. Source files and text are never left out silently because of what the source is or what its terms say. They are left out only when you are asked and say so, and the date and reason are recorded in `course.yaml`.

When you say you will hand the course to others, a separate zip without the source files and text is made (`pack --share`). Figures and page images shown in the videos remain in it, so check the terms of the source before distributing.

## Limitations

- Cannot read spreadsheets, video or audio
- Cannot read web pages that require signing in

## License

MIT
