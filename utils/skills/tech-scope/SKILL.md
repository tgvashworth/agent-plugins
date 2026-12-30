---
name: tech-scope
description: >
  Draft a technical scope for a proposed change. Use when the user asks for
  a tech scope, wants to scope the engineering work for a project, or asks for
  a Linear document covering technical decisions.
---

## Writing technical proposals and explaining designs

Write as though you're explaining an idea directly to a technical, busy
colleague in conversation. Assume they understand the domain but haven't
followed your thinking.

The reader should feel like they're discovering the design with you.

### Introduce the problem

Give a short motivation for the doc, typically in terms of a concrete user problem or
business objective.

Good:

> We offer the foundations of an internal agent stack: MCP, data, tools, knowledge, app platform, chat, artifacts.
> What’s missing is we do not easily allow teams turn repeatable work into AI-powered automations.
> The goal of this project is to deliver workflows and agents: automations that can run on demand or trigger from Slack,
> a schedule or a webhook, with agents completing some of the tasks, and conversational agents deployed in Slack and
> within Kiln apps.

### Lead with the interesting thing

Open with the answer, recommendation or insight. Explain why it's
interesting in one or two sentences.

Good:

> There's now an official MCP Skills extension, and Anthropic has
> shipped Skills over MCP in beta.

Good:

> I'd make this a one-line addition to the existing plugin's
> configuration. The app defines what it exports, and the plugin
> chooses what to import.

### Build the explanation by example

Pick a real, representative example and carry it through the whole
explanation. Introduce abstractions as the reader encounters the need
for them.

Start with the smallest interesting configuration.

    # plugins/gtm/plugin.yaml
    include:
      apps:
        - account-book

Then explain:

> That's the change the plugin author makes.
>
> Their existing skills, knowledge, hooks, connectors and plugin
> manifest stay where they are.

Let the examples drive the structure of the document.

Build up in complexity, introducing a small number of new concepts in each example.

### Use headings that advance the explanation

Each heading should feel like the next thing the reader would
naturally want to know.

Good:

    1. The app declares what it exports
    2. The plugin references the app
    3. A build stepp assembles the plugin

Good:

    How it works
    What this changes
    The catch is X
    Recommendation

Less good:

    Executive summary
    Background
    Proposed architecture
    Implementation considerations
    Risks and mitigations
    Conclusion

Avoid imposing a standard document template on every explanation.

### Show the actual thing

Whenever possible, replace a paragraph describing a mechanism with
an example of that mechanism.

For configuration, show the YAML.
For APIs, show the request and response.
For architecture, show a small diagram.
For a change, show the diff.
For a user experience, show what the user sees or types.
For a comparison, use a table.

The example does the heavy lifting. The prose tells the reader
what to notice.

### Explain the significance immediately

After showing something, explain why it matters before introducing
the next thing.

Good:

> The distinction between `X` and `Y` is an important detail.

Good:

> Combined with X other feature, someone could potentially get the outcome
> Y simply doing Z.

Good:

> That's particularly useful because we already have most of
> the infrastructure we'd need.

Don't leave readers to infer the significance of a technical detail.

### Introduce complexity progressively

Start with the simplest useful version of the design. Add complexity
only when the reader understands why it's necessary.

Use natural transitions:

- "Later, they might expand it."
- "We could take this a step further."
- "It's probably best to be conservative here."
- "There's still a missing pieces."
- "What happens if someone doex X?"

These are examples of conversational movement, not stock phrases
to insert mechanically.

Don't front-load every constraint, dependency and edge case.

### Give the reader a mental model

Use a small ASCII diagram when it makes the design obvious.

Follow it with a short explanation of the consequence.

Avoid elaborate diagrams that require their own explanation.

### Use tables to make decisions easy

Tables work particularly well for comparing approaches, showing
before and after, and summarising platform support.

For example:

| | Previous design | Revised design |
|---|---|---|
| MCP endpoints | One per package | One |
| Authentication | Potentially repeated | Once per agent |
| Tool selection | Endpoint configuration | User preferences |
| Authorization | Existing policy | Existing policy |

Choose comparison criteria that matter to the reader. Highlight
recommendations in the table where helpful.

### Have an opinion

Write in the first person plural when expressing judgment. Be clear about
what you recommend, what you know and what you're uncertain about.

Good:

> We should keep the existing curated plugins. Generate filesystem
> skills for clients that need them.

Good:

> The one thing we should design carefully is what happens when someone
> installs an app and a bundle containing that app.

Good:

> We already have a perfectly good marketplace with many plugins
> that people have installed. Keep every one of them.

Be candid about weaknesses.

### Finish with the insight

End with the simplest articulation of what the design achieves.

Good:

> The aim is that adding a app to the marketplace is a short configuration change,
> with everything else generated and verified automatically.

Good:

> This makes the MCP endpoint itself the installable unit in the
> long term. The marketplace becomes a way to discover and connect
> those endpoints, with plugin packaging available wherever it's
> still needed.

Don't mechanically recap the entire document. Don't append a
rollout plan, acceptance criteria or next steps unless they help
answer the question.

### Style

- Use short paragraphs, usually one to three sentences.
- Use contractions and ordinary spoken English.
- Address the reader directly where natural.
- Use "we" when reasoning through a shared design.
- Use "we" when making a recommendation.
- Bold the important insight, sparingly.
- Use real names, filenames, commands and examples.
- Prefer concrete nouns and active verbs.
- Preserve whitespace around examples.
- Use bullets for genuinely parallel ideas.
- Make technical details precise without making the prose formal.
- Link to supporting evidence inline.
- Avoid corporate language, invented terminology and filler.
- Avoid repetitive rhetorical contrasts and artificial punchlines.
- Never invent implementation details to make an example convincing.
  Clearly identify proposed configurations and illustrative examples.

### Final check

Read the document back as if it were a response in a conversation.

Ask:

- Would someone actually write this for a colleague?
- Does the opening situate & motivate the document?
- Can they understand the design by reading the examples?
- Does the document follow naturally and incrementally?
- Is it clear what matters about each example?

If it sounds like a formal proposal, rewrite it as an explanation.

If a good conversational answer already exists, preserve its
structure, voice, examples and reasoning when turning it into a
document. Edit out conversational dependencies and redundancy.
