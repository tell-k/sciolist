# sciolist

English | [日本語](README.ja.md)

An [Agent Skill](https://agentskills.io/) that turns source material (PDFs, PowerPoint, Word, Markdown, plain text, images, web pages) into a series of narrated explainer videos and a single page for watching, searching and taking notes. A *sciolist* is someone who pretends to know more than they do; to keep you from becoming one, every part of the page links back to the original source.

- **Explainer videos**: 5–10 minutes per chapter, with the first page of the chapter, key-point slides, figures from the source, a recap, and a quiz with a 3-second countdown
- **"How to use" and "read next" videos**: added first and last. "Read next" covers only works that the source itself mentions. Turn them off with `extras` in `course.yaml`
- **Viewing page**: table of contents with progress marks, videos, notes, transcripts and source text, full-text search, links to the exact page or heading in the source, and notes export as Markdown. One HTML file, no server needed

> **Note:** sciolist produces Japanese material. The skill instructions, narration, page text and script messages are in Japanese. The source itself may be in English.

## What it asks before building

Some choices depend on the material and the audience, so sciolist asks instead of assuming. Speech synthesis and video builds do not start until all four are approved, and each can be changed later.

| | What you decide | If you change it later |
|---|---|---|
| Application | Which line of work the ideas are translated into for the audience (or none) | Only those slides are rebuilt |
| Outline | How many videos, and how the source is split | Reordering needs no rebuild |
| Design | Colors, typeface and mood, from a rendered sample sheet | Video is redrawn, narration is kept |
| Page | Sections and their order, from a draft page | Videos are kept |

## Requirements

- An agent that supports Agent Skills (tested with [Claude Code](https://code.claude.com/))
- macOS or Linux
- [uv](https://docs.astral.sh/uv/) and ffmpeg
- [digesta](https://github.com/tell-k/digesta) 0.20.0 or later, which builds the videos
- A Gemini API key for narration and background music (shared with digesta's settings). Without it, macOS voices are used and there is no music (required on Linux)
- LibreOffice, only for PowerPoint and Word sources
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

Videos include figures and page images from the source, and the page includes its text. What is allowed for personal study and for distribution differs, so check the terms of the source. A page without the source text is not created by default. Ask for it when you need one (`page --share`).

## Limitations

- Cannot read spreadsheets, video or audio
- Cannot read web pages that require signing in

## License

MIT
