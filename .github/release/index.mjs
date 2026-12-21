import { GitHub, Manifest, registerChangelogNotes } from "release-please";
import { DefaultChangelogNotes } from "release-please/build/src/changelog-notes/default.js";
import config from "../../release-please-config.json" with { type: "json" };

const calendarNotesTemplate = `{{> header}}

{{#if noteGroups}}
### Несовместимые изменения

{{#each noteGroups}}
{{#each notes}}
* {{#if commit.scope}}**{{commit.scope}}:** {{/if}}{{text}}
{{/each}}
{{/each}}
{{/if}}
{{#each commitGroups}}
{{#if title}}
### {{title}}

{{#each commits}}
{{> commit root=@root}}
{{/each}}

{{/if}}
{{/each}}`;

export function registerCalendarChangelog() {
  registerChangelogNotes("default", () => {
    const changelog = new DefaultChangelogNotes({ mainTemplate: calendarNotesTemplate });
    return {
      buildNotes(commits, options) {
        // The template skips the unnamed commit group. Its breaking changes stay in the notes.
        const entries = commits.map((commit) =>
          commit.breaking ? { ...commit, type: "" } : commit,
        );
        // The v0.1.2 tag lives in project 386. Compare from the import in 387.
        const previousTag =
          options.previousTag === "v0.1.2" ? config["bootstrap-sha"] : options.previousTag;
        return changelog.buildNotes(entries, { ...options, previousTag });
      },
    };
  });
}

if (import.meta.main) {
  const token = process.env.GITHUB_TOKEN;
  if (!token) {
    throw new Error("Missing GITHUB_TOKEN for Release Please.");
  }

  registerCalendarChangelog();
  const [owner, repo] = process.env.GITHUB_REPOSITORY.split("/");
  const github = await GitHub.create({ owner, repo, token });
  const manifest = await Manifest.fromManifest(github, "main");
  await manifest.createReleases();
  await manifest.createPullRequests();
}
