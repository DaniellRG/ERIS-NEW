# Third-party skills: addyosmani/agent-skills

The following directories in `skills/builtin/` are copied from
https://github.com/addyosmani/agent-skills (commit 57d90c8, v0.6.19).
Each SKILL.md only gained a Spanish `tags:` line in its frontmatter, so ERIS
recommends it for Spanish requests. `test-driven-development` was not copied: ERIS already ships a skill with that name.

- `accessibility-engineering`
- `api-and-interface-design`
- `browser-testing-with-devtools`
- `ci-cd-and-automation`
- `code-review-and-quality`
- `code-simplification`
- `constraint-driven-development`
- `context-engineering`
- `debugging-and-error-recovery`
- `deprecation-and-migration`
- `documentation-and-adrs`
- `doubt-driven-development`
- `frontend-ui-engineering`
- `git-workflow-and-versioning`
- `idea-refine`
- `incremental-implementation`
- `interview-me`
- `observability-and-instrumentation`
- `performance-optimization`
- `planning-and-task-breakdown`
- `security-and-hardening`
- `shipping-and-launch`
- `source-driven-development`
- `spec-driven-development`
- `using-agent-skills`

## License

```
MIT License

Copyright (c) 2025 Addy Osmani

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

# Third-party skill: cloudflare/security-audit-skill

`security-audit` is copied from the `skills/security-audit` directory of
https://github.com/cloudflare/security-audit-skill, pinned to commit
`ff8913ca900023b4b50b7d0db54fb9c321d7d29f` (2026-12-17). Its MIT license is in
`security-audit/LICENSE`.

Differences from upstream:

- SKILL.md gained a Spanish `tags:` line in its frontmatter.
- The `*.test.*` files were not copied.
- `delegate/` was not copied. Its runner starts other AI command-line programs
  and hands them the whole environment, API keys included. The steps of
  `DELEGATION.md` and `UNIT-REVIEW.md` that name `delegate/` do not work here.
- `.gitattributes` keeps LF line endings, which the scripts need.

The scripts need Node.js. ERIS does not run them on her own. Only
`deps/scan-deps.cjs` uses the network, and only with `--yes`: it sends package
names and versions to OSV and the package registries. Ask the owner first.

To update it, review the new commit as untrusted content, copy it with the same
exclusions, and change the commit above.
