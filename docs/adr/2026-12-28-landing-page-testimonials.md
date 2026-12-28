# The landing page shows customer testimonials, without stock photos

- **Status:** Proposed; accepted when its pull request is merged
- **Date:** 2026-12-28

## Context

PR 56 removed the three testimonials because the repository held no evidence for them and their portraits were stock photos. The owner had not asked for that. On 2026-12-28 the owner confirmed that the three quotes are real and asked for them back.

A larger redesign of the page was prototyped at the same time. The owner chose to keep the current design and restore only the testimonials.

## Decision

1. The section returns to its earlier place, between the comparison and the FAQ, with the earlier heading, quotes, names, roles and locations word for word.
2. It shows no portraits. The old ones were stock photos of other people.
3. A test holds the wording and the absence of photos in place.

## Alternatives

| Option | Why not |
| --- | --- |
| Restore the stock photos too | They show people who did not say these things. |
| Initials or drawn avatars | They add decoration, not information. |
| The full redesign | The owner chose the smaller change. |

## Consequences

- The quotes rest on the owner's confirmation. The repository holds no other record of them.
- A new or edited quote needs the same confirmation, and a photo needs to be of the person quoted.
- Removing the section again is the owner's decision.
